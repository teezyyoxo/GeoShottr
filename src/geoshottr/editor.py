"""Full-size exports use the same recipe as the interactive preview."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import log1p
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import config, hdr
from .brush_ui import BrushCanvas
from .controls import Dropdown, Segments, text_style
from .develop import LOOKS, Edit, History, crop_image, import_lut, read_rgb, render
from .dialogs import button, combo, row
from .domain import altitude, coordinates
from .film import STOCKS
from .gallery import description, qimage
from .retouch import toolbar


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


class Canvas(BrushCanvas):
    crop_changed = Signal()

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
        self.area = area = self.display_rect(self.image)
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
        self.draw_brush(p)
        p.end()

    def mousePressEvent(self, event):
        if self.start_brush(event):
            return
        if not self.area.contains(event.position()):
            return
        self.start = event.position()
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.move_brush(event):
            return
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
            self.crop_changed.emit()
        elif self.compare:
            self.divider = (x - a.left()) / a.width()
        self.update()


class ExportOptions(QDialog):
    def __init__(self, parent, history, dest):
        super().__init__(parent)
        self.setWindowTitle("Export a copy")
        self.setMinimumWidth(530)
        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setVerticalSpacing(14)
        self.folder = QLineEdit(str(dest))
        form.addRow("Folder", row(self.folder, button("Browse…", self.choose)))
        self.name = QLineEdit(history.photo.stem + " - edit")
        form.addRow("Filename", self.name)
        self.kind = combo(
            {
                "PNG": "PNG · lossless",
                "JPEG": "JPEG · Apple Photos",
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
        self.gps.toggled.connect(self.sync)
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
            else "Keeps available GPS data and adds coordinates and altitude to the JPEG caption."
            if self.kind.currentData() == "JPEG" and self.gps.isChecked()
            else "This copy omits EXIF, GPS and the location caption."
            if not self.gps.isChecked()
            else "Edits are rendered in SDR. A number is added if this name already exists."
        )

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self, "Export folder", self.folder.text())
        if folder:
            self.folder.setText(folder)


class DiscardChanges(QDialog):
    DISCARD = 2

    def __init__(self, parent, photos):
        super().__init__(parent)
        self.setWindowTitle("Unsaved edits · GeoShottr")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(text("Discard changes?", "title"))
        details = QHBoxLayout()
        details.setSpacing(14)
        if photos == [parent.history.photo]:
            thumb = QLabel()
            thumb.setPixmap(
                QPixmap.fromImage(
                    parent.canvas.image.scaled(
                        88,
                        66,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            )
            details.addWidget(thumb)
        description = QVBoxLayout()
        multiple = len(photos) > 1
        if multiple:
            description.addWidget(text(f"{len(photos)} photos with unsaved edits", "section"))
        for photo in photos[:3]:
            name = text("", "muted" if multiple else "section")
            name.setText(name.fontMetrics().elidedText(photo.name, Qt.TextElideMode.ElideMiddle, 300))
            name.setToolTip(str(photo))
            description.addWidget(name)
        if len(photos) > 3:
            description.addWidget(text(f"and {len(photos) - 3} more"))
        message = text(
            "Discarding restores each photo’s last saved edit. Originals and exports stay untouched."
            if multiple
            else "Discarding restores the last saved edit. Your original and exported copies stay untouched."
        )
        message.setWordWrap(True)
        description.addWidget(message)
        details.addLayout(description, 1)
        layout.addLayout(details)
        actions = QHBoxLayout()
        self.discard = button("Discard changes", lambda: self.done(self.DISCARD))
        self.discard.setObjectName("remove")
        self.discard.setAutoDefault(False)
        actions.addWidget(self.discard)
        actions.addStretch()
        self.keep = button("Keep editing", self.reject)
        self.keep.setDefault(True)
        self.keep.setFocus()
        actions.addWidget(self.keep)
        self.save = button("Save all edits" if multiple else "Save edits", self.accept, True)
        self.save.setAutoDefault(False)
        actions.addWidget(self.save)
        layout.addSpacing(4)
        layout.addLayout(actions)
        self.setMinimumWidth(462)
        self.adjustSize()


class Editor(QDialog):
    rendered = Signal(int, object)
    saved = Signal(object)
    history: History
    source: Image.Image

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
        self.drafts: dict[Path, History] = {}
        self.native = None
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
        self.save_button = button("Save edits", self.save_edits)
        self.save_button.setToolTip(
            "Save adjustments and undo history locally without exporting a copy"
        )
        self.export_button = button("Export…", self.export, True)
        for w in [self.back, self.previous, self.number, self.next]:
            header.addWidget(w)
        header.addStretch()
        for w in [
            self.undo,
            self.redo,
            self.original,
            self.compare,
            self.save_button,
            self.export_button,
        ]:
            header.addWidget(w)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.canvas = Canvas()
        self.canvas.crop_changed.connect(self.update_save_state)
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
        self.meta.setWordWrap(True)
        tools.addWidget(self.title)
        tools.addWidget(self.meta)
        self.mode = Segments({"develop": "Develop", "film": "Film", "retouch": "Retouch"}, "develop")
        tools.addWidget(self.mode)
        self.histogram = Histogram()
        tools.addWidget(self.histogram)
        self.look = Dropdown()
        self.look.addItems(list(LOOKS))
        self.look.activated.connect(self.apply_look)
        self.look_row = row(self.look, button("Import LUT…", self.import_cube))
        self.look.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.look.setMinimumContentsLength(9)
        tools.addWidget(self.look_row)
        self.sliders = {}
        self.values = {}
        self.intensity = self.slider("amount", "Intensity", 0, 100)
        tools.addWidget(self.intensity)
        self.pages = QStackedWidget()
        tools.addWidget(self.pages, 1)
        tabs = QTabWidget()
        self.pages.addWidget(tabs)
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
                    ("grain", "Grain", 0, 100),
                    ("halation", "Halation", 0, 100),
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
        self.pages.addWidget(self.film_panel())
        self.pages.addWidget(self.brush_panel())
        self.mode.currentIndexChanged.connect(self.switch_mode)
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
        self.reset = button("Revert to original", self.revert)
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
            ("Ctrl+S", self.save_button),
            ("Ctrl+E", self.export_button),
            ("Ctrl+Left", self.previous),
            ("Ctrl+Right", self.next),
        ):
            QShortcut(QKeySequence(key), self, control.click)
        self.load(index)

    def scroll_panel(self, widget):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        scroll.setMinimumHeight(175)
        scroll.setObjectName("adjustments")
        return scroll

    def film_panel(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(1, 3, 1, 3)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.stocks = {}
        for i, (name, stock) in enumerate(STOCKS.items()):
            card = QToolButton()
            card.setObjectName("stock")
            card.setText(name)
            card.setCheckable(True)
            card.setIconSize(QSize(125, 72))
            card.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            card.setToolTip(stock.description)
            card.clicked.connect(lambda _, s=name: self.choose_stock(s))
            grid.addWidget(card, i // 2, i % 2)
            self.stocks[name] = card
        box.addLayout(grid)
        self.stock_note = text("")
        self.stock_note.setWordWrap(True)
        box.addWidget(self.stock_note)
        box.addWidget(button("Clear look", lambda: self.choose_stock("Original")))
        box.addStretch()
        return self.scroll_panel(page)

    def choose_stock(self, name):
        self.apply(replace(self.history.current, look=name, lut=""))

    def stock_previews(self):
        # Use the active photo, including crop and cleanup, at swatch size.
        e = self.history.current
        key = (self.history.photo, e.crop, e.strokes)
        if getattr(self, "swatches", None) == key:
            return
        self.swatches = key
        photo = self.source.copy()
        photo.thumbnail((330, 240))
        base = render(photo, Edit(strokes=e.strokes, crop=e.crop))
        for name, b in self.stocks.items():
            pix = QPixmap.fromImage(qimage(render(base, Edit(look=name))))
            pix = pix.scaled(
                250,
                144,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            cut = pix.copy((pix.width() - 250) // 2, (pix.height() - 144) // 2, 250, 144)
            cut.setDevicePixelRatio(2)
            b.setIcon(QIcon(cut))

    def brush_panel(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(2, 4, 3, 4)
        box.setSpacing(9)
        self.remove_handle = button("Remove MSFS toolbar handle", self.fix_toolbar)
        self.remove_handle.setToolTip("Find the top-center line and arrow. Undo restores them.")
        box.addWidget(self.remove_handle)
        box.addSpacing(4)
        self.brush = Segments({"heal": "Heal", "clone": "Clone", "erase": "Erase"}, "heal")
        box.addWidget(self.brush)
        self.brush.currentIndexChanged.connect(self.change_brush)
        self.instruction = text("")
        self.instruction.setWordWrap(True)
        box.addWidget(self.instruction)
        self.pick = button("Set source", self.pick_source)
        box.addWidget(self.pick)
        self.pick.hide()
        self.canvas.sampled.connect(self.brush_hint)
        self.canvas.painted.connect(self.stroke)
        self.brush_sliders = {}
        for key, title, low, high, initial, unit in (
            ("diameter", "Brush size", 2, 512, 40, " px"),
            ("feather", "Feather", 0, 100, 35, "%"),
            ("opacity", "Opacity", 1, 100, 100, "%"),
        ):
            slide = QSlider(Qt.Orientation.Horizontal)
            slide.setRange(low, high)
            slide.setAccessibleName(title)
            value = text("")
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            box.addWidget(row(text(title), value))
            box.addWidget(slide)
            self.brush_sliders[key] = slide
            slide.valueChanged.connect(
                lambda n, label=value, suffix=unit: label.setText(str(n) + suffix)
            )
            slide.valueChanged.connect(self.brush_settings)
            slide.setValue(initial)
        self.show_mask = button("Show mask", self.preview)
        self.show_mask.setCheckable(True)
        self.clear_strokes = button(
            "Clear retouch", lambda: self.apply(replace(self.history.current, strokes=()))
        )
        box.addWidget(row(self.show_mask, self.clear_strokes))
        self.fit_button = button("Fit", lambda: self.canvas.magnify(0))
        self.actual = button("100%", lambda: self.canvas.magnify(1))
        self.zoom_label = text("Zoom")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.canvas.zoomed.connect(
            lambda scale: self.zoom_label.setText(f"{scale:.0%}" if scale else "Zoom")
        )
        box.addWidget(row(self.zoom_label, self.fit_button, self.actual))
        hint = text(
            "Scroll to zoom. Right-drag to pan. Shift-click extends the last stroke in a straight line."
        )
        hint.setWordWrap(True)
        box.addWidget(hint)
        box.addStretch()
        return self.scroll_panel(page)

    def brush_settings(self):
        if len(self.brush_sliders) < 3:
            return
        width = self.native.width if self.native is not None else 1
        self.canvas.diameter = min(1, self.brush_sliders["diameter"].value() / width)
        self.canvas.feather = self.brush_sliders["feather"].value()
        self.canvas.opacity = self.brush_sliders["opacity"].value()
        self.canvas.update()

    def change_brush(self):
        self.compare.setChecked(False)
        self.original.setChecked(False)
        self.canvas.cancel_brush()
        self.preview()

    def pick_source(self):
        self.canvas.picking = True
        self.brush_hint()

    def brush_hint(self):
        mode = self.brush.currentData()
        self.pick.setVisible(mode == "clone")
        self.instruction.setText(
            {
                "heal": "Paint over small distractions to blend in the surrounding colors.",
                "clone": "Click a clean area to sample it, then paint over the distraction."
                if not self.canvas.anchor or self.canvas.picking
                else "Paint with the sampled pixels. Alt-click to pick a new source.",
                "erase": "Brush away previous retouching to restore the underlying photo.",
            }[mode]
        )

    def stroke(self, stroke):
        e = self.history.current
        self.apply(replace(e, strokes=e.strokes + (stroke,)))

    def fix_toolbar(self):
        if not self.native:
            return
        found = toolbar(self.native)
        if not found:
            self.instruction.setText(
                "No clear toolbar handle found. Use Heal to brush over it manually."
            )
            return
        self.compare.setChecked(False)
        self.original.setChecked(False)
        self.show_mask.setChecked(False)
        self.canvas.cancel_brush()
        self.stroke(found)

    def switch_mode(self, index):
        self.canvas.cancel_brush()
        self.canvas.magnify(0)
        self.canvas.cropping = False
        self.original.setChecked(False)
        self.compare.setChecked(False)
        self.pages.setCurrentIndex(index)
        self.histogram.setVisible(index == 0 and self.height() >= 710)
        self.look_row.setVisible(index != 2)
        self.intensity.setVisible(index != 2)
        if index == 1:
            self.stock_previews()
        if index != 2:
            self.native = None
        self.preview()

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "histogram"):
            self.histogram.setVisible(self.height() >= 710 and self.mode.currentData() == "develop")

    def pending_crop(self):
        b = self.canvas.box
        if self.canvas.cropping and b.width() > 0.005 and b.height() > 0.005:
            return b.left(), b.top(), min(1.0, b.right()), min(1.0, b.bottom())
        return None

    def pending_edit(self):
        # Other slider changes have already reached history. Previewing a photo
        # must never clamp an older recipe to today's control ranges.
        edit = self.history.current
        for key, slider in self.sliders.items():
            if slider.isSliderDown():
                edit = replace(edit, **{key: slider.value()})
        if crop := self.pending_crop():
            return replace(edit, crop=crop)
        return edit

    def unsaved(self):
        return not self.history.unavailable and self.history.differs_from_saved(self.pending_edit())

    def update_save_state(self):
        self.save_button.setEnabled(self.unsaved())
        self.setWindowModified(self.save_button.isEnabled() or bool(self.drafts))

    def save_current(self):
        self.history.change(self.pending_edit())
        self.history.save()
        self.changed.add(self.history.photo)

    def save_edits(self):
        if self.busy or self.history.unavailable:
            return False
        try:
            self.save_current()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not save edits", str(error))
            return False
        self.canvas.cropping = False
        self.sync()
        return True

    def confirm_leave(self):
        if self.busy:
            return False
        photos = list(self.drafts)
        if self.unsaved():
            photos.append(self.history.photo)
        elif self.history.dirty:
            # A pending crop or slider can already match the saved version.
            if not self.save_edits():
                return False
        if not photos:
            return True
        dialog = DiscardChanges(self, photos)
        choice = dialog.exec()
        dialog.deleteLater()
        if choice not in (QDialog.DialogCode.Accepted, DiscardChanges.DISCARD):
            return False
        for path in photos:
            history = self.drafts.get(path, self.history)
            try:
                if choice == DiscardChanges.DISCARD:
                    history.discard()
                elif history is self.history:
                    self.save_current()
                else:
                    history.save()
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Could not update edits", f"{path.name}\n{error}")
                return False
            self.drafts.pop(path, None)
            self.changed.add(path)
        return True

    def done(self, result):
        # Gallery, Escape and the title-bar close button all finish through QDialog.done.
        if self.confirm_leave():
            super().done(result)

    def revert(self):
        self.canvas.cropping = False
        self.compare.setChecked(False)
        self.canvas.cancel_brush()
        self.apply(Edit())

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
        # Switching photos never prompts. Keep only edit recipes, not the image buffers.
        if hasattr(self, "history") and not self.history.unavailable:
            try:
                self.history.change(self.pending_edit())
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Could not keep draft", str(error))
                return
        try:
            history = History(self.paths[index])
            history.begin_editing()
            source = read_rgb(history.original, (1550, 1020))
            size, location = description(history.original)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot open photo", str(exc))
            if not hasattr(self, "history"):
                raise ValueError("Photo unavailable") from exc
            return
        self.canvas.cancel_brush()
        self.canvas.magnify(0)
        self.show_mask.setChecked(False)
        self.native = None
        if hasattr(self, "history") and self.history.dirty:
            self.drafts[self.history.photo] = self.history
        self.history = history
        if not history.unavailable:
            self.drafts.pop(history.photo, None)
        self.source = source
        self.hdr_source = hdr.is_pq(history.original)
        self.index = index
        self.number.setText(f"{index + 1} / {len(self.paths)}")
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.paths))
        self.title.setText(location.place or history.original.stem)
        if location.metres is not None:
            size += "   ·   " + altitude(location.metres, self.cfg.feet)
        coords = coordinates(*location.position) if location.position else "No GPS"
        self.meta.setText("\n".join(filter(None, (coords, size, location.identity))))
        self.setWindowTitle(f"{history.photo.name}[*] · GeoShottr")
        self.canvas.cropping = False
        self.canvas.image = qimage(source)
        self.canvas.before = self.canvas.image
        self.canvas.update()
        self.side.setEnabled(not history.unavailable)
        self.reconnect.setVisible(history.unavailable)
        self.original.setEnabled(not history.unavailable)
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
        for name, b in self.stocks.items():
            b.setChecked(name == e.look and not e.lut)
        self.stock_note.setText(
            STOCKS[e.look].description
            if e.look in STOCKS
            else "Choose a film profile. Add grain or halation under Develop → Effects."
        )
        if self.mode.currentData() == "film":
            self.stock_previews()
        self.clear_strokes.setEnabled(bool(e.strokes))
        self.handle_removed = any(s.tool == "handle" for s in e.strokes)
        self.remove_handle.setText(
            "Toolbar handle removed" if self.handle_removed else "Remove MSFS toolbar handle"
        )
        if not e.strokes:
            self.canvas.cancel_brush()
            self.show_mask.setChecked(False)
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
            self.canvas.cancel_brush()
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
            self.update_save_state()
            self.canvas.update()

    def remove_crop(self):
        self.canvas.cropping = False
        self.apply(replace(self.history.current, crop=Edit().crop))

    def toggle_crop(self):
        self.compare.setChecked(False)
        self.original.setChecked(False)
        if self.canvas.cropping:
            crop = self.pending_crop()
            self.canvas.cropping = False
            if crop:
                self.apply(replace(self.history.current, crop=crop))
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
        self.update_save_state()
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
        brush = self.mode.currentData() == "retouch"
        interactive = brush and not (
            self.canvas.cropping
            or self.canvas.compare
            or self.original.isChecked()
            or self.history.unavailable
        )
        if self.canvas.cropping or self.original.isChecked() or self.canvas.compare:
            self.canvas.magnify(0)
        full = self.native if brush else None
        source = self.source
        original = self.history.original
        compare = self.canvas.compare
        overlay = interactive and self.show_mask.isChecked()
        if brush:
            self.brush_hint()
        # A pending crop or source change must finish rendering before accepting strokes.
        ready = interactive and full is not None and self.canvas.crop_area == e.crop
        self.canvas.brush_mode(self.brush.currentData() if ready else "", e.crop)
        self.remove_handle.setEnabled(interactive and full is not None and not self.handle_removed)
        self.actual.setEnabled(interactive and full is not None)
        self.show_mask.setEnabled(interactive and bool(e.strokes))
        self.pick.setEnabled(interactive)

        def preview_data():
            native = read_rgb(original) if brush and full is None else full
            image = native if native is not None else source
            result = render(image, e, overlay=overlay)
            return (
                qimage(result),
                qimage(crop_image(image, e.crop)) if compare else QImage(),
                result.histogram(),
                native,
                interactive,
                e.crop,
            )

        self.preview_job = self.worker(preview_data, self.rendered, self.serial)
        h = self.history
        status = "Edits saved locally" if len(h.edits) > 1 else "Originals are always preserved."
        if self.unsaved():
            status = "Unsaved edits"
        if brush and full is None:
            status = "Loading full resolution…"
        if self.canvas.cropping:
            status = "Drag a rectangle on the photo, then click Apply."
        elif self.canvas.compare:
            status = "Drag the divider to compare."
        elif self.original.isChecked():
            status = "Viewing original"
        if h.unavailable:
            status = "Original or edit history unavailable. This version is read-only."
        if self.drafts:
            count = len(self.drafts)
            status += f"    ·    Unsaved edits on {count} other photo{'s' if count != 1 else ''}"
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
        self.canvas.image, self.canvas.before, self.histogram.bins, self.native, interactive, crop = (
            result
        )
        if interactive:
            self.brush_sliders["diameter"].setMaximum(min(1024, self.native.width))
            self.brush_settings()
            self.canvas.brush_mode(self.brush.currentData(), crop)
            self.remove_handle.setEnabled(not self.handle_removed)
            self.actual.setEnabled(True)
            self.brush_hint()
        if self.note.text().startswith("Loading full resolution…"):
            self.note.setText(
                self.note.text().replace("Loading full resolution…", "Full resolution loaded", 1)
            )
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
            self.cfg.camera(),
        )
        self.busy = True
        self.exporting_edits = options.kind.currentData() != "Original"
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
        if self.exporting_edits and self.history.dirty:
            if not self.save_edits():
                self.note.setText(f"Exported copy. Local edits still unsaved.    ·    {result}")
                return
        self.note.setText(f"Saved   ·   {result}")
