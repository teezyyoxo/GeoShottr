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

REFS = (
    "sim/flightmodel/position/latitude",
    "sim/flightmodel/position/longitude",
    "sim/flightmodel/position/elevation",
    "sim/flightmodel/failures/onground_any",
    *(f"sim/aircraft/view/acf_tailnum[{i}]" for i in range(21)),
    "sim/version/xplane_internal_version",
    *(f"sim/aircraft/view/acf_ICAO[{i}]" for i in range(4)),
)
VERSION_REF = REFS.index("sim/version/xplane_internal_version")


def xp_build_edition(build):
    if 110000 <= build < 120000:
        return "xp11"
    if 120000 <= build < 130000:
        return "xp12"
    return ""


def subscription(index, hz):
    return b"RREF\0" + struct.pack("<ii400s", hz, index, REFS[index].encode())


def parse_rref(data):
    if not data.startswith(b"RREF") or len(data) < 13 or (len(data) - 5) % 8:
        return {}
    return {k: v for k, v in struct.iter_unpack("<if", data[5:]) if 0 <= k < len(REFS)}


def xp_value(parts, now, k):
    stamp, v = parts.get(k, (-10, -1))
    return int(v) if now - stamp < 2 and 0 <= v < 128 and int(v) == v else -1


def xp_text(parts, now, start, length):
    result = ""
    for k in range(start, start + length):
        v = xp_value(parts, now, k)
        if v < 0:
            return ""
        if not v:
            break
        result += chr(v)
    return result


def xp_aircraft(parts, now):
    ground = xp_value(parts, now, 3)
    return xp_text(parts, now, 4, 21), bool(ground) if ground in (0, 1) else None


def xplane(engine):
    address = ("127.0.0.1", engine.config.port)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.25)

        def subscribe(hz):
            for i in range(len(REFS)):
                try:
                    sock.sendto(subscription(i, hz if i < 3 else min(hz, 2)), address)
                except OSError:
                    pass

        due = last = 0.0
        check = 0.0
        edition = ""
        connected = False
        details: dict[int, tuple[float, float]] = {}
        batch: dict[int, tuple[float, float]] = {}
        try:
            while not engine.stop.is_set():
                now = time.monotonic()
                if now >= check:
                    current = running_xp(engine.config)
                    if current != edition:
                        engine.detected["xp"] = current if current != "xp" else ""
                        batch.clear()
                        details.clear()
                        engine.positions.clear("xp")
                        if edition:
                            engine.flights.split("xp")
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
                    if edition == "xp":
                        engine.detected["xp"] = ""
                    batch.clear()
                    details.clear()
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
                packet = parse_rref(data)
                if edition == "xp" and VERSION_REF in packet:
                    reported = xp_build_edition(packet[VERSION_REF])
                    if reported and reported != engine.detected["xp"]:
                        if engine.detected["xp"]:
                            batch.clear()
                            details.clear()
                            engine.positions.clear("xp")
                        engine.detected["xp"] = reported
                for k, v in packet.items():
                    (batch if k < 3 else details)[k] = (now, v)
                if len(batch) != 3 or any(now - t > 0.25 for t, v in batch.values()):
                    continue
                try:
                    tail, ground = xp_aircraft(details, now)
                    fix = Fix(
                        "xp",
                        batch[0][1],
                        batch[1][1],
                        batch[2][1],
                        tail=tail,
                        on_ground=ground,
                        edition=engine.detected["xp"],
                        aircraft=xp_text(details, now, VERSION_REF + 1, 4),
                    )
                except ValueError:
                    batch.clear()
                    continue
                if not connected:
                    log.info("provider=%s RREF connected", fix.edition or "xp")
                    connected = True
                engine.positions.put(fix)
                last = now
                batch.clear()
        finally:
            engine.detected["xp"] = ""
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
                if proto not in ("GS2", "GS3") or cmd not in ("ping", "pause", "resume", "shot"):
                    continue
                tail = ""
                ground = None
                if proto == "GS3":
                    flag, tail, root = root.split(" ", 2)
                    tail = tail.replace("_", " ")
                    ground = {"1": True, "0": False}.get(flag)
                number = int(seq)
                edition = xp_edition(e.config, root)
                if edition == "xp":
                    edition = e.detected["xp"] or "xp"
                recent = e.positions.nearest("xp")
                same_aircraft = recent and recent.edition == edition and tail and tail == recent.tail
                fix = Fix(
                    "xp",
                    float(lat),
                    float(lon),
                    float(alt),
                    tail=tail,
                    on_ground=ground,
                    edition=edition if edition != "xp" else "",
                    aircraft=recent.aircraft if same_aircraft else "",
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
                    fix = e.positions.put(fix)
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
