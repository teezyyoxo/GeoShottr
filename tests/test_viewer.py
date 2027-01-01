import os
import time
from threading import Event

import piexif
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from geoshottr import config, viewer
from geoshottr.app import theme
from geoshottr.develop import Edit, History
from geoshottr.domain import Fix
from geoshottr.editor import Editor
from geoshottr.export import export
from geoshottr.gallery import Gallery, description
from geoshottr.viewer import Viewer, read_photo


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(config, "DATA", tmp_path / "profile")
    application = QApplication.instance() or QApplication([])
    theme(config.Settings(theme="Dark"))
    return application


def wait_for(predicate):
    deadline = time.monotonic() + 6
    while not predicate():
        assert time.monotonic() < deadline, "Timed out waiting for photo"
        QTest.qWait(10)
    QApplication.processEvents()


def test_full_resolution_and_physical_pixels(app, tmp_path):
    path = tmp_path / "wing@2x.png"
    source = Image.new("RGB", (3840, 2160), "#235689")
    # Odd/even lines reveal even half a pixel of unwanted filtering at 100%.
    for x in range(1900, 1940):
        source.paste("white" if x % 2 else "black", (x, 0, x + 1, 2160))
    source.save(path)
    history = History(path)
    history.change(Edit(crop=(0.1, 0.2, 0.4, 0.8), fade=50))
    before = path.read_bytes(), history.file.read_bytes()
    v = Viewer([path], 0)
    v.show()
    try:
        wait_for(lambda: v.job is None)
        canvas = v.canvas
        assert v.fit.isChecked() and not v.actual.isChecked()
        assert canvas.image.size() == QSize(3840, 2160)
        assert canvas.image.devicePixelRatio() == 1
        # Film bands belong to the grid only. Check both edges of the fitted photo.
        fitted = canvas.fitted_size()
        origin = canvas.offset(fitted)
        screen = canvas.grab().toImage()
        for y in (origin.y(), origin.y() + fitted.height() - 1):
            assert screen.pixelColor(origin.x() + fitted.width() // 4, y).name() == "#235689"
        assert not v.previous.isEnabled() and not v.next.isEnabled()
        v.actual.click()
        v.actual.click()
        assert v.actual.isChecked() and canvas.actual and not v.fit.isChecked()
        offset = canvas.offset(canvas.image.size())
        screen = canvas.grab().toImage()
        assert screen.size() == canvas.viewport()
        for y in (0, screen.height() - 1):
            for x in range(1900, 1940):
                assert screen.pixelColor(offset.x() + x, y).red() == (255 if x % 2 else 0)
        center = canvas.rect().center()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(canvas, center + QPoint(50, 40))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(50, 40))
        assert canvas.pan == QPoint(50, 40) * canvas.devicePixelRatioF()
        QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=center)
        assert v.fit.isChecked() and canvas.pan.isNull()
        QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(50, 0))
        assert v.actual.isChecked() and canvas.pan.x() < 0
        QTest.keyClick(canvas, Qt.Key.Key_Escape)
        assert not v.isVisible()
        assert before == (path.read_bytes(), history.file.read_bytes())
    finally:
        v.close()


def test_reader_keeps_high_bit_depth_and_exif_orientation(app, tmp_path):
    path = tmp_path / "panel.png"
    data = QImage(32, 48, QImage.Format.Format_RGBX64)
    data.fill(QColor.fromRgbF(0.111, 0.312, 0.632))
    assert data.save(str(path))
    photo = read_photo(path)
    assert photo.image.depth() == 64
    assert photo.image.pixelColor(2, 5).rgba64().red() == data.pixelColor(2, 5).rgba64().red()
    jpeg = tmp_path / "vertical.jpg"
    orientation = Image.Exif()
    orientation[274] = 6
    Image.new("RGB", (48, 32)).save(jpeg, exif=orientation)
    assert read_photo(jpeg).image.size() == QSize(32, 48)


@pytest.mark.parametrize("feet,expected", [(True, "-100 ft"), (False, "-30 m")])
def test_location_across_gallery_viewer_and_edit(app, tmp_path, monkeypatch, feet, expected):
    raw = tmp_path / "flight.png"
    Image.new("RGB", (144, 80), "green").save(raw)
    photo = export(raw, Fix("msfs", 33.75, -84.39, -30.48))[0]
    monkeypatch.setattr(config.Settings, "gallery_paths", lambda self: [photo.parent])
    cfg = config.Settings(feet=feet, dest=str(photo.parent))
    gallery = Gallery(cfg)
    gallery.show()
    dialog = Viewer([photo, raw], 0, feet=feet)
    dialog.show()
    editor = Editor([photo], 0, cfg)
    try:
        wait_for(lambda: photo in gallery.by_path and not gallery.active and dialog.job is None)
        tile = gallery.by_path[photo]
        assert f"33.750° N  84.390° W · {expected}" in tile.text()
        assert "Atlanta, GA" in tile.text() and dialog.place.text() == "Atlanta, GA"
        for detail in (tile.toolTip(), dialog.position.text(), editor.meta.text()):
            assert all(s in detail for s in ("33.75000° N", "84.39000° W", expected))
        for width in (1150, 730, 1150):
            gallery.resize(width, 650)
            app.processEvents()
            assert gallery.develop.y() == gallery.back.y() == gallery.reveal.y()
            assert gallery.grid.geometry().bottom() >= gallery.height() - 16
            assert gallery.filters.y() + gallery.filters.height() <= gallery.grid.y()
            assert gallery.develop.geometry().right() <= width
            assert not gallery.filters.geometry().intersects(gallery.reveal.geometry())
            assert gallery.empty.isHidden()
        dialog.next.click()
        wait_for(lambda: dialog.job is None)
        assert dialog.place.isHidden() and not dialog.position.text()
    finally:
        editor.reject()
        dialog.reject()
        gallery.reject()


def test_legacy_feet_are_specific_to_old_exporter(tmp_path):
    path = tmp_path / "legacy.jpg"
    tags = {271: b"Microsoft Flight Simulator", 272: b"iPhone 19 Pro Max"}
    dms = ((1, 1), (30, 1), (0, 1))
    gps = {1: b"S", 2: dms, 3: b"E", 4: dms, 6: (10000, 1)}

    def read():
        data = piexif.dump({"0th": tags, "GPS": gps})
        Image.new("RGB", (30, 30)).save(path, exif=data)
        before = path.read_bytes()
        location = description(path)[1]
        assert before == path.read_bytes() and location.position == (-1.5, 1.5)
        return location

    location = read()
    assert "10,000 ft" in location.display(True) and "3,048 m" in location.display(False)
    gps[5] = 0
    assert read().metres == 10000
    del gps[5]
    tags.clear()
    assert read().metres == 10000
    gps[6] = (0, 1)
    assert read().display(True).endswith("0 ft")
    del gps[6]
    assert read().display(False) == "1.50000° S   1.50000° E"


def test_filtered_gallery_activation_and_edit_handoff(app, tmp_path, monkeypatch):
    paths = [tmp_path / name for name in ("route A.jpg", "hidden.png", "route B.webp")]
    for i, path in enumerate(paths):
        Image.new("RGB", (90 + i, 50)).save(path)
        os.utime(path, (100000 - i, 100000 - i))
    monkeypatch.setattr(config.Settings, "gallery_paths", lambda self: [tmp_path])
    gallery = Gallery(config.Settings())
    gallery.show()
    calls = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: calls.append("browse"))

    def view(dialog):
        calls.append(("view", dialog.paths, dialog.index))
        dialog.show()
        wait_for(lambda: dialog.job is None)
        if dialog.index == 0:
            QTest.keyClick(dialog.canvas, Qt.Key.Key_Left)
            QTest.keyClick(dialog.canvas, Qt.Key.Key_Right)
            wait_for(lambda: dialog.job is None)
            calls.append(("right", dialog.canvas.image.width(), dialog.next.isEnabled()))
            QTest.keyClick(dialog.canvas, Qt.Key.Key_Escape)
        else:
            dialog.fit.setFocus()
            QTest.keyClick(dialog.fit, Qt.Key.Key_Left)
            wait_for(lambda: dialog.job is None)
            dialog.edit.click()
        return dialog.result()

    def edit(dialog):
        calls.append(("edit", dialog.paths, dialog.index))
        dialog.reject()

    monkeypatch.setattr(Viewer, "exec", view)
    monkeypatch.setattr(Editor, "exec", edit)
    try:
        wait_for(lambda: len(gallery.by_path) == 3 and not gallery.active)
        gallery.search.setText("route")
        app.processEvents()
        visible = [paths[0], paths[2]]
        grid = gallery.grid
        target = grid.visualItemRect(gallery.by_path[paths[0]]).center()
        QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=target)
        QTest.mouseDClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=target)
        assert calls == [("view", visible, 0), ("right", 92, False)]
        assert grid.currentItem() is gallery.by_path[paths[2]]
        assert not (config.DATA / "edits").exists()
        QTest.keyClick(grid, Qt.Key.Key_Return)
        assert calls[2:] == [("view", visible, 1), ("edit", visible, 0)]
        assert gallery.search.text() == "route" and grid.currentItem() is gallery.by_path[paths[0]]
        gallery.develop.click()
        assert calls[4:] == [("edit", visible, 0)]
    finally:
        gallery.close()


def test_rapid_browse_unavailable_file_and_close(app, monkeypatch, tmp_path):
    first, missing, last = [tmp_path / name for name in ("a.png", "missing.png", "b.png")]
    Image.new("RGB", (70, 50)).save(first)
    Image.new("RGB", (120, 60)).save(last)
    started, resume = Event(), Event()

    def slow(path):
        if path == first:
            started.set()
            resume.wait(5)
        return read_photo(path)

    monkeypatch.setattr(viewer, "read_photo", slow)
    v = Viewer([first, missing, last], 0)
    v.show()
    try:
        wait_for(started.is_set)
        QTest.keyClick(v.canvas, Qt.Key.Key_Right)
        QTest.keyClick(v.canvas, Qt.Key.Key_Right)
        assert not v.edit.isEnabled() and v.index == 2
        resume.set()
        wait_for(lambda: v.job is None)
        assert v.canvas.image.width() == 120 and v.filename.toolTip() == last.name
        v.previous.click()
        wait_for(lambda: v.job is None)
        assert not v.edit.isEnabled() and v.canvas.image.isNull() and v.canvas.message
        v.next.click()
        wait_for(lambda: v.job is None)
        assert v.edit.isEnabled()
        v.load(0)
        v.close()
        assert v.job is None and not v.poll.isActive()
    finally:
        resume.set()
        v.close()
