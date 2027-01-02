"""Windows-only SimConnect and Graphics Capture binding."""

import ctypes as c
import tempfile
import time
from concurrent.futures import Future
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
from .native_capture import prepare_native
from .simulators import SHORT, running_msfs


class AircraftInfo(c.Structure):
    _fields_ = [("tail", c.c_char * 32), ("flight", c.c_char * 32), ("ground", c.c_int32)]


def aircraft_fix(api, values, edition):
    info = AircraftInfo()
    valid = api.gs_aircraft(c.byref(info))
    model = api.gs_model() if hasattr(api, "gs_model") else b""
    return Fix(
        "msfs",
        values[0],
        values[1],
        values[2] * 0.3048,
        edition=edition,
        tail=info.tail.decode("ascii", "replace"),
        flight=info.flight.decode("ascii", "replace"),
        on_ground=bool(info.ground) if valid else None,
        aircraft=model.decode("ascii", "replace"),
    )


@cache
def bridge():
    api = c.CDLL(str(ROOT / "build/native/bridge.dll"))
    api.gs_close.restype = None
    api.gs_open.argtypes = [c.c_char_p]
    api.gs_aircraft.argtypes = [c.POINTER(AircraftInfo)]
    if hasattr(api, "gs_model"):
        api.gs_model.argtypes = []
        api.gs_model.restype = c.c_char_p
    api.gs_poll.argtypes = [c.c_int, c.c_int, c.POINTER(c.c_double)]
    api.gs_native_shot.argtypes = []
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
        self.triggers: Queue[tuple[int, Future]] = Queue(1)

    def method(self):
        return self.e.config.msfs2024_capture if self.edition == "msfs2024" else "window"

    def trigger_native(self, session):
        # The capture worker owns disk I/O. Only the connection thread may
        # touch the SimConnect handle, including when a toolbar delay expires.
        sent: Future = Future()
        self.triggers.put_nowait((session, sent))
        try:
            return sent.result(timeout=1)
        except TimeoutError as exc:
            sent.cancel()
            raise ValueError("MSFS 2024 did not respond to the capture request.") from exc

    def dispatch_native(self):
        try:
            session, sent = self.triggers.get_nowait()
        except Empty:
            return
        try:
            if not sent.set_running_or_notify_cancel():
                return
            fix = self.e.positions.nearest("msfs2024")
            if (
                not fix
                or not self.ready()
                or self.method() != "simconnect"
                or self.e.positions.sessions.get("msfs", 0) != session
            ):
                sent.set_exception(ValueError("Native capture disarmed."))
                return
            started = time.time()
            code = self.api.gs_native_shot()
            if code != 1:
                log.warning("provider=msfs2024 stage=native code=%d", code)
                sent.set_exception(
                    ValueError("MSFS 2024 could not take a native shot. Try DevMode PNG.")
                )
                return
            sent.set_result((fix, started))
        finally:
            self.triggers.task_done()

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
        if self.method() != "window" and self.actions.unfinished_tasks:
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
                if self.method() == "window":
                    self.capture()
                else:
                    job = prepare_native(self.e, session, self.trigger_native)
                    if self.e.paused or self.e.positions.sessions.get("msfs", 0) != session:
                        job.cleanup()
                        raise ValueError("Native capture canceled. Original kept.")
                    self.e.queue_job(job)
            except Exception as exc:
                if self.e.stop.is_set():
                    return
                message = (
                    "Window capture failed. Try folder capture."
                    if self.method() == "window"
                    else "Native capture failed. Check the source folder and permissions."
                )
                self.e.last["msfs"] = str(exc) if type(exc) is ValueError else message
                self.e.alert(self.e.last["msfs"])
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
                    if not self.triggers.empty():
                        self.dispatch_native()
            finally:
                self.api.gs_close()
                if not self.e.stop.is_set():
                    self.e.flights.split("msfs")
                self.edition = ""
                self.e.detected["msfs"] = ""
                self.e.positions.clear("msfs")
                log.info("provider=msfs disconnected")
            self.e.stop.wait(2)
