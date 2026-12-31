"""Full-size exports use the same recipe as the interactive preview."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import log1p
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import config, hdr
from .controls import text_style
from .develop import LOOKS, Edit, History, crop_image, import_lut, read_rgb, render
from .dialogs import button, combo, row
from .gallery import description, qimage


def text(value, style="muted"):
    label = QLabel(value)
    label.setTextFormat(Qt.TextFormat.PlainText)
    text_style(label, style)
    return label


class Histogram(QWidget):
    """RGB distribution from the developed preview, with log-scaled counts."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(72)
        self.setToolTip("RGB histogram · shadows on the left, highlights on the right")
        self.bins: list[int] = []

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            w, h = self.width(), self.height()
            p.fillRect(self.rect(), QColor("#0e141b"))
            p.setPen(QColor("#273342"))
            for grid in range(1, 4):
                p.drawLine(grid * w // 4, 0, grid * w // 4, h)
            if not self.bins:
                return
            peak = log1p(max(1, max(self.bins)))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            for channel, color in enumerate(("#991923", "#138337", "#193698")):
                p.setPen(QPen(QColor(color), max(1, w / 256)))
                for i, count in enumerate(self.bins[channel * 256 : (channel + 1) * 256]):
                    x = (i + 0.5) * w / 256
                    y = h - (h - 5) * log1p(count) / peak
                    p.drawLine(QPointF(x, h), QPointF(x, y))
        finally:
            p.end()


class Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image = QImage()
        self.before = QImage()
        self.box = QRectF()
        self.area = QRectF()
        self.start = QPointF()
        self.compare = False
        self.cropping = False
        self.divider = 0.5
        self.ratio = 0.0

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0d1219"))
        if self.image.isNull():
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        self.area = area = QRectF(
            (self.width() - size.width()) / 2,
            (self.height() - size.height()) / 2,
            size.width(),
            size.height(),
        )
        p.drawImage(area, self.image)
        if self.compare and not self.cropping and not self.before.isNull():
            x = area.left() + self.divider * area.width()
            p.save()
            p.setClipRect(QRectF(area.left(), area.top(), x - area.left(), area.height()))
            p.drawImage(area, self.before)
            p.restore()
            p.setPen(QPen(QColor("white"), 2))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            for at, title in [(area.left() + 12, "Before"), (area.right() - 80, "After")]:
                tag = QRectF(at, area.top() + 12, 68, 26)
                p.fillRect(tag, QColor(0, 0, 0, 170))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, title)
        if self.cropping and not self.box.isEmpty():
            b = self.box
            crop = QRectF(
                area.left() + b.left() * area.width(),
                area.top() + b.top() * area.height(),
                b.width() * area.width(),
                b.height() * area.height(),
            )
            p.save()
            for edge in (
                QRectF(area.topLeft(), QPointF(area.right(), crop.top())),
                QRectF(QPointF(area.left(), crop.bottom()), area.bottomRight()),
                QRectF(QPointF(area.left(), crop.top()), crop.bottomLeft()),
                QRectF(crop.topRight(), QPointF(area.right(), crop.bottom())),
            ):
                p.fillRect(edge, QColor(0, 0, 0, 145))
            p.setPen(QPen(QColor("#ffbf76"), 2))
            p.drawRect(crop)
            p.setPen(QPen(QColor(255, 255, 255, 145), 1))
            for fraction in (1 / 3, 2 / 3):
                x = crop.left() + crop.width() * fraction
                y = crop.top() + crop.height() * fraction
                p.drawLine(QPointF(x, crop.top()), QPointF(x, crop.bottom()))
                p.drawLine(QPointF(crop.left(), y), QPointF(crop.right(), y))
            p.restore()
        p.end()

    def mousePressEvent(self, event):
        if not self.area.contains(event.position()):
            return
        self.start = event.position()
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        a = self.area
        if a.isEmpty() or not a.contains(self.start):
            return
        x = max(a.left(), min(event.position().x(), a.right()))
        y = max(a.top(), min(event.position().y(), a.bottom()))
        if self.cropping:
            dx, dy = x - self.start.x(), y - self.start.y()
            if self.ratio:
                w = min(abs(dx), abs(dy) * self.ratio)
                dx = w if dx >= 0 else -w
                dy = (w if dy >= 0 else -w) / self.ratio
            self.box = QRectF(
                (self.start.x() - a.left()) / a.width(),
                (self.start.y() - a.top()) / a.height(),
                dx / a.width(),
                dy / a.height(),
            ).normalized()
        elif self.compare:
            self.divider = (x - a.left()) / a.width()
        self.update()


class ExportOptions(QDialog):
    def __init__(self, parent, history, dest):
        super().__init__(parent)
        self.setWindowTitle("Export a copy")
        self.setMinimumWidth(530)
        form = QFormLayout(self)
        form.setVerticalSpacing(14)
        self.folder = QLineEdit(str(dest))
        form.addRow("Folder", row(self.folder, button("Browse…", self.choose)))
        self.name = QLineEdit(history.photo.stem + " - edit")
        form.addRow("Filename", self.name)
        self.kind = combo(
            {
                "PNG": "PNG · lossless",
                "JPEG": "JPEG",
                "WebP": "WebP",
                "Original": "Untouched original · all metadata",
            },
            "PNG",
        )
        form.addRow("Format", self.kind)
        self.limit = QSpinBox()
        self.limit.setRange(0, 32768)
        self.limit.setSpecialValueText("Full resolution")
        self.limit.setSuffix(" px")
        form.addRow("Max long edge", self.limit)
        self.quality = QSpinBox()
        self.quality.setRange(1, 100)
        self.quality.setValue(96)
        form.addRow("Quality", self.quality)
        self.gps = QCheckBox("Keep EXIF, including GPS and place name")
        self.gps.setChecked(not history.private)
        form.addRow(self.gps)
        self.hint = text("")
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        self.kind.currentIndexChanged.connect(self.sync)
        self.sync()
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        form.addRow(controls)

    def sync(self):
        raw = self.kind.currentData() == "Original"
        self.limit.setEnabled(not raw)
        self.quality.setEnabled(self.kind.currentData() in ("JPEG", "WebP"))
        self.gps.setEnabled(not raw)
        self.hint.setText(
            "Copies the original file exactly, including all location data. Edits are skipped."
            if raw
            else "Edits are rendered in SDR. A number is added if this name already exists."
        )

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self, "Export folder", self.folder.text())
        if folder:
            self.folder.setText(folder)


class Editor(QDialog):
    rendered = Signal(int, object)
    saved = Signal(object)

    def __init__(self, paths, index, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit photo · GeoShottr")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1250, 780)
        self.paths = paths
        self.cfg = cfg
        self.index = index
        self.exported = False
        self.changed: set[Path] = set()
        self.busy = False
        self.closed = False
        self.serial = 0
        self.preview_job = None
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="develop")
        self.rendered.connect(self.show_render)
        self.saved.connect(self.exported_copy)
        self.finished.connect(self.shutdown)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(12)
        header = QHBoxLayout()
        layout.addLayout(header)
        self.back = button("‹  Gallery", self.accept)
        self.previous = button("‹", lambda: self.load(self.index - 1))
        self.next = button("›", lambda: self.load(self.index + 1))
        self.number = text("")
        self.undo = button("Undo", lambda: self.step(-1))
        self.redo = button("Redo", lambda: self.step(1))
        self.compare = button("Compare", self.split)
        self.compare.setCheckable(True)
        self.compare.setToolTip("Drag the divider to compare before and after")
        self.original = button("Original", self.preview_original)
        self.reconnect = button("Locate original…", self.locate_original)
        header.addWidget(self.reconnect)
        self.original.setCheckable(True)
        self.original.setToolTip("View the untouched original without changing your edits")
        self.export_button = button("Export…", self.export, True)
        for w in [self.back, self.previous, self.number, self.next]:
            header.addWidget(w)
        header.addStretch()
        for w in [self.undo, self.redo, self.original, self.compare, self.export_button]:
            header.addWidget(w)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.canvas = Canvas()
        body.addWidget(self.canvas, 1)
        self.side = QWidget()
        self.side.setFixedWidth(307)
        body.addWidget(self.side)
        tools = QVBoxLayout(self.side)
        tools.setContentsMargins(6, 2, 2, 2)
        tools.setSpacing(9)
        self.title = text("", "section")
        self.title.setWordWrap(True)
        self.meta = text("")
        tools.addWidget(self.title)
        tools.addWidget(self.meta)
        self.histogram = Histogram()
        tools.addWidget(self.histogram)
        self.look = QComboBox()
        self.look.addItems(list(LOOKS))
        self.look.activated.connect(self.apply_look)
        tools.addWidget(row(self.look, button("Import LUT…", self.import_cube)))
        self.sliders = {}
        self.values = {}
        tools.addWidget(self.slider("amount", "Intensity", 0, 100))
        tabs = QTabWidget()
        tools.addWidget(tabs, 1)
        for title, fields in (
            (
                "Light",
                [
                    ("exposure", "Exposure", -300, 300),
                    ("contrast", "Contrast", -100, 100),
                    ("highlights", "Highlights", -100, 100),
                    ("shadows", "Shadows", -100, 100),
                    ("whites", "Whites", -100, 100),
                    ("blacks", "Blacks", -100, 100),
                ],
            ),
            (
                "Color",
                [
                    ("warmth", "Warmth", -100, 100),
                    ("tint", "Tint", -100, 100),
                    ("saturation", "Saturation", -100, 100),
                    ("vibrance", "Vibrance", -100, 100),
                ],
            ),
            (
                "Effects",
                [
                    ("fade", "Film fade", 0, 100),
                    ("clarity", "Clarity", 0, 100),
                    ("sharpen", "Sharpness", 0, 100),
                    ("vignette", "Vignette", 0, 100),
                ],
            ),
        ):
            page = QWidget()
            box = QVBoxLayout(page)
            box.setSpacing(6)
            for field in fields:
                box.addWidget(self.slider(*field))
            box.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            scroll.setObjectName("adjustments")
            scroll.setMinimumHeight(152)
            tabs.addTab(scroll, title)
        self.ratio = combo(
            {
                0.0: "Free crop",
                16 / 9: "16 : 9",
                3 / 2: "3 : 2",
                4 / 3: "4 : 3",
                1.0: "Square",
                4 / 5: "4 : 5",
                9 / 16: "9 : 16",
            },
            0.0,
        )
        self.ratio.currentIndexChanged.connect(self.set_ratio)
        self.crop = button("Crop", self.toggle_crop)
        self.clear_crop = button("Clear", self.remove_crop)
        tools.addWidget(row(self.ratio, self.crop, self.clear_crop))
        self.reset = button("Revert to original", lambda: self.apply(Edit()))
        tools.addWidget(self.reset)
        self.note = text("")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        for control in self.findChildren(type(self.back)):
            control.setAutoDefault(False)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        for key, control in (
            ("Ctrl+Z", self.undo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+E", self.export_button),
            ("Ctrl+Left", self.previous),
            ("Ctrl+Right", self.next),
        ):
            QShortcut(QKeySequence(key), self, control.click)
        self.load(index)

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "histogram"):
            self.histogram.setVisible(self.height() >= 710)

    def reject(self):
        if not self.busy:
            super().reject()

    def slider(self, key, title, low, high):
        group = QWidget()
        box = QVBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(1)
        value = text("")
        value.setAlignment(Qt.AlignmentFlag.AlignRight)
        box.addWidget(row(text(title, "small"), value))
        slide = QSlider(Qt.Orientation.Horizontal)
        slide.setAccessibleName(title)
        slide.setRange(low, high)
        slide.valueChanged.connect(lambda n: self.sliding(key, n))
        slide.sliderReleased.connect(self.commit_slider)
        self.sliders[key] = slide
        self.values[key] = value
        box.addWidget(slide)
        return group

    def sliding(self, key, value):
        self.values[key].setText(f"{value / 100:+.2f} EV" if key == "exposure" else f"{value:+d}")
        if self.sliders[key].isSliderDown():
            if not self.timer.isActive():
                self.timer.start(50)
        else:
            self.commit_slider()

    def controls(self):
        return replace(self.history.current, **{name: s.value() for name, s in self.sliders.items()})

    def commit_slider(self):
        self.apply(self.controls())

    def load(self, index):
        if self.busy or not 0 <= index < len(self.paths):
            return
        try:
            history = History(self.paths[index])
            source = read_rgb(history.original, (1550, 1020))
            place, meta = description(history.original)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot open photo", str(exc))
            if not hasattr(self, "history"):
                raise ValueError("Photo unavailable") from exc
            return
        self.history = history
        self.source = source
        self.hdr_source = hdr.is_pq(history.original)
        self.index = index
        self.number.setText(f"{index + 1} / {len(self.paths)}")
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.paths))
        self.title.setText(place)
        self.meta.setText(meta)
        self.setWindowTitle(f"{history.photo.name} · GeoShottr")
        self.canvas.cropping = False
        self.canvas.image = qimage(source)
        self.canvas.before = self.canvas.image
        self.canvas.update()
        self.side.setEnabled(not history.unavailable)
        self.reconnect.setVisible(history.unavailable)
        self.export_button.setEnabled(not history.unavailable)
        self.sync()

    def locate_original(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Locate the original photo", self.cfg.dest, "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            try:
                self.history.reconnect(Path(path))
                self.changed.add(self.history.photo)
                self.load(self.index)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Unable to reconnect", str(error))

    def sync(self):
        e = self.history.current
        self.undo.setEnabled(self.history.cursor > 0)
        self.redo.setEnabled(self.history.cursor + 1 < len(self.history.edits))
        self.reset.setEnabled(e != Edit())
        self.look.clear()
        self.look.addItems(list(LOOKS))
        if e.lut:
            self.look.addItem(Path(e.lut).stem)
            self.look.setCurrentIndex(self.look.count() - 1)
        else:
            self.look.setCurrentText(e.look)
        for name, slider in self.sliders.items():
            slider.blockSignals(True)
            v = getattr(e, name)
            slider.setValue(v)
            self.values[name].setText(f"{v / 100:+.2f} EV" if name == "exposure" else f"{v:+d}")
            slider.blockSignals(False)
        self.original.setChecked(False)
        self.crop.setText("Apply" if self.canvas.cropping else "Crop")
        self.preview()

    def apply(self, edit):
        try:
            self.history.change(edit)
            self.changed.add(self.history.photo)
            self.sync()
        except (OSError, ValueError) as error:
            self.sync()
            QMessageBox.warning(self, "Could not save edits", str(error))

    def step(self, direction):
        try:
            self.history.move(direction)
            self.changed.add(self.history.photo)
            self.canvas.cropping = False
            self.sync()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not save edits", str(error))

    def apply_look(self, index):
        if index < len(LOOKS):
            self.apply(replace(self.history.current, look=self.look.itemText(index), lut=""))

    def import_cube(self):
        name, _ = QFileDialog.getOpenFileName(self, "Import a 3D LUT", "", "3D LUT (*.cube *.CUBE)")
        if name:
            try:
                self.apply(replace(self.history.current, look="Original", lut=import_lut(Path(name))))
            except (ValueError, OSError, OverflowError) as error:
                QMessageBox.warning(self, "Cannot import LUT", str(error))

    def split(self):
        self.original.setChecked(False)
        self.canvas.cropping = False
        self.preview()

    def preview_original(self):
        self.compare.setChecked(False)
        self.canvas.cropping = False
        self.preview()

    def set_ratio(self):
        self.canvas.ratio = self.ratio.currentData()
        if self.canvas.cropping:
            self.canvas.box = QRectF()
            self.canvas.update()

    def remove_crop(self):
        self.canvas.cropping = False
        self.apply(replace(self.history.current, crop=Edit().crop))

    def toggle_crop(self):
        self.compare.setChecked(False)
        self.original.setChecked(False)
        if self.canvas.cropping:
            b = self.canvas.box
            self.canvas.cropping = False
            if b.width() > 0.005 and b.height() > 0.005:
                self.apply(
                    replace(
                        self.history.current,
                        crop=(b.left(), b.top(), min(1.0, b.right()), min(1.0, b.bottom())),
                    )
                )
                return
        else:
            self.canvas.cropping = True
            self.set_ratio()
        self.preview()

    def worker(self, task, signal, *args):
        def run():
            try:
                result = task()
            except Exception as error:
                result = error
            if not self.closed:
                signal.emit(*args, result)

        return self.pool.submit(run)

    def preview(self):
        self.timer.stop()
        self.serial += 1
        if self.preview_job:
            self.preview_job.cancel()
        self.canvas.compare = self.compare.isChecked()
        self.canvas.setCursor(
            Qt.CursorShape.CrossCursor
            if self.canvas.cropping
            else Qt.CursorShape.SplitHCursor
            if self.canvas.compare
            else Qt.CursorShape.ArrowCursor
        )
        self.crop.setText("Apply" if self.canvas.cropping else "Crop")
        e = self.controls() if not self.original.isChecked() else Edit()
        if self.canvas.cropping:
            e = replace(e, crop=Edit().crop)
        source = self.source
        compare = self.canvas.compare

        def preview_data():
            result = render(source, e)
            return (
                qimage(result),
                qimage(crop_image(source, e.crop)) if compare else QImage(),
                result.histogram(),
            )

        self.preview_job = self.worker(preview_data, self.rendered, self.serial)
        h = self.history
        status = "Edits saved locally" if len(h.edits) > 1 else "Original preserved"
        if self.canvas.cropping:
            status = "Drag a rectangle on the photo, then click Apply."
        elif self.canvas.compare:
            status = "Drag the divider to compare."
        elif self.original.isChecked():
            status = "Viewing original"
        if h.unavailable:
            status = "Original or edit history unavailable. This version is read-only."
        source_label = "Original" if h.photo == h.original else "Version of"
        self.note.setText(
            f"{status}    ·    {source_label} {h.original.name}"
            + ("    ·    HDR source, SDR edits" if self.hdr_source else "")
        )
        self.note.setToolTip(str(h.original))

    def show_render(self, serial, result):
        if serial != self.serial:
            return
        if isinstance(result, Exception):
            self.note.setText(f"Preview failed. {result}")
            return
        self.canvas.image, self.canvas.before, self.histogram.bins = result
        self.histogram.update()
        self.canvas.update()

    def export(self):
        if self.canvas.cropping:
            self.toggle_crop()
        options = ExportOptions(self, self.history, self.cfg.dest or config.suggested_output())
        if self.original.isChecked():
            options.kind.setCurrentIndex(options.kind.findData("Original"))
        if not options.exec():
            return
        folder = Path(options.folder.text())
        if not folder.is_absolute() or any(
            folder.resolve() == Path(f[0]).resolve() for f in self.cfg.folders
        ):
            QMessageBox.warning(
                self, "Export folder", "Choose a destination outside your monitored source folders."
            )
            return
        args = (
            folder,
            options.name.text(),
            options.kind.currentData(),
            options.limit.value(),
            options.quality.value(),
            options.gps.isChecked(),
        )
        self.busy = True
        self.setEnabled(False)
        self.note.setText("Exporting full-resolution copy…")
        self.worker(lambda: self.history.export(*args), self.saved)

    def exported_copy(self, result):
        self.setEnabled(True)
        self.busy = False
        if isinstance(result, Exception):
            self.note.setText(f"Export failed. {result}")
            return
        self.exported = True
        self.note.setText(f"Saved   ·   {result}")
