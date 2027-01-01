"""A contact sheet. Draw metadata independently from Qt's elided icon caption."""

from functools import lru_cache

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication, QListWidget, QStyle, QStyledItemDelegate

FRAME_GAP = 18
ROW_GAP = 16
CAPTION = 66
THUMBNAIL_SIZE = QSize(600, 360)


def fit_font(base, text, width, size):
    font = QFont(base)
    font.setPixelSize(size)
    while QFontMetrics(font).horizontalAdvance(text) > width and size > 10:
        size -= 1
        font.setPixelSize(size)
    if QFontMetrics(font).horizontalAdvance(text) > width:
        font.setStretch(max(1, int(98 * width / QFontMetrics(font).horizontalAdvance(text))))
    return font


class ContactSheet(QListWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(Frame(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Reserve the gutter even when the last row fits exactly. Otherwise a resize
        # can alternate between three and four columns as the scrollbar toggles.
        width = self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width()
        columns = max(1, width // 316)
        cell = (width - 2) // columns
        frame = cell - FRAME_GAP
        if frame > 0 and cell != self.gridSize().width():
            height = frame * 9 // 16 + 2 * rail_height(frame) + CAPTION + ROW_GAP
            self.setGridSize(QSize(cell, height))


def rail_height(width):
    return max(32, min(43, round(width * 0.10)))


# Camera date display, drawn on a 7 x 11 grid. The seven numeric segments
# run clockwise from the top (a..f), with g across the middle. Three extra
# strokes distinguish G, T and R without slanting the character cells.
_BARS = {
    "a": (0, 0, 6, 0),
    "b": (6, 0, 6, 5),
    "c": (6, 5, 6, 10),
    "d": (0, 10, 6, 10),
    "e": (0, 5, 0, 10),
    "f": (0, 0, 0, 5),
    "g": (0, 5, 6, 5),
    "h": (3, 5, 6, 5),
    "i": (3, 0.5, 3, 10.5),
    "j": (3, 5.5, 6, 10.5),
}
_GLYPHS = {
    "0": "abcdef",
    "1": "bc",
    "2": "abdeg",
    "3": "abcdg",
    "4": "bcfg",
    "5": "acdfg",
    "6": "acdefg",
    "7": "abc",
    "8": "abcdefg",
    "9": "abcdfg",
    "A": "abcefg",
    "E": "adefg",
    "G": "acdefh",
    "H": "bcefg",
    "O": "abcdef",
    "R": "abefgj",
    "S": "acdfg",
    "T": "ai",
    " ": "",
}


@lru_cache(maxsize=256)
def stamp_path(text):
    path = QPainterPath()
    x = 0.5
    for char in text:
        # Only the two right segments light up on a 1. Center them in a
        # narrower cell so numbers like 21A don't read as "2 1A".
        offset = x - 5 if char == "1" else x
        for bar in _GLYPHS[char]:
            line = QLineF(*_BARS[bar]).translated(offset, 0.5)
            axis = line.unitVector()
            along = axis.p2() - axis.p1()
            across = QPointF(-along.y(), along.x()) * 0.66
            # Bevel each end and leave the contacts dark, even at thumbnail size.
            start, end = line.p1() + along * 0.4, line.p2() - along * 0.4
            a, b = start + along * 0.6, end - along * 0.6
            path.addPolygon(QPolygonF([start, a + across, b + across, end, b - across, a - across]))
            path.closeSubpath()
        x += 5 if char == "1" else 9
    return path


def draw_stamp(painter, path, x, y, scale):
    painter.save()
    painter.setOpacity(painter.opacity() * 0.675)
    painter.translate(round(x), y)
    painter.scale(scale, scale)
    # A narrow amber fringe mimics the exposure around each lit segment.
    painter.strokePath(path, QPen(QColor(255, 81, 12, 18), 3.0))
    painter.setPen(QPen(QColor(255, 104, 20, 46), 1.2))
    painter.setBrush(QColor("#ffc078"))
    painter.drawPath(path)
    painter.restore()


def rails(painter, film, height, page, number):
    # A single backing keeps the two bands flush with the thumbnail at any DPI.
    backing = QLinearGradient(0, film.top(), 0, film.bottom() + 1)
    for stop in (0.0, 1.0):
        backing.setColorAt(stop, QColor("#282522"))
    for stop in (0.10, 0.90):
        backing.setColorAt(stop, QColor("#0c0b0a"))
    painter.setBrush(backing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(film), 2, 2)
    mark = film.bottom() + 1 - height
    # Center eight complete perforations on each cut frame.
    pitch = film.width() / 8
    w, h = round(pitch * 0.39), round(height * 0.37)
    top = film.top() + round(height * 0.16)
    bottom = film.bottom() + 1 - round(height * 0.16) - h
    opening = page if page.lightness() > 140 else QColor("#a39f95")
    for y in (top, bottom):
        for k in range(8):
            hole = QRectF(film.left() + (k + 0.5) * pitch - w / 2, y, w, h)
            painter.setBrush(QColor("#050505"))
            painter.drawRoundedRect(hole.adjusted(-1, -1, 1, 1), 3, 3)
            painter.setBrush(opening)
            painter.drawRoundedRect(hole, 2.5, 2.5)
    stamp_height = max(11, round(height * 0.32)) * 0.595
    scale = stamp_height / 11
    # Center the middle bar on a pixel so it stays crisp at standard DPI.
    pad = (bottom - mark) // 2 + 0.5 - stamp_height / 2
    label_y = film.top() + height - pad - stamp_height
    draw_stamp(painter, stamp_path("GEOSHOTTR 35"), film.left() + 10, label_y, scale)
    count = stamp_path(f"{number:02d}")
    suffix = stamp_path(f"{number:02d}A")
    left = film.center().x() - count.boundingRect().center().x() * scale
    right = film.right() - 11 - suffix.boundingRect().right() * scale
    draw_stamp(painter, count, left, mark + pad, scale)
    draw_stamp(painter, suffix, right, mark + pad, scale)
    ink = QColor("#eda055")
    painter.setBrush(ink)
    cy = mark + (bottom - mark) / 2
    tip = left + count.boundingRect().left() * scale - 8
    painter.drawPolygon(
        QPolygonF([QPointF(tip - 8, cy - 3), QPointF(tip - 8, cy + 3), QPointF(tip, cy)])
    )
    for k in range(5):
        x = film.right() - 11 - 4 * k
        painter.fillRect(x, top + h + 4, 1 + k % 2, 5, ink)


class Frame(QStyledItemDelegate):
    def sizeHint(self, option, index):
        grid = self.parent()
        assert isinstance(grid, QListWidget)
        # Leave the space between frames outside the clickable item.
        return grid.gridSize() - QSize(FRAME_GAP, ROW_GAP)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        painter.setClipRect(rect)
        app = QApplication.instance()
        assert app is not None
        colors = app.property("filmColors") or [
            "#fcfcfb",
            "#ecf0f2",
            "#15283c",
            "#526376",
            "#d9e0e5",
            "#e6ebf0",
            "#ffb468",
        ]
        page, wash, ink, muted, edge, hover, accent = map(QColor, colors)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        hot = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        rail = rail_height(rect.width())
        film = rect.adjusted(0, 0, 0, -CAPTION)
        rails(painter, film, rail, page, index.row() + 1)
        image = QRectF(film.adjusted(0, rail, 0, -rail))
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon) and not icon.isNull():
            # Fill only the grid aperture. The viewer always opens the entire file.
            thumb = icon.pixmap(THUMBNAIL_SIZE)
            crop = image.size().scaled(QSizeF(thumb.size()), Qt.AspectRatioMode.KeepAspectRatio)
            source = QRectF(QPointF(), crop)
            source.moveCenter(QRectF(thumb.rect()).center())
            painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(image, thumb, source)
        if chosen or hot:
            # Highlight the outside of the whole frame, never the photo-to-film join.
            stroke = 2 if chosen else 1
            inset = stroke / 2
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#ffbd65") if chosen else QColor("#eee8d9"), stroke))
            painter.drawRoundedRect(QRectF(film).adjusted(inset, inset, -inset, -inset), 2, 2)
            if chosen:
                painter.fillRect(rect.x() + rect.width() // 2 - 16, film.bottom() + 1, 32, 3, accent)
        lines = (index.data() or "").splitlines()
        if len(lines) == 2:
            lines.insert(1, "")
        for i, (line, px, color, dy) in enumerate(
            zip(lines, (15, 13, 12), (ink, ink, muted), (6, 26, 43), strict=False)
        ):
            box = QRect(rect.x() + 8, film.bottom() + dy, rect.width() - 16, 20)
            font = fit_font(option.font, line, box.width() - 3, px) if i != 0 else QFont(option.font)
            if i == 0:
                font.setPixelSize(px)
                font.setWeight(QFont.Weight.Medium)
                if chosen and page.lightness() < 135:
                    color = accent
                line = QFontMetrics(font).elidedText(line, Qt.TextElideMode.ElideRight, box.width() - 3)
            painter.setPen(color)
            painter.setFont(font)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, line)
        painter.restore()
