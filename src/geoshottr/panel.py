"""Same-origin MSFS toolbar controls, bound exclusively to loopback."""

import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import ROOT
from .config import native_inbox
from .diagnostics import log

# Avoid the Windows dynamic port range, which can be reserved by Hyper-V.
PORT = 38735


def server(e, port=PORT):
    template = (ROOT / "addons/msfs/controls.html").read_bytes()
    session = secrets.token_hex(16)
    last = [0]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, data, kind="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def check(self, *, shell=False):
            edition = e.windows.edition
            return self.headers.get("Host") == f"127.0.0.1:{http.server_port}" and (
                shell or (bool(edition) and e.config.permits_panel(edition))
            )

        def do_GET(self):
            # Allow the toolbar to load before SimConnect has identified the flight.
            if not self.check(shell=self.path == "/"):
                return self.send_error(403)
            if self.path == "/":
                return self.send(template.replace(b"__SESSION__", session.encode()), "text/html")
            if self.path != "/state" or self.headers.get("X-GeoShottr") != session:
                return self.send_error(403)
            fix = e.positions.nearest("msfs")
            cfg = e.config
            method = cfg.msfs2024_capture if e.windows.edition == "msfs2024" else "window"
            action, guide = "Take screenshot", ""
            if method == "devmode":
                size = cfg.native_size.upper() if cfg.native_size != "original" else "Original"
                action = f"Prepare {size} PNG"
                guide = (
                    f"Then open DevMode → Tools → Screenshot. Pick {size} without UI and save a "
                    f"new PNG in {native_inbox(cfg.native_folder).name} within 90 s."
                )
            elif method == "simconnect":
                action = "Take native screenshot"
                guide = "MSFS 2024 saves a BMP. Native shots may omit ReShade."
            self.send(
                json.dumps(
                    dict(
                        position=fix.display(e.config.feet) if fix else "Waiting for position",
                        ready=bool(e.windows.ready()),
                        busy=method != "window" and bool(e.windows.actions.unfinished_tasks),
                        action=action,
                        guide=guide,
                        paused=e.paused,
                        format=e.config.mode.upper(),
                        last=e.last["msfs"],
                    )
                ).encode()
            )

        def do_POST(self):
            if (
                not self.check()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("X-GeoShottr") != session
            ):
                return self.send_error(403)
            try:
                seq = int(self.headers.get("X-Sequence", ""))
            except ValueError:
                return self.send_error(400)
            if seq <= last[0] or abs(time.time() * 1000 - seq) > 5000:
                return self.send_error(409)
            last[0] = seq
            if self.path in ("/pause", "/resume"):
                e.pause(self.path == "/pause")
            elif self.path in ("/now", "/delay"):
                if not e.windows.request(3 if self.path == "/delay" else 0.75):
                    return self.send_error(409)
            else:
                return self.send_error(404)
            self.send(b"{}")

    class Local(HTTPServer):
        def get_request(self):
            client, peer = super().get_request()
            client.settimeout(0.75)
            return client, peer

        def handle_error(self, *args):
            pass

    http = Local(("127.0.0.1", port), Handler)
    return http


def serve(e):
    try:
        with server(e) as http:
            log.info("provider=msfs toolbar listening port=%d", PORT)
            http.timeout = 0.25
            while not e.stop.is_set():
                http.handle_request()
    except OSError as error:
        log.warning("provider=msfs toolbar failure=%s errno=%s", type(error).__name__, error.errno)
        e.alert(f"MSFS panel unavailable. Check port {PORT} and restart GeoShottr.")
