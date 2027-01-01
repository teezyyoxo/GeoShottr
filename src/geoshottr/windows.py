"""Windows-only SimConnect and Graphics Capture binding."""

import ctypes as c
import tempfile
import time
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from queue import Empty, Full, Queue

import platformdirs
from PIL import Image

from . import ROOT, hdr
from .config import chord
from .diagnostics import log
from .domain import Fix
from .engine import Job
from .simulators import SHORT, running_msfs


class AircraftInfo(c.Structure):
    _fields_ = [("tail", c.c_char * 32), ("flight", c.c_char * 32), ("ground", c.c_int32)]


def aircraft_fix(api, values, edition):
    info = AircraftInfo()
    valid = api.gs_aircraft(c.byref(info))
    return Fix(
        "msfs",
        values[0],
        values[1],
        values[2] * 0.3048,
        edition=edition,
        tail=info.tail.decode("ascii", "replace"),
        flight=info.flight.decode("ascii", "replace"),
        on_ground=bool(info.ground) if valid else None,
    )


@cache
def bridge():
    api = c.CDLL(str(ROOT / "build/native/bridge.dll"))
    api.gs_close.restype = None
    api.gs_open.argtypes = [c.c_char_p]
    api.gs_aircraft.argtypes = [c.POINTER(AircraftInfo)]
    api.gs_poll.argtypes = [c.c_int, c.c_int, c.POINTER(c.c_double)]
    api.gs_capture.argtypes = [
        c.POINTER(c.c_void_p),
        c.POINTER(c.c_int),
        c.POINTER(c.c_int),
        c.POINTER(c.c_int64),
    ]
    api.gs_free.argtypes = [c.c_void_p]
    api.gs_free.restype = None
    api.gs_hdr_rows.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int]
    api.gs_hdr_sdr.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t]
    api.gs_hdr_sdr.restype = None
    api.gs_hdr_linear.argtypes = [c.c_void_p, c.c_size_t]
    api.gs_hdr_linear.restype = None
    api.gs_hdr_display.argtypes = [c.c_void_p]
    api.gs_view_open.argtypes = [c.c_void_p]
    api.gs_view_open.restype = c.c_void_p
    api.gs_view_present.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int]
    api.gs_view_close.argtypes = [c.c_void_p]
    api.gs_view_close.restype = None
    return api


class Windows:
    def __init__(self, engine):
        self.api = bridge()
        self.e = engine
        self.edition = ""
        self.actions: Queue[tuple[float, int]] = Queue(1)

    def ready(self):
        return (
            self.e.config.direct
            and not self.e.paused
            and self.e.positions.nearest("msfs") is not None
            and self.api.gs_focused()
            and not self.e.stop.is_set()
        )

    def request(self, delay=0):
        if not self.ready() or time.monotonic() - self.e.last_direct < 0.45:
            return False
        try:
            self.actions.put_nowait(
                (time.monotonic() + delay, self.e.positions.sessions.get("msfs", 0))
            )
        except Full:
            return False
        self.e.last_direct = time.monotonic()
        self.e.last["msfs"] = "Capture pending"
        return True

    def capture_loop(self):
        while not self.e.stop.is_set():
            try:
                deadline, session = self.actions.get(timeout=0.2)
            except Empty:
                continue
            try:
                while time.monotonic() < deadline and self.ready():
                    self.e.stop.wait(0.05)
                if not self.ready() or self.e.positions.sessions.get("msfs", 0) != session:
                    raise ValueError("Capture disarmed")
                self.capture()
            except Exception as exc:
                self.e.last["msfs"] = "Capture failed"
                self.e.alert(
                    str(exc)
                    if type(exc) is ValueError
                    else "Window capture failed. Try folder capture."
                )
                log.warning("provider=msfs stage=frame failure=%s", type(exc).__name__)
            finally:
                self.actions.task_done()

    def capture(self):
        address = c.c_void_p()
        w, h, stamp = c.c_int(), c.c_int(), c.c_int64()
        code = self.api.gs_capture(c.byref(address), c.byref(w), c.byref(h), c.byref(stamp))
        if code not in (1, 2):
            log.warning("provider=msfs stage=capture code=%d", code)
            if code == -2:
                raise ValueError("Display mode unknown or changed. Retry or monitor a PNG folder.")
            if code == -6:
                raise ValueError("Unsupported capture pixel format. Monitor a PNG folder instead.")
            raise ValueError(
                f"No frame received. Keep {SHORT.get(self.edition, 'the simulator')} in front or monitor a PNG folder."
            )
        job = None
        try:
            fix = self.e.positions.nearest("msfs", stamp.value / 10_000_000)
            if not fix or not self.ready():
                raise ValueError("No current position for the frame")
            base = next(
                (Path(f[0]) for f in self.e.config.folders if f[1] in ("msfs", "auto", fix.edition)),
                Path(platformdirs.user_pictures_dir()) / "GeoShottr",
            )
            work = Path(tempfile.mkdtemp(prefix="geoshottr-"))
            path = work / (
                SHORT.get(fix.edition, "MSFS")
                + " "
                + datetime.now(UTC).strftime("%Y-%m-%d %H-%M-%S-%f")
                + ".png"
            )
            job = Job(path, fix, next(self.e.seq), self.e.config.dest or str(base / "Geotagged"), True)
            job.mode = self.e.config.mode
            log.info(
                "job=%d stage=capture color=%s size=%dx%d",
                job.number,
                "HDR" if code == 2 else "SDR",
                w.value,
                h.value,
            )
            if code == 2:
                hdr.write_png(path, self.api, address.value, w.value, h.value)
            else:
                with Image.frombytes(
                    "RGB",
                    (w.value, h.value),
                    c.string_at(address, w.value * h.value * 4),
                    "raw",
                    "BGRX",
                ) as image:
                    image.save(path, compress_level=2)
            self.e.queue_job(job)
        except Exception:
            if job:
                job.cleanup()
            raise
        finally:
            self.api.gs_free(address)

    def run(self):
        cfg = self.e.config
        binding = chord(cfg.shortcut).encode() if cfg.direct else b""
        values = (c.c_double * 3)()
        while not self.e.stop.is_set():
            edition = running_msfs()
            self.e.detected["msfs"] = edition if cfg.allows(edition) else ""
            if not self.e.detected["msfs"]:
                self.e.stop.wait(2)
                continue
            code = self.api.gs_open(binding)
            if code != 1:
                self.api.gs_close()
                if code < 0:
                    self.e.alert("SimConnect could not register the position or shortcut.")
                self.e.stop.wait(4)
                continue
            self.edition = edition
            log.info("provider=%s connected", edition)
            due = 0.0
            check = time.monotonic() + 1
            try:
                while not self.e.stop.wait(0.035):
                    now = time.monotonic()
                    if now >= check:
                        if running_msfs() != edition:
                            break
                        check = now + 1
                    result = self.api.gs_poll(
                        bool(binding)
                        and not self.e.paused
                        and self.e.positions.nearest("msfs") is not None,
                        now >= due,
                        values,
                    )
                    if result < 0:
                        break
                    if now >= due:
                        due = now + 0.18
                    if result & 4:
                        self.e.positions.clear("msfs")
                        self.e.flights.split("msfs")
                    if result & 1:
                        try:
                            self.e.positions.put(aircraft_fix(self.api, values, edition))
                        except ValueError:
                            self.e.positions.clear("msfs")
                    if result & 2:
                        self.request()
            finally:
                self.api.gs_close()
                if not self.e.stop.is_set():
                    self.e.flights.split("msfs")
                self.edition = ""
                self.e.detected["msfs"] = ""
                self.e.positions.clear("msfs")
                log.info("provider=msfs disconnected")
            self.e.stop.wait(2)
