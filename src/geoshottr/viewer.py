"""Read-only Gallery viewer. Decode the selected file independently of its edit history."""

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QColorSpace,
    QIcon,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import hdr
from .controls import glyph, text_style
from .diagnostics import log
from .dialogs import button
from .gallery import Location, description


@dataclass
class Photo:
    image: QImage
    location: Location
    linear: QImage | None = None


def read_photo(path: Path) -> Photo:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    # A filename ending in @2x is still a photograph, not a Qt interface asset.
    image.setDevicePixelRatio(1)
    linear = None
    if hdr.is_pq(path):
        image, linear = hdr.viewer_images(image)
    elif image.colorSpace().isValid() and image.colorSpace() != QColorSpace.NamedColorSpace.SRgb:
        converted = image.convertedToColorSpace(QColorSpace.NamedColorSpace.SRgb)
        if not converted.isNull():
            image = converted
    try:
        _, location = description(path)
    except Exception:
        # Missing or malformed metadata must not prevent viewing valid pixels.
        location = Location()
    return Photo(image, location, linear)


class PhotoCanvas(QWidget):
    zoom_changed = Signal(bool)
    range_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 200)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.image = QImage()
        self.fitted = QImage()
        self.actual = False
        self.pan = QPoint()
        self.drag: QPoint | None = None
        self.message = ""
        self.hdr_window = None

    def clear(self, message=""):
        if self.hdr_window is not None:
            self.hdr_window.release()
            self.hdr_window = None
        self.image = QImage()
        self.fitted = QImage()
        self.pan = QPoint()
        self.drag = None
        self.message = message
        self.setToolTip("")
        self.unsetCursor()
        self.update()

    def display(self, photo: Photo):
        self.clear()
        self.image = photo.image
        if photo.linear is not None:
            from .hdr_view import HDRWindow

            self.hdr_window = HDRWindow(self, photo.linear)
            self.hdr_window.sync_display()
        self.refresh()

    def viewport(self):
        return self.size() * self.devicePixelRatioF()

    def fitted_size(self):
        size = self.image.size().scaled(self.viewport(), Qt.AspectRatioMode.KeepAspectRatio)
        return size.expandedTo(QSize(1, 1))

    def offset(self, size):
        # All geometry here is in physical pixels, including on fractional DPI screens.
        viewport = self.viewport()

        def axis(available, length, shift):
            middle = (available - length) // 2
            if length <= available:
                return middle
            return min(0, max(available - length, middle + shift))

        return QPoint(
            axis(viewport.width(), size.width(), self.pan.x()),
            axis(viewport.height(), size.height(), self.pan.y()),
        )

    def frame(self, image):
        if self.actual:
            return image
        size = self.fitted_size()
        if self.fitted.size() != size or self.fitted.format() != image.format():
            self.fitted = image.scaled(
                size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        return self.fitted

    def refresh(self):
        if not self.image.isNull():
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if self.actual else Qt.CursorShape.PointingHandCursor
            )
            self.setToolTip(
                "Drag to pan · Double-click to fit" if self.actual else "Double-click to view at 100%"
            )
        if self.hdr_window is not None:
            self.hdr_window.refresh()
        self.update()

    def zoom(self, actual, anchor=None):
        if self.image.isNull():
            return
        if actual == self.actual:
            self.zoom_changed.emit(actual)
            return
        self.drag = None
        self.pan = QPoint()
        if actual and anchor is not None:
            fitted = self.fitted_size()
            point = anchor * self.devicePixelRatioF() - self.offset(fitted)
            self.pan = QPoint(
                round(self.image.width() * (0.5 - point.x() / fitted.width())),
                round(self.image.height() * (0.5 - point.y() / fitted.height())),
            )
        self.actual = actual
        self.zoom_changed.emit(actual)
        self.refresh()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.zoom(not self.actual, event.position())

    def mousePressEvent(self, event):
        if self.actual and not self.image.isNull() and event.button() == Qt.MouseButton.LeftButton:
            self.drag = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        point = event.position().toPoint()
        self.pan += (point - self.drag) * self.devicePixelRatioF()
        self.drag = point
        top_left = self.offset(self.image.size())
        delta = self.viewport() - self.image.size()
        self.pan = top_left - QPoint(delta.width() // 2, delta.height() // 2)
        if self.hdr_window is not None:
            self.hdr_window.refresh()
        self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def resizeEvent(self, event):
        self.refresh()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor("#0b0e12"))
            if self.image.isNull():
                painter.setPen(QColor("#c8d2de"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            elif self.hdr_window is None or not self.hdr_window.isVisible():
                dpr = self.devicePixelRatioF()
                painter.scale(1 / dpr, 1 / dpr)
                frame = self.frame(self.image)
                painter.drawImage(self.offset(frame.size()), frame)
        finally:
            painter.end()


class Filename(QLabel):
    """Keep the extension visible when a long screenshot name does not fit."""

    def show_name(self, name):
        self.setToolTip(name)
        self.setText(self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        self.show_name(self.toolTip())


def caption(style="muted"):
    label = QLabel()
    text_style(label, style)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class Viewer(QDialog):
    def __init__(self, paths: list[Path], index: int, parent=None, *, feet=True):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint)
        self.resize(parent.size() if parent else QSize(1150, 760))
        self.setMinimumSize(690, 420)
        self.paths = paths
        self.feet = feet
        self.index = -1
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="viewer")
        self.job: Future[Photo] | None = None
        self.poll = QTimer(self)
        self.poll.setInterval(16)
        self.poll.timeout.connect(self.loaded)
        self.finished.connect(self.shutdown)
        self.canvas = PhotoCanvas()
        self.back = button("Gallery", self.reject)
        self.back.setIcon(QIcon(glyph("back")))
        self.back.setToolTip("Return to Gallery (Esc)")
        self.previous = button("", lambda: self.load(self.index - 1))
        self.next = button("", lambda: self.load(self.index + 1))
        self.number = caption("section")
        self.fit = button("Fit", lambda: self.canvas.zoom(False))
        self.actual = button("100%", lambda: self.canvas.zoom(True))
        self.edit = button("Edit", self.accept, True)
        self.edit.setIcon(QIcon(glyph("edit", "#132337")))
        self.edit.setToolTip("Edit this photo (E)")
        for b, name, action, key in (
            (self.previous, "back", "Previous photo", "Left"),
            (self.next, "next", "Next photo", "Right"),
        ):
            b.setIcon(QIcon(glyph(name)))
            b.setAccessibleName(action)
            b.setToolTip(f"{action} ({key} arrow)")
            QShortcut(QKeySequence(key), self, b.click)
        for control, key, tip in (
            (self.fit, "F", "Fit to window"),
            (self.actual, "1", "One image pixel per screen pixel"),
        ):
            control.setCheckable(True)
            control.setToolTip(f"{tip} ({key})")
            QShortcut(QKeySequence(key), self, control.click)
        QShortcut(QKeySequence("E"), self, self.edit.click)
        self.canvas.zoom_changed.connect(self.zoom_buttons)
        self.canvas.range_changed.connect(self.show_range)
        self.zoom_buttons(False)
        for b in (self.back, self.previous, self.next, self.fit, self.actual, self.edit):
            b.setAutoDefault(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(15, 11, 15, 11)
        header.setSpacing(7)
        left, right = QHBoxLayout(), QHBoxLayout()
        left.addWidget(self.back)
        left.addStretch()
        right.addStretch()
        right.addWidget(self.fit)
        right.addWidget(self.actual)
        right.addSpacing(6)
        right.addWidget(self.edit)
        header.addLayout(left, 1)
        header.addWidget(self.previous)
        header.addWidget(self.number)
        header.addWidget(self.next)
        header.addLayout(right, 1)
        layout.addLayout(header)
        layout.addWidget(self.canvas, 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 10, 16, 10)
        self.filename = Filename()
        text_style(self.filename, "muted")
        self.filename.setTextFormat(Qt.TextFormat.PlainText)
        self.filename.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.filename.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.place = caption("section")
        self.position = caption()
        location = QVBoxLayout()
        location.setSpacing(1)
        location.addWidget(self.place)
        location.addWidget(self.position)
        self.meta = caption()
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.aircraft = caption()
        self.aircraft.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        left_caption = QVBoxLayout()
        left_caption.setSpacing(1)
        left_caption.addWidget(self.filename)
        left_caption.addWidget(self.aircraft)
        footer.addLayout(left_caption, 1)
        footer.addLayout(location)
        footer.addWidget(self.meta, 1)
        layout.addLayout(footer)
        self.canvas.setFocus()
        self.load(index)

    def zoom_buttons(self, actual):
        self.fit.setChecked(not actual)
        self.actual.setChecked(actual)

    def show_range(self, mode):
        image = self.canvas.image
        suffix = self.paths[self.index].suffix[1:].upper()
        self.meta.setText(
            f"{image.width()} × {image.height()}   ·   {suffix}" + (f"   ·   {mode}" if mode else "")
        )

    def load(self, index):
        if not 0 <= index < len(self.paths):
            return
        if self.job is not None:
            self.job.cancel()
        self.index = index
        path = self.paths[index]
        self.setWindowTitle(f"{path.name} · GeoShottr")
        self.number.setText(f"  {index + 1} / {len(self.paths)}  ")
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.paths))
        self.filename.show_name(path.name)
        self.place.clear()
        self.position.clear()
        self.meta.clear()
        self.aircraft.hide()
        self.canvas.clear("Loading photo…")
        for b in self.edit, self.fit, self.actual:
            b.setEnabled(False)
        # Only the current future is consumed. Repeated arrow presses cancel
        # queued reads and cannot replace a newer shot with a stale result.
        self.job = self.pool.submit(read_photo, path)
        self.poll.start()

    def loaded(self):
        if self.job is None or not self.job.done():
            return
        self.poll.stop()
        job, self.job = self.job, None
        try:
            photo = job.result()
        except Exception as exc:
            log.warning("stage=viewer failure=%s", type(exc).__name__)
            self.canvas.clear("Couldn’t open this photo. It may have moved or be unreadable.")
            return
        self.aircraft.setText(photo.location.identity)
        self.aircraft.setVisible(bool(photo.location.identity))
        self.place.setText(photo.location.place)
        self.place.setVisible(bool(photo.location.place))
        self.position.setText(photo.location.display(self.feet))
        self.position.setVisible(bool(self.position.text()))
        self.canvas.display(photo)
        if photo.linear is None:
            self.show_range("")
        for b in self.edit, self.fit, self.actual:
            b.setEnabled(True)

    def shutdown(self):
        self.poll.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.job = None
        self.canvas.clear()
