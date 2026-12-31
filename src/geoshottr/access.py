"""Looping, locally drawn illustration of opening GeoShottr from the desktop."""

import sys

from PySide6.QtCore import QByteArray, QDateTime, QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from . import ROOT


def tray_mark(paused):
    svg = (ROOT / "images/tray.svg").read_text()
    if paused:
        svg = svg[: svg.index("<path")] + '<path fill="white" d="M3 1H7V15H3Z M9 1H13V15H9Z"/></svg>'
    if sys.platform != "darwin":
        svg = svg.replace("#ffffff", "#9aafc2").replace("white", "#ffb468")
    return QByteArray(svg.encode())


def tray_commands(paused=False):
    """Keep the instructional menu in the same order as the desktop menu."""
    return {
        "restore": "Open GeoShottr",
        "gallery": "Gallery",
        "toggle": "Resume" if paused else "Pause",
        "open_folder": "Open last folder",
        "diagnostic": "Diagnostics",
        "quit": "Quit",
    }


class AccessGuide(QWidget):
    def __init__(self):
        super().__init__()
        self.windows = sys.platform == "win32"
        if self.windows:
            self.setMinimumWidth(530)
            self.setFixedHeight(264)
            self.desktop = QSvgRenderer(str(ROOT / "images/taskbar.svg"), self)
            self.backdrop = QPixmap()
            self.paused_mark = QSvgRenderer(tray_mark(True), self)
        else:
            self.setMinimumHeight(120)
            self.setMaximumHeight(167)
        self.status = "Waiting for simulator"
        self.paused = False
        self.setAccessibleName("Choose the GeoShottr icon, then Open GeoShottr.")
        self.mark = QSvgRenderer(tray_mark(False), self)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        if self.windows:
            self.backdrop = QPixmap()
        self.clock.start()
        self.timer.start(40)
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            if self.windows:
                self.windows_frame(p, (self.clock.elapsed() % 5400) / 1000)
            else:
                self.panel_frame(p, (self.clock.elapsed() % 4600) / 1000)
        finally:
            p.end()

    def windows_background(self, w, h):
        # Draw the static desktop once at the display's pixel density. Only the
        # tray interaction and cursor need to be redrawn during the loop.
        scale = self.devicePixelRatioF()
        size = self.size() * scale
        if self.backdrop.size() == size and self.backdrop.devicePixelRatio() == scale:
            return self.backdrop
        self.backdrop = QPixmap(size)
        self.backdrop.setDevicePixelRatio(scale)
        self.backdrop.fill(Qt.GlobalColor.transparent)
        with QPainter(self.backdrop) as bg:
            bg.setRenderHint(QPainter.RenderHint.Antialiasing)
            start = min((w - 176) / 2, w - 404)
            self.desktop.render(bg, "wallpaper", QRectF(0, 0, w, h - 48))
            self.desktop.render(bg, "bar", QRectF(0, h - 48, w, 48))
            self.desktop.render(bg, "pinned", QRectF(start, h - 46, 176, 44))
            self.desktop.render(bg, "notification", QRectF(w - 194, h - 36, 110, 24))
            font = QFont("Segoe UI")
            font.setPixelSize(12)
            bg.setFont(font)
            bg.setPen(QColor("#f4f7fc"))
            now = QDateTime.currentDateTime()
            for offset, fmt in ((-8, "h:mm AP"), (8, "M/d/yyyy")):
                bg.drawText(
                    QRectF(w - 84, h - 32 + offset, 70, 16),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    now.toString(fmt),
                )
        return self.backdrop

    def windows_frame(self, p, t):
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 9, 9)
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPixmap(0, 0, self.windows_background(w, h))
        # When the window is hidden its only icon is in the notification area.
        x, y = w - 151, h - 24
        if 0.9 < t < 4.16:
            p.setBrush(QColor(255, 255, 255, 27))
            p.drawRoundedRect(QRectF(x - 15, y - 18, 30, 36), 5, 5)
        mark = self.paused_mark if self.paused else self.mark
        mark.render(p, QRectF(x - 8, y - 8, 16, 16))
        commands = tray_commands(self.paused)
        step, width = 26, 200
        left = x - width / 2
        height = 43 + step * len(commands)
        top = h - 48 - height - 8
        target_y = top + 37 + step / 2
        if 1.34 < t < 4.13:
            p.save()
            progress = min(1, (t - 1.34) / 0.16, (4.13 - t) / 0.14)
            p.setOpacity(progress)
            p.translate(0, 7 * (1 - progress) ** 2)
            frame = QRectF(left, top, width, height)
            p.setBrush(QColor(0, 0, 0, 13))
            for radius in range(1, 9):
                p.drawRoundedRect(
                    frame.adjusted(-radius, 2 - radius, radius, radius + 2), 9 + radius, 9 + radius
                )
            p.setPen(QPen(QColor("#494c55"), 1))
            p.setBrush(QColor(37, 39, 45, 252))
            p.drawRoundedRect(frame, 8, 8)
            font = QFont("Segoe UI")
            font.setPixelSize(13)
            p.setFont(font)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            p.setPen(QColor("#afb4bd"))
            p.drawText(QRectF(left + 17, top + 3, width - 29, 28), align, self.status)
            p.setPen(QColor("#41444c"))
            p.drawLine(QPointF(left + 7, top + 33), QPointF(left + width - 7, top + 33))
            for index, (method, label) in enumerate(commands.items()):
                entry = QRectF(left + 5, top + 37 + index * step, width - 10, step)
                if method == "restore" and t > 2.2:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#41454c" if t < 3.65 else "#34373e"))
                    p.drawRoundedRect(entry, 4, 4)
                p.setPen(QColor("#f2f4f7"))
                p.drawText(entry.adjusted(12, 0, -10, 0), align, label)
            p.restore()
        self.pointer(p, t, x, y, x + 26, target_y, 3.65, 4.55)

    def panel_frame(self, p, t):
        w, h = self.width(), self.height()
        top = sys.platform == "darwin"
        y = 20 if top else h - 20
        x = w - 147
        option = y + (45 if top else -45)

        def box(rect, color, r=8):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(rect, r, r)

        def title(rect, content):
            p.setPen(QColor("#e5eef8"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, content)

        box(QRectF(self.rect()), "#162c41")
        box(QRectF(5, y - 16, w - 10, 32), "#253c53")
        title(
            QRectF(12, y - 16, 86, 32),
            "Finder" if top else "Desktop",
        )
        for n in range(4):
            size = 3 + 3 * n
            box(QRectF(w - 106 + n * 5, y + 6 - size, 3, size), "#e3edf6", 1)
        title(QRectF(w - 78, y - 16, 66, 32), "9:41 AM")
        if 1 < t < 3.6:
            box(QRectF(x - 15, y - 15, 30, 30), "#467092")
        self.mark.render(p, QRectF(x - 10, y - 10, 20, 20))
        if 1.35 < t < 3.55:
            box(QRectF(x - 123, option - 20, 184, 40), "#e7eff6")
            box(QRectF(x - 119, option - 16, 176, 32), "#216c97" if t > 2.15 else "#324a63", 5)
            title(QRectF(x - 119, option - 16, 176, 32), tray_commands()["restore"])
        self.pointer(p, t, x, y, x - 26, option, 2.9, 3.95)

    def pointer(self, p, t, x, y, target_x, target_y, click, fade):
        def easing(start):
            u = max(0, min(1, (t - start) / 0.8))
            return u * u * (3 - 2 * u)

        approach = easing(0.15)
        select = easing(1.55)
        px = x + 2 - 190 * (1 - approach) + (target_x - x) * select
        py = y + 3 + (self.height() / 2 - y) * (1 - approach) + (target_y - y) * select
        p.setOpacity(min(1, t * 5, max(0, (fade - t) * 3)))
        for at in (1.04, click):
            if at < t < at + 0.42:
                radius = (t - at) * 52
                p.setPen(QPen(QColor("#ffbd78"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(px, py), radius, radius)
        p.translate(px, py)
        p.setBrush(QColor("#fff"))
        p.setPen(QPen(QColor("#08151f"), 1.4))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(a, b)
                    for a, b in ((0, 0), (0, 18), (5, 14), (9, 22), (13, 20), (9, 12), (16, 12))
                ]
            )
        )
