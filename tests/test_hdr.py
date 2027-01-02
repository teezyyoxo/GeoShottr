"""Exercise real color conversion without a GPU, live flight or personal screenshots."""

import ctypes as c
import struct
import sys
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from geoshottr import ROOT, hdr
from geoshottr.config import Settings
from geoshottr.domain import Fix
from geoshottr.engine import Engine
from geoshottr.export import verify
from geoshottr.windows import Windows, bridge

native = pytest.mark.skipif(
    sys.platform != "win32" or not (ROOT / "build/native/bridge.dll").exists(),
    reason="Requires the compiled Windows capture bridge",
)


def gray(value):
    return struct.pack("<4e", value, value, value, 1)


@native
def test_hdr_viewer_preserves_highlights_and_has_sdr_fallback(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    from geoshottr.viewer import read_photo

    path = tmp_path / "highlights.png"
    values = [0, 1, 2.5, 12.5, 125]
    row = b"".join(gray(x) * 2 for x in values)
    raw = c.create_string_buffer(row * 4)
    hdr.write_png(path, bridge(), c.addressof(raw), 10, 4)
    photo = read_photo(path)
    assert photo.linear.format() == QImage.Format.Format_RGBA16FPx4
    assert photo.image == hdr.tone_map(path)
    reduced = photo.linear.scaled(
        5, 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    for frame, step in [(photo.linear, 2), (reduced, 1)]:
        assert [frame.pixelColor(i * step, 0).redF() for i in range(5)] == pytest.approx(
            values, rel=0.001
        )


@native
def test_hdr_color_and_precision(tmp_path):
    from PySide6.QtGui import QImageReader

    samples = [0, 0.125, 1, 2.5, 5, 12.5, 125]
    red = struct.pack("<4e", 1, 0, 0, 1)
    row = b"".join(map(gray, samples)) + red
    raw = c.create_string_buffer(row * 65)
    path = tmp_path / "frame.png"
    hdr.write_png(path, bridge(), c.addressof(raw), 8, 65)
    assert hdr.is_pq(path)
    assert b"cICP\x09\x10\x00\x01" in path.read_bytes()
    image = QImageReader(str(path)).read()
    assert image.depth() == 64
    # Reference PQ codes for 0, 10, 80, 200, 400, 1000 and 10000 cd/m².
    for y in (0, 64):
        codes = [image.pixelColor(x, y).redF() for x in range(len(samples))]
        assert codes == pytest.approx(
            [0, 0.299699, 0.485857, 0.579133, 0.652579, 0.751827, 1], abs=0.00002
        )
    sdr = hdr.jpeg_image(path)
    assert sdr.size == (8, 65)
    assert sdr.getpixel((7, 64)) == pytest.approx((168, 0, 0), abs=1)
    values = [sdr.getpixel((x, 0))[0] for x in range(len(samples))]
    assert values == sorted(set(values)) and values[0] == 0 and values[-1] == 255
    bad = c.create_string_buffer(gray(float("nan")))
    with pytest.raises(ValueError, match="Invalid HDR"):
        hdr.write_png(path, bridge(), c.addressof(bad), 1, 1)


@pytest.mark.parametrize(
    "mode,extensions", [("png", [".png"]), ("both", [".png", ".jpg"]), ("jpeg", [".jpg"])]
)
@pytest.mark.parametrize("color", [1, pytest.param(2, marks=native)])
def test_direct_outputs(tmp_path, mode, extensions, color):
    from geoshottr.app import thumbnail

    e = Engine(Settings(mode=mode, dest=str(tmp_path)), lambda *_: None)
    fix = e.positions.put(Fix("msfs", 33.64, -84.43, 310.25))
    assert fix.origin == "KATL"
    win = Windows.__new__(Windows)
    win.e = e
    data = c.create_string_buffer((gray(1) if color == 2 else bytes((22, 63, 173, 255))) * (64 * 40))
    freed = []

    def capture(address, width, height, stamp):
        c.cast(address, c.POINTER(c.c_void_p))[0] = c.addressof(data)
        c.cast(width, c.POINTER(c.c_int))[0] = 64
        c.cast(height, c.POINTER(c.c_int))[0] = 40
        c.cast(stamp, c.POINTER(c.c_int64))[0] = int(time.monotonic() * 10_000_000)
        return color

    win.api = SimpleNamespace(
        gs_focused=lambda: True, gs_capture=capture, gs_free=lambda p: freed.append(p.value)
    )
    if color == 2:
        win.api.gs_hdr_rows = bridge().gs_hdr_rows
    win.capture()
    assert freed == [c.addressof(data)]
    job = e.queue.get_nowait()
    try:
        assert job.temporary and job.fix == fix
        e.process(job)
    finally:
        job.cleanup()
    assert not job.path.parent.exists()
    results = list(tmp_path.iterdir())
    assert sorted(p.suffix for p in results) == sorted(extensions)
    for path in results:
        assert verify(path, fix) == (64, 40)
        assert hdr.is_pq(path) == (color == 2 and path.suffix == ".png")
        with Image.open(path) as im:
            pixel = im.getpixel((0, 0))
            if color == 1:
                assert pixel == pytest.approx((173, 63, 22), abs=2)
            elif path.suffix == ".jpg":
                assert pixel == pytest.approx((168, 168, 168), abs=1)
            else:
                assert thumbnail(path).pixelColor(0, 0).red() == pytest.approx(168, abs=1)


def test_ambiguous_display_stops_capture():
    win = Windows.__new__(Windows)
    win.api = SimpleNamespace(gs_capture=lambda *_: -2)
    with pytest.raises(ValueError, match="Display mode"):
        win.capture()
