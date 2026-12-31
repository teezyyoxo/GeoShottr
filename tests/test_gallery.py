import os
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from geoshottr import config
from geoshottr.app import Window, theme
from geoshottr.develop import Edit, History, import_lut, read_rgb, render
from geoshottr.dialogs import Preferences, Tour
from geoshottr.domain import Fix
from geoshottr.editor import Editor, ExportOptions
from geoshottr.export import export
from geoshottr.flightmap import Track
from geoshottr.gallery import Gallery, load_tile, scan


@pytest.fixture
def original(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "profile")
    source = tmp_path / "flight.png"
    Image.new("RGB", (320, 240), (84, 103, 124)).save(source)
    return export(source, Fix("msfs", 33.75, -84.39, 320))[0]


def test_persistent_versions_and_undo(original):
    data = original.read_bytes()
    first = Edit(look="Golden hour", crop=(0.25, 0, 0.75, 1))
    second = replace(first, fade=52, vignette=60, exposure=50)
    h = History(original)
    h.change(first)
    h.change(second)
    h.move(-1)
    restored = History(original)
    assert restored.current == first
    restored.move(1)
    assert History(original).current == second
    version = restored.export(original.parent, "flight", "PNG", 0, 100, True)
    assert version != original and Image.open(version).size == (160, 240)
    assert History(version).current == second
    other = History(version)
    other.move(-1)
    assert History(version).current == first
    other.change(Edit())
    assert History(version).current == Edit()
    assert History(original).current == second
    other.move(-1)
    branch = other.export(original.parent, "third", "JPEG", 100, 85, False)
    assert History(branch).original == original and History(branch).current == first
    exact = History(branch).export(original.parent, "restore", "Original", 70, 42, False)
    assert exact.read_bytes() == data == original.read_bytes()
    assert not list(original.parent.glob("*.json"))
    assert len(scan([original.parent, original.parent.parent])) == 5
    assert load_tile(original)[3] == "Edited" and load_tile(version)[3] == "Version"


def test_moved_or_changed_master(original, tmp_path):
    h = History(original)
    h.change(Edit(look="Blue hour"))
    copy = h.export(original.parent, "edit", "PNG", 0, 98, True)
    moved = original.rename(tmp_path / "moved.png")
    original.write_bytes(b"changed")
    orphan = History(copy)
    assert orphan.unavailable
    with pytest.raises(ValueError):
        orphan.change(Edit(fade=30))
    assert orphan.current == Edit()
    with pytest.raises(ValueError):
        orphan.reconnect(copy)
    orphan.reconnect(moved)
    assert History(copy).original == moved and History(copy).current.look == "Blue hour"
    moved.write_bytes(b"new")
    with pytest.raises(ValueError):
        h.export(tmp_path, "blocked", "PNG", 0, 100, True)
    assert not (tmp_path / "blocked.png").exists()


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WebP"])
def test_edit_exports(original, kind):
    h = History(original)
    h.change(Edit(vibrance=32, exposure=-100, clarity=20, sharpen=20, saturation=-30))
    for metadata in (True, False):
        out = h.export(original.parent, "render", kind, 80, 89, metadata)
        with Image.open(out) as im:
            assert im.size == (80, 60)
            assert bool(im.getexif().get_ifd(34853)) == metadata
        assert History(out).private != metadata
    with pytest.raises(ValueError):
        h.export(original.parent, "../name", kind, 0, 100, True)


def test_lut_survives_import(original, tmp_path):
    file = tmp_path / "test.cube"
    file.write_text(
        'TITLE "negative"\nLUT_3D_SIZE 2\n'
        + "".join(f"{1 - r} {1 - g} {1 - b}\n" for b in (0, 1) for g in (0, 1) for r in (0, 1))
    )
    h = History(original)
    h.change(Edit(lut=import_lut(file)))
    original_stat = file.stat()
    file.write_bytes(file.read_bytes().replace(b"LUT_3D_SIZE 2", b"LUT_3D_SIZE 8"))
    os.utime(file, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    with pytest.raises(ValueError):
        import_lut(file)
    img = render(read_rgb(original), History(original).current)
    assert img.getpixel((0, 0)) == (171, 152, 131)


def test_setup_and_editor(original, tmp_path, monkeypatch):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: pytest.fail(message))
    dest = tmp_path / "Pictures/GeoShottr"
    monkeypatch.setattr(config, "suggested_output", lambda: dest)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "profile/settings.json")
    monkeypatch.setattr(config, "known_folders", lambda items: [[str(tmp_path), "auto", "*"]])
    monkeypatch.setattr(config.Settings, "gallery_paths", lambda self: [dest, original.parent])
    cfg = config.load()
    theme(cfg)
    assert cfg.dest == str(dest) and not dest.exists()
    tour = Tour(cfg)
    assert not tour.advance.isEnabled()
    tour.scanned = True
    tour.display_installs()
    tour.next_step()
    tour.next_step()
    assert not dest.exists()
    tour.next_step()
    assert tour.result() == 1 and tour.cfg.tour_done and dest.is_dir()
    tour.cfg.save()
    pref = Preferences(config.load())
    # The offscreen Qt platform can expose only bundled fonts.
    if pref.family.count() == 1:
        pref.family.addItem("Test Sans", "Test Sans")
    pref.theme.setCurrentText("Nordic")
    pref.updates.setCurrentIndex(1)
    pref.family.setCurrentIndex(1)
    pref.commit()
    assert config.load().theme == "Nordic" and config.load().updates == "notify"
    assert config.load().font == pref.family.currentText()
    grid = Gallery(cfg)
    grid.show()
    try:
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and (not grid.by_path or grid.active):
            app.processEvents()
            time.sleep(0.01)
        assert grid.grid.count() == 1 and not grid.grid.item(0).icon().isNull()
        assert grid.grid.visualItemRect(grid.grid.item(0)).height() >= 180
        grid.search.setText("unmatched")
        assert not grid.develop.isEnabled()
        grid.search.clear()
        assert grid.develop.isEnabled()
        editor = Editor([original], 0, cfg)
        editor.show()
        app.processEvents()
        editor.sliders["fade"].setValue(40)
        editor.crop.click()
        editor.canvas.box = QRectF(0.1, 0.2, 0.4, 0.6)
        assert not editor.grab().isNull()
        editor.crop.click()
        editor.compare.click()
        assert editor.history.current.crop == (0.1, 0.2, 0.5, 0.8)
        assert Path(ExportOptions(editor, editor.history, cfg.dest).folder.text()) == dest
        editor.reject()
        next_editor = Editor([original], 0, cfg)
        assert next_editor.sliders["fade"].value() == 40
        next_editor.reset.click()
        assert History(original).current == Edit()
        next_editor.undo.click()
        assert History(original).current.fade == 40
        next_editor.reject()
    finally:
        grid.reject()


@pytest.mark.parametrize("exit_method", ["back", "escape", "close"])
def test_gallery_returns_to_hidden_main_window(tmp_path, monkeypatch, exit_method):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config.Settings, "gallery_paths", lambda self: [tmp_path])
    window = Window(config.Settings(tour_done=True), offline=True)
    opened = []

    def dismiss():
        gallery = app.activeModalWidget()
        if not isinstance(gallery, Gallery):
            return
        opened.append(gallery)
        if exit_method == "back":
            gallery.back.click()
        elif exit_method == "escape":
            QTest.keyClick(gallery.search, Qt.Key.Key_Escape)
        else:
            gallery.close()

    try:
        assert not window.isVisible()
        QTimer.singleShot(0, dismiss)
        window.gallery()
        assert opened and opened[0].closed
        assert window.isVisible() and not window.isMinimized()
        assert not window.exiting and window.timer.isActive()
    finally:
        window.finish()
        window.hide()


def test_live_track_zoom_and_reset():
    track = Track()
    track.update(Fix("xp", 0, 179.999, 0, at=5), 2)
    ground = track.width_km
    track.update(Fix("xp", 0, -179.999, 0, at=6), 2)
    assert 425 < track.knots < 440 and track.heading == 90 and track.width_km > ground
    track.update(Fix("xp", 0, -179.998, 10000, at=7), 3)
    assert len(track.points) == 1 and track.knots == 0 and track.width_km > ground
    track.update(None, None)
    assert not track.points
