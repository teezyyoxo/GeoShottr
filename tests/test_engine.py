import http.client
import io
import json
import os
import re
import socket
import struct
import time
from contextlib import contextmanager
from threading import Thread
from types import SimpleNamespace

import pytest
from PIL import Image

from geoshottr.config import Settings, chord
from geoshottr.domain import Fix, Positions
from geoshottr.engine import Engine, Job
from geoshottr.panel import server
from geoshottr.providers import (
    REFS,
    VERSION_REF,
    parse_rref,
    plugin,
    subscription,
    xp_build_edition,
)
from geoshottr.windows import Windows


def until(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Timed out waiting for worker")
        time.sleep(0.02)


def png():
    output = io.BytesIO()
    Image.new("RGBA", (160, 90), (23, 41, 52, 128)).save(output, "PNG")
    return output.getvalue()


def test_sessions():
    fixes = Positions()
    fixes.put(Fix("msfs", 35, 20, 5, at=10))
    assert fixes.nearest("msfs", 11.01) is None
    fixes.put(Fix("xp", 35, 20, 5, at=10))
    assert fixes.nearest("auto", 10) is None
    fixes.clear("msfs")
    assert fixes.nearest("auto", 10).sim == "xp"
    fixes.put(Fix("xp", 12, 30, 0, at=10.2))
    assert fixes.sessions["xp"] == 1 and len(fixes.history["xp"]) == 1
    fixes.put(Fix("xp", 12, 30, 0, at=32))
    assert fixes.nearest("xp", 10) is None


def test_rref():
    assert len(subscription(1, 5)) == 413
    assert subscription(1, 5).startswith(
        b"RREF\0" + struct.pack("<ii", 5, 1) + b"sim/flightmodel/position/longitude\0"
    )
    packet = b"RREF," + struct.pack("<ifif", 2, 3048, 0, -10.25)
    assert parse_rref(packet) == {0: -10.25, 2: 3048}
    assert not parse_rref(packet[:-1])
    assert not parse_rref(b"DATA," + packet[5:])
    assert b"sim/version/xplane_internal_version\0" in subscription(VERSION_REF, 2)
    assert xp_build_edition(115500) == "xp11"
    assert xp_build_edition(120907) == "xp12"
    for unknown in (0, 105105, 130000, float("nan")):
        assert not xp_build_edition(unknown)


def test_live_udp_and_folder_burst(tmp_path, monkeypatch):
    monkeypatch.setattr("geoshottr.providers.running_xp", lambda cfg: "xp")
    data = png()
    (tmp_path / "old.png").write_bytes(data)
    events = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        peer.bind(("127.0.0.1", 0))
        peer.settimeout(3)
        folder = [str(tmp_path), "xp", "*.png"]
        engine = Engine(
            Settings(folders=[folder], sim="xp", port=peer.getsockname()[1], panel=False),
            lambda kind, v: events.append((kind, v)),
        )
        engine.start()
        try:
            assert engine.watching.wait(3)
            for i in range(len(REFS)):
                request, addr = peer.recvfrom(1024)
                assert request == subscription(i, 5 if i < 3 else 2)

            def send(index, value):
                peer.sendto(b"RREF," + struct.pack("<if", index, value), addr)

            send(VERSION_REF, 115500)
            until(lambda: engine.detected["xp"] == "xp11")
            send(1, 120.5)
            time.sleep(0.4)
            send(2, 302)
            send(0, -20)
            time.sleep(0.08)
            assert not engine.positions.nearest("xp")
            send(1, 120.5)
            until(lambda: engine.positions.nearest("xp"))
            assert engine.positions.nearest("xp11")
            send(VERSION_REF, 120907)
            peer.sendto(b"RREF," + struct.pack("<ififif", 2, 302, 0, -20, 1, 120.5), addr)
            until(lambda: engine.positions.nearest("xp12"))
            assert not engine.positions.nearest("xp11")
            (tmp_path / "other.txt").write_bytes(data)
            engine.pause(True)
            path = tmp_path / "paused.png"
            path.write_bytes(data)
            until(lambda: path in engine.seen)
            engine.pause(False)
            for i in range(20):
                peer.sendto(b"RREF," + struct.pack("<ififif", 2, 302, 0, -20, 1, 120.5), addr)
                path = tmp_path / f"X-Plane {i}.png"
                path.write_bytes(data[:8])
                time.sleep(0.018)
                with path.open("ab") as f:
                    f.write(data[8:])
                engine.detect(path, folder, True)
                time.sleep(0.482)
            until(lambda: len([k for k, v in events if k == "saved"]) == 20, 10)
            assert len(list((tmp_path / "Geotagged").iterdir())) == 20
            assert all(v[1].metres == 302 and v[1].lat == -20 for k, v in events if k == "saved")
            assert all(v[1].edition == "xp12" for k, v in events if k == "saved")
            assert not any(k == "error" for k, v in events)
            until(lambda: engine.positions.nearest("xp") is None)
            until(lambda: not engine.detected["xp"])
            (tmp_path / "disconnected.png").write_bytes(data)
            until(lambda: engine.last_error)
            assert "fresh" in engine.last_error
        finally:
            engine.shutdown()
        assert not any(t.is_alive() for t in engine.threads)
        # While waiting for a stale position the provider can queue a 5 Hz
        # resubscription. Check each complete batch through the final unsubscribe.
        while True:
            batch = [peer.recvfrom(1024) for _ in range(len(REFS))]
            if batch == [(subscription(i, 0), addr) for i in range(len(REFS))]:
                break
            assert batch == [(subscription(i, 5 if i < 3 else 2), addr) for i in range(len(REFS))]


def test_plugin_request(tmp_path):
    out = tmp_path / "Output"
    out.mkdir()
    folder = [str(out), "xp", "*.png"]
    e = Engine(Settings(folders=[folder]), lambda *_: None)
    e.spawn("plugin", lambda: plugin(e, 0))
    try:
        until(lambda: e.plugin_port)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(2)

            def call(n, action, details=""):
                proto = "GS3" if details else "GS2"
                packet = f"{proto} {n} {int(time.time() * 1000)} {action} -12 34 56 {details}{tmp_path}"
                s.sendto(packet.encode(), ("127.0.0.1", e.plugin_port))
                return s.recvfrom(1024)[0].split()[2]

            assert call(1, "pause") == b"2"
            assert call(1, "resume") == b"2"
            assert call(2, "resume") == b"1"
            assert call(3, "shot", "1 N45GS ") == b"1"
            p = out / "Simulator.png"
            p.write_bytes(png())
            e.detect(p, folder)
            fix = e.queue.get(timeout=2).fix
            assert fix.lat == -12 and fix.tail == "N45GS" and fix.on_ground
            call(3, "shot")
            assert not e.pending
            call(4, "shot")
            for name in ("a.png", "b.png"):
                path = out / name
                path.write_bytes(png())
                e.detect(path, folder)
            until(lambda: "ambiguous" in e.last_error)
            assert e.queue.empty()
    finally:
        e.shutdown()


def test_toolbar_uses_desktop_port():
    from geoshottr import ROOT
    from geoshottr.panel import PORT

    script = ROOT / "addons/msfs/html_ui/InGamePanels/GeoShottr/GeoShottr.js"
    assert f"http://127.0.0.1:{PORT}" in script.read_text("utf8")
    assert 1024 <= PORT < 49152


def test_msfs_panel():
    e = Engine(Settings(), lambda *_: None)
    actions = []
    e.config.enabled = ["msfs2020", "msfs2024"]
    e.config.plugins = ["msfs2024"]
    e.windows = SimpleNamespace(
        edition="",
        ready=lambda: True,
        request=lambda delay: actions.append(delay) is None,
        actions=SimpleNamespace(unfinished_tasks=0),
    )
    with server(e, 0) as http:
        worker = Thread(target=http.serve_forever)
        worker.start()
        try:
            addr = http.server_address

            def call(method, path, headers=None):
                with http_client(*addr) as conn:
                    conn.request(method, path, headers=headers or {})
                    r = conn.getresponse()
                    return r.status, r.read()

            status, html = call("GET", "/")
            assert status == 200
            token = re.search(rb'"X-GeoShottr":"([a-f0-9]+)"', html)[1].decode()
            assert call("POST", "/now")[0] == 403
            headers = {"X-GeoShottr": token, "Origin": f"http://127.0.0.1:{addr[1]}", "X-Sequence": "1"}
            assert call("GET", "/state", headers)[0] == 403
            e.windows.edition = "msfs2020"
            assert call("POST", "/pause", headers)[0] == 403
            e.windows.edition = "msfs2024"
            assert json.loads(call("GET", "/state", headers)[1])["ready"]
            e.config.msfs2024_capture = "devmode"
            state = json.loads(call("GET", "/state", headers)[1])
            assert state["action"] == "Prepare 8K PNG" and "without UI" in state["guide"]
            e.config.msfs2024_capture = "simconnect"
            state = json.loads(call("GET", "/state", headers)[1])
            assert "BMP" in state["guide"]
            e.config.msfs2024_capture = "window"
            assert call("POST", "/delay", headers)[0] == 409
            headers["X-Sequence"] = str(int(time.time() * 1000))
            assert call("POST", "/delay", headers)[0] == 200
            assert call("POST", "/delay", headers)[0] == 409
            assert actions == [3]
        finally:
            http.shutdown()
            worker.join()


@contextmanager
def http_client(*addr):
    c = http.client.HTTPConnection(*addr, timeout=2)
    try:
        yield c
    finally:
        c.close()


@pytest.mark.parametrize("edition", ["msfs2020", "msfs2024"])
def test_msfs_detected_before_position_and_cleared_after_disconnect(monkeypatch, edition):
    engine = Engine(Settings(enabled=["msfs2020", "msfs2024"]), lambda *_: None)
    monkeypatch.setattr("geoshottr.windows.running_msfs", lambda: edition)

    def connect(binding):
        assert engine.detected["msfs"] == edition
        assert not engine.positions.nearest("msfs")
        return 1

    def poll(*args):
        if not engine.positions.nearest("msfs"):
            return 1
        assert engine.positions.nearest(edition).edition == edition
        engine.stop.set()
        return -1

    api = SimpleNamespace(gs_open=connect, gs_poll=poll, gs_aircraft=lambda _: 0, gs_close=lambda: None)
    monkeypatch.setattr("geoshottr.windows.bridge", lambda: api)
    Windows(engine).run()
    assert not engine.detected["msfs"]
    assert not engine.positions.nearest("msfs")


def test_direct_gates():
    e = Engine(Settings(), lambda *_: None)
    win = Windows.__new__(Windows)
    win.e = e
    win.api = SimpleNamespace(gs_focused=lambda: True)
    assert not win.ready()
    e.positions.put(Fix("msfs", 0, 0, 0))
    assert win.ready()
    win.api.gs_focused = lambda: False
    assert not win.ready()
    win.api.gs_focused = lambda: True
    e.pause(True)
    assert not win.ready()
    assert chord("Ctrl+Shift+G") == "VK_LCONTROL+VK_LSHIFT+g"
    for key in ("Alt+F4", "G", "Ctrl+W", "Ctrl+Ctrl+W"):
        with pytest.raises(ValueError):
            chord(key)


def test_ignore_imports_and_retry_uses_original_fix(tmp_path):
    path = tmp_path / "one.png"
    path.write_bytes(png())
    os.utime(path, (10, 10))
    e = Engine(Settings(), lambda *_: None)
    fix = Fix("xp", 1, 2, 3)
    e.positions.put(fix)
    e.detect(path, [str(tmp_path), "xp", "*.png"])
    assert e.queue.empty()
    e.retry_job = Job(path, fix, 7)
    e.positions.put(Fix("xp", 45, 45, 8000))
    e.retry()
    job = e.queue.get_nowait()
    assert job.fix == fix
    e.process(job)
    assert (tmp_path / "Geotagged/one.png").exists()
