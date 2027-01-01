"""Windows HDR presentation for the photo only. The surrounding widgets remain SDR."""

import ctypes as c

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QSurface, QWindow

from .diagnostics import log
from .windows import bridge


class HDRWindow(QWindow):
    def __init__(self, canvas, linear):
        super().__init__(canvas.window().windowHandle())
        self.canvas = canvas
        self.linear = linear
        self.api = bridge()
        self.handle = None
        self.setSurfaceType(QSurface.SurfaceType.Direct3DSurface)
        self.setFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        # A user can change Windows HDR without moving to another screen.
        self.check = QTimer(self)
        self.check.setInterval(1500)
        self.check.timeout.connect(self.sync_display)
        if QGuiApplication.platformName() == "windows":
            self.check.start()

    def sync_display(self):
        active = self.check.isActive() and self.api.gs_hdr_display(int(self.canvas.window().winId()))
        if not active:
            self.fallback()
        elif not self.handle:
            self.setGeometry(self.canvas.geometry())
            self.handle = self.api.gs_view_open(int(self.winId()))
            if not self.handle:
                self.failed()
                return
            self.canvas.fitted = QImage()
            self.canvas.range_changed.emit("HDR")
            self.show()
            self.refresh()

    def refresh(self):
        if self.handle:
            self.setGeometry(self.canvas.geometry())
            self.requestUpdate()

    def event(self, event):
        if event.type() == event.Type.UpdateRequest:
            self.present()
            return True
        return super().event(event)

    def exposeEvent(self, event):
        self.present()

    def present(self):
        if not self.handle or not self.isExposed():
            return
        frame = self.canvas.frame(self.linear)
        if frame.isNull() or frame.format() != QImage.Format.Format_RGBA16FPx4:
            self.failed()
            return
        origin = self.canvas.offset(frame.size())
        if not self.api.gs_view_present(
            self.handle,
            c.addressof(c.c_char.from_buffer(frame.bits())),
            frame.width(),
            frame.height(),
            origin.x(),
            origin.y(),
        ):
            self.failed()

    def failed(self):
        log.warning("stage=viewer HDR presentation unavailable, using SDR")
        self.check.stop()
        self.fallback()

    def fallback(self):
        if self.handle:
            self.api.gs_view_close(self.handle)
            self.handle = None
            self.hide()
            self.canvas.fitted = QImage()
            self.canvas.update()
        self.canvas.range_changed.emit("HDR → SDR")

    def release(self):
        self.check.stop()
        self.fallback()
        self.linear = QImage()
        self.destroy()
        self.deleteLater()
