"""Read-only X-Plane RREF subscriptions and the optional XPLM panel protocol."""

import socket
import struct
import sys
import time
from pathlib import Path

from .diagnostics import log
from .domain import Fix
from .engine import Job
from .simulators import matches, running_xp, xp_edition

REFS = ("latitude", "longitude", "elevation")


def subscription(index, hz):
    name = ("sim/flightmodel/position/" + REFS[index]).encode()
    return b"RREF\0" + struct.pack("<ii400s", hz, index, name)


def parse_rref(data):
    if not data.startswith(b"RREF") or len(data) < 13 or (len(data) - 5) % 8:
        return {}
    return {k: v for k, v in struct.iter_unpack("<if", data[5:]) if 0 <= k < 3}


def xplane(engine):
    address = ("127.0.0.1", engine.config.port)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.25)

        def subscribe(hz):
            for i in range(3):
                try:
                    sock.sendto(subscription(i, hz), address)
                except OSError:
                    pass

        due = last = 0.0
        check = 0.0
        edition = ""
        connected = False
        batch: dict[int, tuple[float, float]] = {}
        try:
            while not engine.stop.is_set():
                now = time.monotonic()
                if now >= check:
                    current = running_xp(engine.config)
                    if current != edition:
                        batch.clear()
                        engine.positions.clear("xp")
                        due = last = 0.0
                        connected = False
                    edition = current
                    check = now + 1
                if not edition:
                    engine.stop.wait(0.5)
                    continue
                if now - last > 2 and now >= due:
                    if connected:
                        log.info("provider=xp RREF disconnected")
                        connected = False
                    batch.clear()
                    subscribe(5)
                    due = now + 4
                try:
                    data, sender = sock.recvfrom(4096)
                except ConnectionResetError:
                    engine.stop.wait(0.25)
                    continue
                except TimeoutError:
                    continue
                if sender != address:
                    continue
                now = time.monotonic()
                for k, v in parse_rref(data).items():
                    batch[k] = (now, v)
                if len(batch) != 3 or any(now - t > 0.25 for t, v in batch.values()):
                    continue
                try:
                    fix = Fix(
                        "xp",
                        batch[0][1],
                        batch[1][1],
                        batch[2][1],
                        edition=edition if edition != "xp" else "",
                    )
                except ValueError:
                    batch.clear()
                    continue
                if not connected:
                    log.info("provider=xp RREF connected")
                    connected = True
                engine.positions.put(fix)
                last = now
                batch.clear()
        finally:
            subscribe(0)


def finish_pending(e, now):
    with e.lock:
        for root, (since, fix, images) in list(e.pending.items()):
            if (images and now - since > 0.8) or now - since > 5:
                del e.pending[root]
                if len(images) == 1 and not e.paused:
                    e.queue_job(Job(images[0], fix, next(e.seq)))
                else:
                    e.last["xp"] = "No unique capture"
                    e.alert("X-Plane capture was missing or ambiguous. Check the Output folder.")


def plugin(e, port=49736):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            e.plugin_port = sock.getsockname()[1]
        except OSError:
            e.alert("X-Plane panel port is already in use.")
            return
        sock.settimeout(0.1)
        previous: dict[tuple, int] = {}
        while not e.stop.is_set():
            finish_pending(e, time.monotonic())
            try:
                data, sender = sock.recvfrom(4096)
            except (TimeoutError, ConnectionResetError):
                continue
            if sender[0] != "127.0.0.1":
                continue
            try:
                proto, seq, timestamp, cmd, lat, lon, alt, root = data.decode().split(" ", 7)
                if abs(time.time() * 1000 - int(timestamp)) > 2000:
                    continue
                if proto != "GS2" or cmd not in ("ping", "pause", "resume", "shot"):
                    continue
                number = int(seq)
                edition = xp_edition(e.config, root)
                fix = Fix(
                    "xp", float(lat), float(lon), float(alt), edition=edition if edition != "xp" else ""
                )
                output = (Path(root) / "Output").resolve()
                match = (
                    bool(edition)
                    and e.config.permits_panel(edition)
                    and any(
                        matches(sim, edition) and Path(folder).resolve() == output
                        for folder, sim, _ in e.config.folders
                    )
                )
            except (ValueError, OSError, OverflowError):
                continue
            if match:
                if number > previous.get(sender, -1):
                    e.positions.put(fix)
                    previous[sender] = number
                    if cmd in ("pause", "resume"):
                        e.pause(cmd == "pause")
                    elif cmd == "shot" and not e.paused:
                        with e.lock:
                            if output not in e.pending:
                                e.pending[output] = (time.monotonic(), fix, [])
                                e.last["xp"] = "Waiting for PNG"
            state = 0 if not match else 2 if e.paused else 1
            reply = f"GS2 {number} {state} {e.config.mode} {int(e.config.feet)} {e.last['xp']}"
            sock.sendto(reply.encode(), sender)


def providers(e):
    if e.config.active("xp"):
        e.spawn("xplane", lambda: xplane(e))
        if e.config.permits_panel("xp"):
            e.spawn("xplm", lambda: plugin(e))
    if sys.platform == "win32" and e.config.active("msfs"):
        from .panel import serve
        from .windows import Windows

        try:
            e.windows = Windows(e)
        except (OSError, AttributeError):
            e.alert("Missing Windows bridge. Repair GeoShottr or build the native library.")
            return
        e.spawn("simconnect", e.windows.run)
        e.spawn("frames", e.windows.capture_loop)
        if e.config.permits_panel("msfs"):
            e.spawn("toolbar", lambda: serve(e))
