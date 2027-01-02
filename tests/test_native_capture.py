"""Exercise native capture handoffs without a running simulator or a real Pictures folder."""

import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from geoshottr import native_capture as native
from geoshottr.config import Settings
from geoshottr.domain import Fix
from geoshottr.engine import Engine
from geoshottr.windows import Windows


def setup_engine(tmp_path, method, emit=lambda *_: None):
    cfg = Settings(
        msfs2024_capture=method,
        native_folder=str(tmp_path / "source"),
        enabled=["msfs2024"],
        dest=str(tmp_path / "output"),
        places=False,
    )
    engine = Engine(cfg.validate(), emit)
    engine.positions.put(Fix("msfs", 33.7, -84.3, 3048, edition="msfs2024", flight="JBU7244"))
    return engine


def test_devmode_8k_real_dimensions_and_fix_at_file_creation(tmp_path):
    inbox = tmp_path / "source"
    inbox.mkdir()
    original = inbox / "flight.png"
    Image.new("RGB", (16, 16)).save(inbox / "existing.png")
    # Prepare an already-rendered frame outside the inbox. Simulate the file
    # appearing after the aircraft has moved, once GeoShottr reports ready.
    frame = tmp_path / "frame.png"
    with Image.new("RGB", (7680, 4320), (17, 31, 74)) as image:
        image.save(frame)

    def save(kind, message):
        if kind == "native":
            assert "8K" in message
            time.sleep(0.06)
            e.positions.put(Fix("msfs", 33.71, -84.3, 4000, edition="msfs2024", flight="JBU7244"))
            original.write_bytes(frame.read_bytes())

    e = setup_engine(tmp_path, "devmode", save)
    job = native.prepare_native(e, 0, None)
    assert job.fix.metres == 4000 and not job.temporary
    e.process(job)
    job.cleanup()
    assert original.read_bytes() == frame.read_bytes()
    tagged = tmp_path / "output/flight.png"
    with Image.open(tagged) as photo:
        assert photo.size == (7680, 4320)
        assert photo.getexif().get_ifd(34853)[6] == 4000
        assert "JBU7244" in photo.getexif()[270]
    data = tagged.read_bytes()
    start = data.index(b"eXIf") - 4
    length = int.from_bytes(data[start : start + 4], "big")
    assert data[:start] + data[start + length + 12 :] == original.read_bytes()


@pytest.mark.parametrize(
    "case,reason",
    [
        ("small", "Expected 7680"),
        ("two", "Multiple"),
        ("paused", "canceled"),
        ("session", "flight changed"),
        ("stale", "No fresh"),
    ],
)
def test_devmode_rejects_wrong_file_or_flight(tmp_path, case, reason):
    def save(kind, message):
        if kind != "native":
            return
        Image.new("RGB", (64, 64)).save(tmp_path / "source/sim.PNG")
        if case == "two":
            Image.new("RGB", (64, 64)).save(tmp_path / "source/extra.png")
        if case == "paused":
            e.pause(True)
        if case == "session":
            e.positions.clear("msfs")
        if case == "stale":
            e.config.native_size = "original"
            e.positions.history.clear()

    e = setup_engine(tmp_path, "devmode", save)
    with pytest.raises(ValueError, match=reason):
        native.prepare_native(e, 0, None)
    assert (tmp_path / "source/sim.PNG").exists() and e.queue.empty()


def test_simconnect_dispatch_and_bitmap_handoff(tmp_path, monkeypatch):
    e = setup_engine(tmp_path, "simconnect")
    bmp = tmp_path / "sim.bmp"
    sent = []

    def shoot():
        sent.append(threading.current_thread())
        Image.new("RGB", (52, 28), (42, 36, 72)).save(bmp)
        return 1

    mock = SimpleNamespace(gs_focused=lambda: True, gs_native_shot=shoot)
    monkeypatch.setattr("geoshottr.windows.bridge", lambda: mock)
    monkeypatch.setattr(native, "bmp_roots", lambda: (tmp_path,))
    win = Windows(e)
    win.edition = "msfs2020"
    assert win.method() == "window"
    win.edition = "msfs2024"
    assert win.request()
    e.spawn("capture-test", win.capture_loop)
    try:
        until = time.monotonic() + 3
        while win.triggers.empty() and time.monotonic() < until:
            time.sleep(0.01)
        win.dispatch_native()
        assert sent == [threading.current_thread()]
        e.last_direct = 0
        assert not win.request()
        job = e.queue.get(timeout=3)
        assert job.temporary and job.fix.flight == "JBU7244"
        before = bmp.read_bytes()
        e.process(job)
        job.cleanup()
        assert not job.path.exists() and bmp.read_bytes() == before
        with Image.open(tmp_path / "output/sim.png") as photo, Image.open(bmp) as source:
            assert photo.tobytes() == source.tobytes()
            assert photo.getexif().get_ifd(34853)[6] == 3048
    finally:
        e.shutdown()


def test_no_fallback_or_existing_file_on_timeout(tmp_path):
    e = setup_engine(tmp_path, "simconnect")
    old = tmp_path / "existing.bmp"
    Image.new("RGB", (50, 20)).save(old)
    before = native.candidates((tmp_path,), ".bmp")
    assert before == {old}
    with pytest.raises(ValueError, match="No native BMP"):
        native.wait_for_file(e, 0, (tmp_path,), ".bmp", before, time.time(), 0.3)
    assert e.queue.empty() and old.exists()


def test_profiles_and_separate_source_folder(tmp_path):
    assert Settings.from_saved({}).msfs2024_capture == "window"
    cfg = setup_engine(tmp_path, "devmode").config
    cfg.folders = [[cfg.native_folder, "auto", "*.png"]]
    with pytest.raises(ValueError, match="separate DevMode"):
        cfg.validate()
    cfg.folders = []
    cfg.native_folder = cfg.dest
    with pytest.raises(ValueError, match="separate DevMode"):
        cfg.validate()
    cfg.native_size = "9k"
    with pytest.raises(ValueError, match="capture method"):
        cfg.validate()
