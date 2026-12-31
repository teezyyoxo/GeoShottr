"""North-up, offline moving map. All geographic data stays on the device."""

import math
import zipfile
from collections import deque
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .domain import Fix
from .places import band


def offset(origin, point):
    factor = math.cos(math.radians(origin.lat))
    return (point.lon - origin.lon + 180) % 360 - 180, (point.lat - origin.lat), factor


class Track:
    def __init__(self):
        self.points: deque[Fix] = deque(maxlen=600)
        self.knots = 0.0
        self.heading = 0.0
        self.session = None

    @property
    def width_km(self):
        altitude = self.points[-1].metres if self.points else 0
        return min(420, 32 + max(0, altitude) * 0.016 + self.knots * 0.28)

    def update(self, fix, session):
        if self.points and self.points[-1] == fix and session == self.session:
            return False
        if self.points and fix and session == self.session:
            prev = self.points[-1]
            dt = fix.at - prev.at
            lon, lat, scale = offset(prev, fix)
            dx, dy = lon * scale * 111.2, lat * 111.2
            speed = math.hypot(dx, dy) * 3600 / (dt * 1.852) if dt > 0 else math.inf
            if prev.sim == fix.sim and 0 < dt <= 3 and speed < 3000:
                weight = 1.0 if len(self.points) == 1 else min(1, dt * 0.5)
                self.knots += (speed - self.knots) * weight
                if speed > 3:
                    self.heading = math.degrees(math.atan2(dx, dy))
                self.points.append(fix)
                return True
        if not self.points and not fix:
            return False
        self.points.clear()
        self.session = session
        self.knots = self.heading = 0.0
        if fix:
            self.points.append(fix)
        return True


@lru_cache(maxsize=96)
def outlines(stripe, region):
    # The place index stores edges by latitude strip. Close each edge to
    # the same meridian so odd-even filling recovers land, including holes.
    edges = band(stripe)[0][region][4]
    land, border = QPainterPath(), QPainterPath()
    for i in range(0, len(edges), 4):
        x, y, u, v = (p / 100000 for p in edges[i : i + 4])
        land.moveTo(181, y)
        land.lineTo(x, y)
        land.lineTo(u, v)
        land.lineTo(181, v)
        land.closeSubpath()
        border.moveTo(x, y)
        border.lineTo(u, v)
    return land, border


class FlightMap(QWidget):
    def __init__(self):
        super().__init__()
        self.track = Track()
        self.setAccessibleName("Live flight map")
        self.setToolTip("North up · ground speed and track estimated from simulator positions")

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("#10263c"))
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self.track.points:
                p.setPen(QColor("#dceafa"))
                p.drawText(
                    self.rect(), Qt.AlignmentFlag.AlignCenter, "Waiting for a live simulator position"
                )
                return
            self.draw(p, self.track.points[-1])
        finally:
            p.end()

    def draw(self, p, fix):
        w, h = self.width(), self.height()
        center = QPointF(w / 2, h / 2)
        scale = w / self.track.width_km
        sy = scale * 111.2
        sx = sy * max(0.04, math.cos(math.radians(fix.lat)))
        half_lon = w / (2 * sx)
        half_lat = h / (2 * sy)

        def project(lat, lon):
            return center + QPointF(((lon - fix.lon + 180) % 360 - 180) * sx, (fix.lat - lat) * sy)

        towns = []
        try:
            for stripe in range(
                max(-90, math.floor(fix.lat - half_lat)), min(90, 1 + math.floor(fix.lat + half_lat))
            ):
                regions, cities = band(stripe)
                for lat, lon, _, _, name, pop in cities:
                    if (
                        abs(lat - fix.lat) < half_lat
                        and abs((lon - fix.lon + 180) % 360 - 180) < half_lon
                    ):
                        towns.append((pop, name, lat, lon))
                for i, (west, east, code, _, _) in enumerate(regions):
                    if not code:
                        continue
                    for origin in (fix.lon, fix.lon - 360, fix.lon + 360):
                        if east < origin - half_lon or west > origin + half_lon:
                            continue
                        land, border = outlines(stripe, i)
                        p.save()
                        p.translate(center)
                        p.scale(sx, -sy)
                        p.translate(-origin, -fix.lat)
                        p.setClipRect(QRectF(-180, stripe, 360, 1))
                        p.fillPath(land, QColor("#214243"))
                        p.strokePath(border, QPen(QColor("#549188"), 0))
                        p.restore()
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            towns = []
        p.setPen(QPen(QColor(178, 217, 227, 48), 1, Qt.PenStyle.DashLine))
        for r in (w * 0.125, w * 0.25, w * 0.375):
            p.drawEllipse(center, r, r)
        p.drawLine(0, h // 2, w, h // 2)
        p.drawLine(w // 2, 0, w // 2, h)
        occupied = [QRectF(w / 2 - 25, h / 2 - 25, 50, 50)]
        font = p.font()
        font.setPixelSize(13)
        p.setFont(font)
        for pop, name, lat, lon in sorted(towns, reverse=True):
            point = project(lat, lon)
            rect = QRectF(
                point.x() - 3, point.y() - 11, p.fontMetrics().horizontalAdvance(name) + 15, 22
            )
            if not QRectF(10, 28, w - 20, h - 64).contains(rect) or any(
                r.intersects(rect) for r in occupied
            ):
                continue
            occupied.append(rect.adjusted(-10, -6, 10, 6))
            p.setPen(QColor("#edf8fd" if pop > 80000 else "#b5d7d4"))
            p.drawText(point + QPointF(8, 5), name)
            p.setBrush(p.pen().color())
            p.drawEllipse(point, 2, 2)
            if len(occupied) > 24:
                break
        p.setPen(QPen(QColor("#ffb96e"), 2))
        p.drawPolyline(QPolygonF([project(f.lat, f.lon) for f in self.track.points]))
        p.save()
        p.translate(center)
        p.rotate(self.track.heading)
        p.setBrush(QColor("#ffbd73"))
        p.setPen(QPen(QColor("#101d2a"), 1.5))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(x, y)
                    for x, y in [
                        (0, -17),
                        (3, -12),
                        (3, -4),
                        (15, 4),
                        (15, 7),
                        (3, 4),
                        (2, 11),
                        (6, 14),
                        (6, 16),
                        (0, 14),
                        (-6, 16),
                        (-6, 14),
                        (-2, 11),
                        (-3, 4),
                        (-15, 7),
                        (-15, 4),
                        (-3, -4),
                        (-3, -12),
                    ]
                ]
            )
        )
        p.restore()
        p.setPen(QColor("#e6f3fb"))
        p.drawText(15, 22, "N ↑")
        p.drawText(w - 103, 22, "AUTO ZOOM")
        speed = f"{self.track.knots:.0f} kt" if len(self.track.points) > 1 else "—"
        p.drawText(15, h - 14, "GS   " + speed)
        nm = next(n for n in (50, 25, 10, 5, 2, 1) if n * 1.852 * scale < w * 0.2)
        x = w - 16 - round(nm * 1.852 * scale)
        p.drawLine(x, h - 12, w - 16, h - 12)
        p.drawText(w - 62, h - 18, f"{nm} nm")
