import importlib.util
import logging
import os
import platform
import sys
import tempfile
import threading
import time
from collections import deque
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path
from queue import SimpleQueue

from PIL import Image

from . import DISPLAY_VERSION as VERSION
from .build_info import BUILD_ID
from .config import LOGS
from .domain import Fix
from .export import export

recent: deque[str] = deque(maxlen=250)
log = logging.getLogger("geoshottr")


class Memory(logging.Handler):
    def emit(self, record):
        recent.append(self.format(record))


def start():
    handlers: list[logging.Handler] = [Memory()]
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                LOGS / "desktop.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf8"
            )
        )
    except OSError:
        pass
    fmt = logging.Formatter("%(asctime)sZ %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S")
    fmt.converter = time.gmtime
    for handler in handlers:
        handler.setFormatter(fmt)
    queue: SimpleQueue[logging.LogRecord] = SimpleQueue()
    listener = QueueListener(queue, *handlers)
    log.setLevel(logging.INFO)
    log.addHandler(QueueHandler(queue))
    logging.raiseExceptions = False
    listener.start()

    def fatal(kind, error, trace):
        # Do not log raw exception messages, which can include private paths.
        while trace and trace.tb_next:
            trace = trace.tb_next
        log.error(
            "unhandled %s at %s:%d",
            kind.__name__,
            trace.tb_frame.f_code.co_name if trace else "?",
            trace.tb_lineno if trace else 0,
        )

    sys.excepthook = fatal
    threading.excepthook = lambda args: fatal(args.exc_type, args.exc_value, args.exc_traceback)
    log.info("GeoShottr %s build=%s %s %s", VERSION, BUILD_ID, platform.system(), platform.machine())
    return listener


def self_test(config=None):
    if getattr(sys, "frozen", False):
        # Check the actual bundle, including any native libraries added by hooks.
        for module in ("PIL.ImageMath", "PIL._imagingmath"):
            if importlib.util.find_spec(module) is not None:
                raise RuntimeError(f"Unexpected Pillow module in desktop package: {module}")
    report = [f"GeoShottr {VERSION} · Build {BUILD_ID} · {platform.system()} {platform.machine()}"]
    with tempfile.TemporaryDirectory() as tmp:
        test = Path(tmp) / "diagnostic.png"
        Image.new("RGBA", (32, 32), (31, 49, 64, 128)).save(test)
        [out] = export(test, Fix("test", -33.25, 115.125, -30.48))
        with Image.open(out) as a, Image.open(test) as b:
            if a.tobytes() != b.tobytes():
                raise ValueError("Pixel mismatch")
    report.append("PNG pixels and GPS passed")
    import struct

    from .providers import parse_rref

    if parse_rref(b"RREF," + struct.pack("<if", 1, 11.5)) != {1: 11.5}:
        raise RuntimeError("UDP decoder")
    report.append("X-Plane parser passed")
    from .places import lookup

    if lookup(33.749, -84.388) != "Atlanta, GA" or lookup(40, -40) != "North Atlantic Ocean":
        raise RuntimeError("Missing or invalid offline place index")
    report.append("Offline place names passed")
    from .flights import airport

    if airport(33.6367, -84.4281, 313, True) != "KATL":
        raise RuntimeError("Missing or invalid airport index")
    report.append("Offline airfields passed")
    if sys.platform == "win32":
        import ctypes

        from . import hdr
        from .windows import bridge

        api = bridge()
        report.append("SimConnect bridge loaded")
        with tempfile.TemporaryDirectory() as tmp:
            frame = ctypes.create_string_buffer(
                b"".join(struct.pack("<4e", x, x, x, 1) for x in (0, 1, 12.5))
            )
            test = Path(tmp) / "synthetic.png"
            hdr.write_png(test, api, ctypes.addressof(frame), 3, 1)
            png, jpeg = export(test, Fix("msfs", 0, 0, 0), mode="both", places=False)
            with Image.open(jpeg) as image:
                levels = image.convert("L").tobytes()
            if not hdr.is_pq(png) or not levels[0] < levels[1] < levels[2]:
                raise RuntimeError("HDR conversion failed")
        report.append("Synthetic HDR PNG and SDR JPEG passed (display capture untested)")
    if getattr(sys, "frozen", False):
        from .addons import Install, unpack

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin = unpack(Install("xp12", root), root)
            if not any(plugin.glob("64/*.xpl")):
                raise RuntimeError("Missing X-Plane plugin")
            if sys.platform == "win32":
                for kind in ("msfs2020", "msfs2024"):
                    if not (unpack(Install(kind, root), root) / "layout.json").is_file():
                        raise RuntimeError("Missing toolbar package")
        report.append("Simulator packages found")
    if config:
        from .addons import discover, inspect_install

        for item in discover():
            report.append(f"{item.label} · {inspect_install(item).message}")
        for i, (folder, *_) in enumerate(config.folders):
            try:
                if config.dest:
                    with tempfile.NamedTemporaryFile(dir=config.dest):
                        pass
                elif not os.access(
                    Path(folder) / "Geotagged" if (Path(folder) / "Geotagged").is_dir() else folder,
                    os.W_OK,
                ):
                    raise PermissionError()
                status = "writable" if Path(folder).is_dir() else "missing source"
            except OSError:
                status = "unavailable"
            report.append(f"Folder {i + 1} · {status}")
    return "\n".join(report)
