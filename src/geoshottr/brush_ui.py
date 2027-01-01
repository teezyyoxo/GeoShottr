"""Brush input and pan/zoom in image space. Only completed strokes enter the history."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .retouch import Point, Stroke


class BrushCanvas(QWidget):
    image: QImage
    painted = Signal(object)
    sampled = Signal()
    zoomed = Signal(float)

    def __init__(self):
        super().__init__()
        self.tool = ""
        self.diameter = 0.02
        self.feather = 35
        self.opacity = 100
        self.crop_area = (0.0, 0.0, 1.0, 1.0)
        self.area = QRectF()
        self.anchor: Point | None = None
        self.picking = False
        self.path: list[Point] = []
        self.last: Point | None = None
        self.hover: QPointF | None = None
        self.drag: QPointF | None = None
        self.zoom = 0.0
        self.pan = QPointF()

    def cancel_brush(self):
        self.path = []
        self.last = None
        self.anchor = None
        self.hover = None
        self.drag = None
        self.picking = False
        self.update()

    def brush_mode(self, tool, crop):
        if tool != self.tool or crop != self.crop_area:
            self.cancel_brush()
        self.tool = tool
        self.crop_area = crop
        self.setMouseTracking(bool(tool))
        if tool:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def display_rect(self, image):
        fit = image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        if not self.zoom:
            w, h = fit.width(), fit.height()
        else:
            w = image.width() * self.zoom / self.devicePixelRatioF()
            h = image.height() * self.zoom / self.devicePixelRatioF()

        def origin(available, length, amount):
            center = (available - length) / 2
            return center if center >= 0 else min(0.0, max(2 * center, center + amount))

        x, y = origin(self.width(), w, self.pan.x()), origin(self.height(), h, self.pan.y())
        self.pan = QPointF(x - (self.width() - w) / 2, y - (self.height() - h) / 2)
        return QRectF(x, y, w, h)

    def magnify(self, value, at=None):
        if self.path:
            return
        if not value or self.area.isEmpty():
            self.pan = QPointF()
            self.zoom = 0.0
        else:
            if at is None:
                at = QPointF(self.width() / 2, self.height() / 2)
            center = QPointF(self.width() / 2, self.height() / 2)
            ratio = value * self.image.width() / self.devicePixelRatioF() / self.area.width()
            self.pan = at - center - (at - self.area.center()) * ratio
            self.zoom = value
        self.zoomed.emit(self.zoom)
        self.update()

    def wheelEvent(self, event):
        if not self.tool or self.image.isNull() or self.area.isEmpty() or not event.angleDelta().y():
            return super().wheelEvent(event)
        current = self.area.width() * self.devicePixelRatioF() / self.image.width()
        fit = (
            min(self.width() / self.image.width(), self.height() / self.image.height())
            * self.devicePixelRatioF()
        )
        scale = min(8.0, current * 1.25 ** (event.angleDelta().y() / 120))
        self.magnify(scale if scale > fit + 0.001 else 0.0, event.position())
        event.accept()

    def coordinate(self, pos):
        x, y, r, b = self.crop_area
        u = max(0.0, min(1.0, (pos.x() - self.area.x()) / self.area.width()))
        v = max(0.0, min(1.0, (pos.y() - self.area.y()) / self.area.height()))
        return round(x + u * (r - x), 7), round(y + v * (b - y), 7)

    def screen_point(self, p):
        x, y, r, b = self.crop_area
        return self.area.topLeft() + QPointF(
            (p[0] - x) * self.area.width() / (r - x), (p[1] - y) * self.area.height() / (b - y)
        )

    def start_brush(self, event):
        if self.zoom and event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return True
        if not self.tool:
            return False
        if (
            self.area.isEmpty()
            or event.button() != Qt.MouseButton.LeftButton
            or not self.area.contains(event.position())
        ):
            return True
        point = self.coordinate(event.position())
        if self.tool == "clone" and (
            self.anchor is None or self.picking or event.modifiers() & Qt.KeyboardModifier.AltModifier
        ):
            self.anchor = point
            self.last = None
            self.picking = False
            self.sampled.emit()
        else:
            self.path = (
                [self.last, point]
                if self.last and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                else [point]
            )
        self.update()
        return True

    def move_brush(self, event):
        if self.drag is not None:
            self.pan += event.position() - self.drag
            self.drag = event.position()
            self.update()
            return True
        if not self.tool:
            return False
        self.hover = event.position() if self.area.contains(event.position()) else None
        if self.path and len(self.path) < 16383:
            point = self.coordinate(event.position())
            if point != self.path[-1]:
                self.path.append(point)
        self.update()
        return True

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.drag = None
            self.setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
            return
        if not self.path or event.button() != Qt.MouseButton.LeftButton:
            return
        end = self.coordinate(event.position())
        if end != self.path[-1]:
            self.path.append(end)
        offset = (0.0, 0.0)
        if self.tool == "clone" and self.anchor:
            offset = self.anchor[0] - self.path[0][0], self.anchor[1] - self.path[0][1]
        stroke = Stroke(self.tool, tuple(self.path), self.diameter, self.feather, self.opacity, offset)
        self.path = []
        self.last = end
        self.painted.emit(stroke)
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()
        super().leaveEvent(event)

    def draw_brush(self, p: QPainter):
        if not self.tool:
            return
        p.save()
        p.setClipRect(self.area)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.diameter * self.area.width() / (self.crop_area[2] - self.crop_area[0])
        if self.path:
            path = QPainterPath(self.screen_point(self.path[0]))
            for point in self.path[1:]:
                path.lineTo(self.screen_point(point))
            color = QColor(90, 210, 221, 155) if self.tool == "erase" else QColor(255, 70, 105, 148)
            p.setPen(
                QPen(
                    color,
                    width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            if len(self.path) == 1:
                p.drawPoint(self.screen_point(self.path[0]))
            else:
                p.drawPath(path)
        if self.anchor and self.tool == "clone":
            marker = self.screen_point(self.anchor)
            if self.path:
                marker += self.screen_point(self.path[-1]) - self.screen_point(self.path[0])
            p.setPen(QPen(QColor("#ffba67"), 2))
            for d in (QPointF(9, 0), QPointF(0, 9)):
                p.drawLine(marker - d, marker + d)
        if self.hover is not None and self.drag is None:
            for outline, line_width in (("#191919", 3), ("#ffffff", 1)):
                p.setPen(QPen(QColor(outline), line_width))
                p.drawEllipse(self.hover, width / 2, width / 2)
        p.restore()
