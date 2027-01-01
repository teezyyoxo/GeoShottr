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
from geoshottr.editor import DiscardChanges, Editor, ExportOptions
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
        editor.save_button.click()
        assert not editor.unsaved()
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


@pytest.mark.parametrize("exit_method", ["back", "escape", "close"])
def test_discard_prompt_only_on_exit(original, exit_method, monkeypatch):
    app = QApplication.instance() or QApplication([])
    photo = original.read_bytes()
    h = History(original)
    h.change(Edit(fade=15))
    h.change(Edit(fade=25))
    h.move(-1)
    editor = Editor([original], 0, config.Settings())
    editor.show()
    app.processEvents()
    prompts = []

    def leave():
        if exit_method == "back":
            editor.back.click()
        elif exit_method == "escape":
            QTest.keyClick(editor, Qt.Key.Key_Escape)
        else:
            editor.close()

    def choose(dialog):
        prompts.append(dialog)
        assert dialog.keep.isDefault() and not dialog.discard.isDefault()
        # Exercise the real modal, including safe Escape and Enter defaults.
        if len(prompts) <= 2:
            key = Qt.Key.Key_Escape if len(prompts) == 1 else Qt.Key.Key_Return
            QTimer.singleShot(0, lambda: QTest.keyClick(dialog, key))
        else:
            QTimer.singleShot(0, dialog.discard.click)
        return execute(dialog)

    execute = DiscardChanges.exec
    monkeypatch.setattr(DiscardChanges, "exec", choose)
    editor.sliders["fade"].setValue(60)
    editor.compare.click()
    editor.original.click()
    assert not prompts and editor.unsaved() and editor.save_button.isEnabled()
    for n in (1, 2):
        leave()
        assert editor.isVisible() and editor.history.current.fade == 60
        assert len(prompts) == n and not editor.closed
    leave()
    assert editor.closed and len(prompts) == 3
    restored = History(original)
    assert not restored.dirty and restored.current.fade == 15
    restored.move(1)
    assert restored.current.fade == 25  # Saved redo branch survives the draft.
    assert original.read_bytes() == photo


def test_editor_save_and_clean_exit(original, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(DiscardChanges, "exec", lambda _: pytest.fail("Unexpected prompt"))
    editor = Editor([original], 0, config.Settings())
    editor.show()
    app.processEvents()
    editor.compare.click()
    editor.original.click()
    editor.original.click()
    editor.crop.click()
    editor.crop.click()
    assert not editor.unsaved() and not editor.save_button.isEnabled()
    editor.sliders["fade"].setValue(45)
    QTest.keyClick(editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not editor.unsaved() and not History(original).dirty
    editor.reset.click()
    assert editor.unsaved() and editor.history.current == Edit()
    editor.undo.click()
    assert not editor.unsaved() and editor.history.current.fade == 45
    editor.back.click()
    assert editor.closed
    clean = Editor([original], 0, config.Settings())
    assert clean.history.current.fade == 45
    clean.reject()
    assert clean.closed


@pytest.mark.parametrize("save", [True, False])
def test_one_exit_decision_for_multiple_photos(original, tmp_path, monkeypatch, save):
    app = QApplication.instance() or QApplication([])
    other = tmp_path / "other.png"
    Image.new("RGB", (200, 100), "navy").save(other)
    untouched = [path.read_bytes() for path in (original, other)]
    prompts = []

    def decide(dialog):
        prompts.append(dialog.save.text())
        return 1 if save else dialog.DISCARD

    monkeypatch.setattr(DiscardChanges, "exec", decide)
    editor = Editor([original, other], 0, config.Settings())
    editor.show()
    app.processEvents()
    editor.sliders["contrast"].setValue(20)
    editor.next.click()
    assert editor.index == 1 and not editor.unsaved()
    editor.crop.click()
    editor.canvas.box = QRectF(0.1, 0.2, 0.4, 0.6)
    assert editor.unsaved()
    editor.previous.click()
    assert editor.history.current.contrast == 20
    assert not prompts
    editor.reject()
    assert editor.closed and prompts == ["Save all edits"]
    assert History(original).current == (Edit(contrast=20) if save else Edit())
    assert History(other).current == (Edit(crop=(0.1, 0.2, 0.5, 0.8)) if save else Edit())
    assert all(not History(path).dirty for path in (original, other))
    assert [path.read_bytes() for path in (original, other)] == untouched


def test_recover_unsaved_branch_after_restart(original):
    h = History(original)
    h.change(Edit(look="Golden hour"))
    h.begin_editing()
    for n in range(110):
        h.change(Edit(contrast=n % 50))
    restored = History(original)
    assert restored.dirty and len(restored.edits) == 101
    assert load_tile(original)[3] == "Draft"
    version = restored.export(original.parent, "draft export", "PNG", 0, 95, True)
    assert not History(version).dirty and History(version).current == restored.current
    restored.begin_editing()
    restored.discard()
    assert History(original).current == Edit(look="Golden hour")
    assert History(version).original == original
    assert History(version).current.contrast == 9
    restored.move(-1)
    assert restored.current == Edit()


def test_failed_save_or_discard_keeps_editor_open(original, monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor([original], 0, config.Settings())
    editor.show()
    app.processEvents()
    editor.sliders["fade"].setValue(20)
    warnings = []

    def fail(*args):
        raise OSError("Disk full")

    monkeypatch.setattr(QMessageBox, "warning", lambda p, t, m: warnings.append(m))
    with monkeypatch.context() as patch:
        patch.setattr(config, "atomic", fail)
        for decision in (1, DiscardChanges.DISCARD):
            patch.setattr(DiscardChanges, "exec", lambda _, result=decision: result)
            editor.reject()
            assert editor.isVisible() and editor.unsaved()
            assert editor.history.current.fade == 20 and History(original).dirty
    assert len(warnings) == 2
    editor.save_button.click()
    editor.reject()
    assert editor.closed and not History(original).dirty


@pytest.mark.parametrize("kind", ["PNG", "Original", "cancel", "failure"])
def test_editor_only_saves_after_successful_edited_export(original, tmp_path, monkeypatch, kind):
    app = QApplication.instance() or QApplication([])
    data = original.read_bytes()
    editor = Editor([original], 0, config.Settings(dest=str(tmp_path)))
    prompts = []

    def options(dialog):
        dialog.name.setText("copy" if kind != "failure" else "invalid/name")
        if kind == "Original":
            dialog.kind.setCurrentIndex(dialog.kind.findData("Original"))
        return kind != "cancel"

    def discard(dialog):
        prompts.append(True)
        return dialog.DISCARD

    monkeypatch.setattr(ExportOptions, "exec", options)
    monkeypatch.setattr(DiscardChanges, "exec", discard)
    editor.show()
    app.processEvents()
    editor.sliders["fade"].setValue(30)
    editor.export_button.click()
    if editor.busy:
        editor.reject()
        assert not editor.closed and not prompts
    deadline = time.monotonic() + 6
    while editor.busy and time.monotonic() < deadline:
        QTest.qWait(10)
    assert not editor.busy and not prompts
    assert editor.unsaved() == (kind != "PNG")
    editor.back.click()
    assert editor.closed and len(prompts) == (0 if kind == "PNG" else 1)
    assert original.read_bytes() == data
    assert History(original).current.fade == (30 if kind == "PNG" else 0)
    copy = tmp_path / "copy.png"
    if kind == "PNG":
        assert History(copy).current.fade == 30 and not History(copy).dirty
    elif kind == "Original":
        assert copy.read_bytes() == data
    else:
        assert not copy.exists()


def test_saved_photo_is_excluded_from_other_photo_prompt(original, tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    other = tmp_path / "other.png"
    Image.new("RGB", (200, 100), "green").save(other)
    editor = Editor([original, other], 0, config.Settings())
    decisions = []

    def choose(dialog):
        decisions.append(dialog.save.text())
        return dialog.DISCARD

    monkeypatch.setattr(DiscardChanges, "exec", choose)
    editor.show()
    app.processEvents()
    editor.sliders["fade"].setValue(25)
    editor.next.click()
    editor.sliders["fade"].setValue(50)
    editor.save_button.click()
    assert not decisions and not editor.unsaved()
    editor.close()
    assert decisions == ["Save edits"] and editor.closed
    assert History(original).current == Edit() and History(other).current.fade == 50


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
