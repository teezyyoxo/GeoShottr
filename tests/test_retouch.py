import json
import time
from dataclasses import replace

import pytest
from PIL import Image, ImageChops, ImageDraw
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from geoshottr import config
from geoshottr.app import theme
from geoshottr.develop import Edit, History, render
from geoshottr.domain import Fix
from geoshottr.editor import Editor
from geoshottr.export import export
from geoshottr.film import STOCKS
from geoshottr.filmstrip import CAPTION, rail_height, stamp_path
from geoshottr.gallery import Gallery, description
from geoshottr.retouch import Stroke, retouch, toolbar


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "profile")
    qt = QApplication.instance() or QApplication([])
    theme(config.Settings(theme="Graphite"))
    return qt


def wait_for(fn):
    deadline = time.monotonic() + 7
    while not fn():
        QApplication.processEvents()
        time.sleep(0.012)
        if time.monotonic() > deadline:
            pytest.fail("Timed out waiting for the editor")
    QTest.qWait(20)


def cockpit():
    image = Image.new("RGB", (2560, 1440), (183, 115, 118))
    draw = ImageDraw.Draw(image)
    draw.line([(832, 36), (1728, 36)], fill=(241, 230, 228), width=2)
    draw.polygon(((1264, 38), (1296, 38), (1280, 50)), fill=(241, 230, 228))
    draw.rectangle((900, 680, 980, 760), fill="blue")
    return image


def test_films_repeatable_and_adjustable():
    base = Image.linear_gradient("L").convert("RGB")
    outputs = set()
    for name in STOCKS:
        edit = Edit(look=name)
        image = render(base, edit)
        assert image.tobytes() == render(base, edit).tobytes()
        assert render(base, replace(edit, amount=0)).tobytes() == base.tobytes()
        outputs.add(image.tobytes())
    assert len(outputs) == 6 and base.tobytes() not in outputs
    mono = render(base, Edit(look="Mono 1600"))
    assert mono.getchannel(0).tobytes() == mono.getchannel(2).tobytes()
    assert render(base, Edit(grain=32)).tobytes() != base.tobytes()
    assert render(base, Edit(halation=45)).tobytes() != base.tobytes()


@pytest.mark.parametrize("width", [1280, 1920, 2560, 3840])
def test_handle_requires_center_triangle(width):
    image = cockpit().resize((width, round(width * 9 / 16)))
    handle = toolbar(image)
    assert handle and handle.tool == "handle"
    result = retouch(image, (handle,))
    assert not toolbar(result)
    top = result.crop((0, 0, width, round(0.04 * image.height)))
    assert all(high - low < 6 for low, high in top.getextrema())
    plain = Image.new("RGB", image.size, "gray")
    ImageDraw.Draw(plain).line([(0, 30), (width, 30)], width=2, fill="white")
    assert toolbar(plain) is None
    assert toolbar(Image.new("RGB", (50, 40))) is None


def test_handle_preserves_a_smooth_sky_gradient():
    original = Image.new("RGB", (2560, 1440))
    for y in range(85):
        original.paste((195 - y, 117 - y, 132 - y), (0, y, 2560, y + 1))
    image = original.copy()
    draw = ImageDraw.Draw(image)
    draw.line([(832, 36), (1728, 36)], fill="white", width=2)
    draw.polygon(((1264, 38), (1296, 38), (1280, 50)), fill="white")
    repaired = retouch(image, (toolbar(image),))
    assert all(high <= 1 for _, high in ImageChops.difference(repaired, original).getextrema())


def test_heal_clone_erase_and_clip():
    base = Image.new("RGB", (300, 200), (90, 130, 150))
    ImageDraw.Draw(base).rectangle((149, 99, 151, 101), fill="white")
    dot = Stroke("heal", ((0.5, 0.5),), 0.09, 0)
    healed = retouch(base, (dot,))
    assert max(abs(a - b) for a, b in zip(healed.getpixel((150, 100)), (90, 130, 150), strict=True)) < 3
    clone = Stroke("clone", ((0.75, 0.5),), 0.06, 0, 100, (-0.25, 0))
    painted = retouch(base, (clone,))
    assert painted.getpixel((225, 100)) == (255, 255, 255)
    assert retouch(base, (clone, replace(clone, tool="erase"))).tobytes() == base.tobytes()
    assert retouch(base, (replace(clone, offset=(0.6, 0)),)).tobytes() == base.tobytes()
    faded = retouch(base, (replace(clone, opacity=50),))
    assert 165 < faded.getpixel((225, 100))[0] < 180
    edit = Edit(crop=(0.4, 0.2, 0.9, 0.8), strokes=(clone,), look="Mono 1600")
    assert (
        render(base, edit, overlay=True).getpixel((105, 60))[0]
        > render(base, edit, overlay=True).getpixel((105, 60))[2]
    )
    assert base.getpixel((150, 100)) == (255, 255, 255)


def test_steps_and_version_links(app, tmp_path):
    raw = tmp_path / "raw.png"
    cockpit().save(raw)
    [photo] = export(raw, Fix("msfs", 34, -83, 1900, tail="N122GS", flight="320"))
    before = photo.read_bytes()
    h = History(photo)
    h.change(Edit(warmth=3))
    data = json.loads(h.file.read_text())
    data.pop("brushes")
    for state in data["edits"]:
        state.pop("grain")
        state.pop("halation")
    h.file.write_text(json.dumps(data))
    h = History(photo)
    assert not h.unavailable and h.current.warmth == 3
    handle = toolbar(cockpit())
    h.change(Edit(strokes=(handle,)))
    h.change(replace(h.current, look="Slide 50", crop=(0.1, 0, 0.9, 1)))
    assert len(json.loads(h.file.read_text())["brushes"]) == 1
    new = History(photo)
    new.move(-1)
    assert new.current.strokes == (handle,)
    out = new.export(tmp_path, "clean", "PNG", 0, 100, True)
    assert description(out) == description(photo)
    assert History(out).current == new.current
    with Image.open(out) as image:
        assert not toolbar(image)
    clean = History(out)
    clean.change(Edit())
    assert not History(out).current.strokes
    assert History(photo).current.strokes
    new.move(1)
    assert new.current.look == "Slide 50"
    assert photo.read_bytes() == before
    broken = json.loads(new.file.read_text())
    broken["brushes"][0]["points"] = [[0.45, 12]]
    new.file.write_text(json.dumps(broken))
    assert History(photo).unavailable


def test_editor_zoom_crop_sample_and_undo(app, tmp_path):
    path = tmp_path / "flight.png"
    cockpit().save(path)
    editor = Editor([path], 0, config.Settings())
    editor.show()
    canvas = editor.canvas

    def click(point, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.mouseClick(
            canvas, Qt.MouseButton.LeftButton, modifier, canvas.screen_point(point).toPoint()
        )

    def ready():
        wait_for(lambda: editor.preview_job.done() and bool(canvas.tool))
        assert "failed" not in editor.note.text().lower()

    try:
        editor.mode.buttons[2].click()
        ready()
        editor.remove_handle.click()
        ready()
        assert editor.history.current.strokes[0].tool == "handle"
        editor.apply(replace(editor.history.current, crop=(0.2, 0.1, 0.8, 0.9)))
        ready()
        editor.actual.click()
        app.processEvents()
        assert canvas.zoom == 1
        editor.brush.buttons[1].click()
        ready()
        click((940 / 2560, 0.5))
        assert canvas.anchor and len(editor.history.current.strokes) == 1
        click((0.5, 0.5))
        ready()
        clone = editor.history.current.strokes[-1]
        assert clone.tool == "clone" and clone.points[0] == pytest.approx((0.5, 0.5), abs=0.002)
        assert (
            canvas.image.pixelColor(canvas.image.width() // 2, canvas.image.height() // 2).blue() == 255
        )
        editor.brush.buttons[2].click()
        ready()
        click((0.5, 0.5))
        ready()
        assert (
            canvas.image.pixelColor(canvas.image.width() // 2, canvas.image.height() // 2).blue() == 118
        )
        editor.undo.click()
        ready()
        assert History(path).current.strokes[-1] == clone
        editor.redo.click()
        ready()
        editor.brush.buttons[0].click()
        ready()
        center = canvas.rect().center()
        QTest.mousePress(canvas, Qt.MouseButton.RightButton, pos=center)
        QTest.mouseMove(canvas, center + QPoint(50, 40))
        QTest.mouseRelease(canvas, Qt.MouseButton.RightButton, pos=center + QPoint(50, 40))
        app.processEvents()
        assert canvas.pan.x() > 0
        click((0.5, 0.5))
        click((0.53, 0.55), Qt.KeyboardModifier.ShiftModifier)
        ready()
        assert len(editor.history.current.strokes[-1].points) == 2
        editor.fit_button.click()
        editor.show_mask.click()
        ready()
        assert editor.show_mask.isChecked() and not canvas.zoom
        editor.compare.click()
        wait_for(lambda: not canvas.tool)
        assert canvas.compare
        editor.mode.buttons[1].click()
        editor.stocks["Amber 200"].click()
        assert editor.history.current.look == "Amber 200"
        editor.reset.click()
        assert History(path).current == Edit()
    finally:
        editor.reject()


def test_upright_film_stamps():
    # An 8 has seven separate bars, with upper and lower stems aligned.
    eight = stamp_path("8")
    assert len(eight.toSubpathPolygons()) == 7
    for x in (0.5, 6.5):
        assert eight.contains(QPointF(x, 3))
        assert eight.contains(QPointF(x, 8))
        assert not eight.contains(QPointF(x, 5.5))
    assert all(not stamp_path(c).isEmpty() for c in "GEOSHOTTRA0123456789")
    assert stamp_path("21A").boundingRect().width() < stamp_path("20A").boundingRect().width()


@pytest.mark.parametrize("style", ["Graphite", "Light"])
def test_separate_frames_with_flush_film_bands(app, tmp_path, monkeypatch, style):
    theme(config.Settings(theme=style))
    for i in range(8):
        width = (160, 240, 90)[i % 3]
        Image.new("RGB", (width, 90), "navy").save(tmp_path / f"{i}.png")
    monkeypatch.setattr(config.Settings, "gallery_paths", lambda self: [tmp_path])
    gallery = Gallery(config.Settings())
    gallery.show()
    grid = gallery.grid
    try:
        wait_for(lambda: grid.count() == 8 and not gallery.active)
        for width, cols in ((1150, 3), (730, 2), (1390, 4)):
            gallery.resize(width, 750)
            QTest.qWait(70)
            rect = grid.visualItemRect(grid.item(0))
            assert grid.visualItemRect(grid.item(cols - 1)).top() == rect.top()
            next_row = grid.visualItemRect(grid.item(cols))
            assert next_row.top() - rect.bottom() > 12
            assert grid.itemAt(rect.center().x(), rect.bottom() + 6) is None
            shot = grid.viewport().grab().toImage()
            scale = shot.devicePixelRatio()
            background = shot.pixelColor(0, 0)
            for column in range(cols):
                frame = grid.visualItemRect(grid.item(column))
                rail = rail_height(frame.width())
                end = frame.bottom() + 1 - CAPTION
                if column:
                    gap = frame.left() - rect.right() - 1
                    assert gap >= 16
                    mid = frame.left() - gap // 2
                    assert grid.itemAt(mid, frame.center().y()) is None
                    for y in (12, end - 12):
                        assert shot.pixelColor(round(mid * scale), round(y * scale)) == background
                # The first and last rows of the aperture must contain photo
                # pixels even for a selected, square or ultrawide thumbnail.
                for y in (frame.top() + rail + 0.5, end - rail - 0.5):
                    for x in (frame.left() + 5, frame.center().x(), frame.right() - 5):
                        assert shot.pixelColor(int(x * scale), int(y * scale)).name() == "#000080"
                for k in range(8):
                    x = round((frame.left() + (k + 0.5) * frame.width() / 8) * scale)
                    assert shot.pixelColor(x, round(12 * scale)).lightness() > 120
                    assert shot.pixelColor(x, round((end - 12) * scale)).lightness() > 120
                rect = frame
    finally:
        gallery.reject()
