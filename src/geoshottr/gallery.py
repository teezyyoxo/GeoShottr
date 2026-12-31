"""Browse existing outputs independently of the simulator and current session."""

import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from .controls import glyph, text_style
from .develop import Edit, History, read_rgb, recipe_path, render
from .dialogs import button
from .places import lookup


def qimage(im):
    im = im.convert("RGB") if im.mode != "RGB" else im
    return QImage(im.tobytes(), im.width, im.height, im.width * 3, QImage.Format.Format_RGB888).copy()


def scan(roots):
    found = {}
    for root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [
                d
                for d in dirs
                if not d.startswith(".")
                and not (Path(folder) / d).is_symlink()
                and not getattr(Path(folder) / d, "is_junction", lambda: False)()
            ]
            for name in files:
                path = Path(folder) / name
                if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp") or path.is_symlink():
                    continue
                try:
                    found[path.resolve()] = path.stat().st_mtime
                except OSError:
                    continue
    return sorted(found.items(), key=lambda item: item[1], reverse=True)


def description(path):
    with Image.open(path) as im:
        size = im.size
        gps = im.getexif().get_ifd(34853)
    try:

        def degrees(tag):
            v, m, s = map(float, gps[tag])
            return (v + m / 60 + s / 3600) * (-1 if gps[tag - 1] in ("S", "W") else 1)

        lat, lon = degrees(2), degrees(4)
        if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180):
            raise ValueError
        place = lookup(lat, lon) or f"{lat:.3f}°, {lon:.3f}°"
        coords = f"{lat:.5f}°, {lon:.5f}°"
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        place, coords = path.stem, "No GPS"
    return place, f"{size[0]} × {size[1]}   ·   {coords}"


def load_tile(path):
    badge = ""
    im = None
    if recipe_path(path).is_file():
        h = History(path)
        if h.unavailable:
            badge = "Offline"
        elif h.current != Edit() or h.original != h.photo:
            badge = "Version" if h.original != h.photo else "Edited"
            try:
                im = render(read_rgb(h.original, (600, 400)), h.current)
            except (ValueError, OSError):
                badge = "Check edit"
    if im is None:
        im = read_rgb(path, (480, 280))
    return qimage(im), *description(path), badge


class Gallery(QDialog):
    result_ready = Signal(int, object, object)

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Gallery · GeoShottr")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint)
        self.resize(1150, 760)
        self.setMinimumSize(730, 480)
        self.pool = ThreadPoolExecutor(2, thread_name_prefix="gallery")
        self.epoch = 0
        self.closed = False
        self.by_path: dict[Path, QListWidgetItem] = {}
        self.waiting: list[Path] = []
        self.active = 0
        self.extra: list[Path] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(12)
        header = QHBoxLayout()
        self.back = button("Back to GeoShottr", self.reject)
        self.back.setIcon(QIcon(glyph("back")))
        self.back.setAutoDefault(False)
        self.back.setToolTip("Return to the main window (Esc)")
        header.addWidget(self.back)
        header.addSpacing(8)
        heading = QLabel("Gallery")
        text_style(heading, "title")
        header.addWidget(heading)
        self.count = QLabel()
        text_style(self.count, "count")
        header.addWidget(self.count)
        header.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search place or filename")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(174)
        self.search.setFocus()
        self.search.textChanged.connect(self.filter)
        header.addWidget(self.search)
        self.folder = QComboBox()
        self.folder.setMaximumWidth(190)
        self.folder.setMinimumWidth(124)
        self.folder.addItem("All folders", None)
        for path in cfg.gallery_paths():
            if path.is_dir() or str(path) == cfg.dest:
                self.add_root(path)
        self.folder.currentIndexChanged.connect(self.reload)
        header.addWidget(self.folder)
        header.addWidget(button("Browse…", self.browse))
        header.addWidget(button("Refresh", self.reload))
        layout.addLayout(header)
        self.grid = QListWidget()
        self.grid.setObjectName("gallery")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(246, 139))
        self.grid.setGridSize(QSize(266, 199))
        self.grid.setWordWrap(False)
        self.grid.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.grid.itemActivated.connect(self.open_editor)
        self.grid.currentItemChanged.connect(self.selection)
        layout.addWidget(self.grid, 1)
        footer = QHBoxLayout()
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        text_style(self.info, "muted")
        self.info.setWordWrap(True)
        footer.addWidget(self.info, 1)
        self.reveal = button("Open folder", self.reveal_image)
        self.develop = button("Edit photo", self.open_editor, True)
        self.develop.setDefault(False)
        footer.addWidget(self.reveal)
        footer.addWidget(self.develop)
        layout.addLayout(footer)
        self.result_ready.connect(self.loaded)
        self.finished.connect(self.shutdown)
        self.reload()

    def add_root(self, path):
        self.folder.addItem(f"{path.parent.name} / {path.name}", str(path))
        self.folder.setItemData(self.folder.count() - 1, str(path), Qt.ItemDataRole.ToolTipRole)

    def browse(self):
        choice = QFileDialog.getExistingDirectory(self, "Browse a screenshot folder", self.cfg.dest)
        if choice:
            path = Path(choice)
            if self.folder.findData(str(path)) < 0:
                self.extra.append(path)
                self.add_root(path)
            self.folder.setCurrentIndex(self.folder.findData(str(path)))

    def shutdown(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)

    def submit(self, token, func, arg):
        epoch = self.epoch

        def run():
            try:
                result = func(arg)
            except Exception:
                result = None
            if not self.closed:
                self.result_ready.emit(epoch, token, result)

        self.pool.submit(run)

    def reload(self):
        self.epoch += 1
        self.by_path.clear()
        self.grid.clear()
        self.active = 0
        self.waiting.clear()
        self.info.setText("Looking for screenshots…")
        self.count.setText("Scanning")
        self.develop.setEnabled(False)
        self.reveal.setEnabled(False)
        root = self.folder.currentData()
        self.submit(None, scan, [Path(root)] if root else self.cfg.gallery_paths() + self.extra)

    def loaded(self, epoch, path, result):
        if self.closed or self.epoch != epoch:
            return
        if path is None:
            for file, stamp in result or []:
                date = datetime.fromtimestamp(stamp).strftime("%b %d, %Y   ·   %H:%M")
                item = QListWidgetItem(file.stem[:24] + chr(10) + date)
                item.setSizeHint(QSize(260, 193))
                item.setData(Qt.ItemDataRole.UserRole, file)
                item.setData(Qt.ItemDataRole.UserRole + 1, date)
                item.setToolTip(str(file))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.grid.addItem(item)
                self.by_path[file] = item
            self.waiting = list(reversed(self.by_path))
            self.filter()
            if not self.by_path:
                self.info.setText("No images yet. Choose Browse to open an existing screenshot folder.")
        else:
            self.active -= 1
            item = self.by_path[path]
            if result:
                image, place, detail, edited = result
                thumb = QPixmap.fromImage(image).scaled(
                    246,
                    139,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                icon = QIcon(thumb)
                icon.addPixmap(thumb, QIcon.Mode.Selected)
                item.setIcon(icon)
                item.setText(
                    place[:29]
                    + chr(10)
                    + item.data(Qt.ItemDataRole.UserRole + 1)
                    + ("  ·  " + edited if edited else "")
                )
                item.setToolTip(f"{path}" + chr(10) + detail)
                if self.search.text():
                    self.filter()
            else:
                item.setText("Preview unavailable")
            if self.grid.currentItem() is item:
                self.selection()
        self.schedule()

    def schedule(self):
        while self.active < 3 and self.waiting:
            file = self.waiting.pop()
            self.active += 1
            self.submit(file, load_tile, file)

    def filter(self):
        text = self.search.text().casefold().strip()
        visible = []
        for file, item in self.by_path.items():
            hide = bool(text and text not in (file.name + " " + item.text()).casefold())
            item.setHidden(hide)
            if not hide:
                visible.append(item)
        self.count.setText(f"{len(visible)} photos")
        if visible and self.grid.currentItem() not in visible:
            self.grid.setCurrentItem(visible[0])
        self.selection()

    def selection(self):
        item = self.grid.currentItem()
        valid = item is not None and not item.isHidden()
        self.reveal.setEnabled(valid)
        self.develop.setEnabled(valid)
        if valid and item:
            path = item.data(Qt.ItemDataRole.UserRole)
            self.info.setText(path.name + "    " + item.toolTip().partition(chr(10))[2])
        else:
            self.info.setText("No matching shots")

    def reveal_image(self):
        item = self.grid.currentItem()
        if item:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(item.data(Qt.ItemDataRole.UserRole).parent))
            )

    def open_editor(self):
        from .editor import Editor

        paths = [path for path, item in self.by_path.items() if not item.isHidden()]
        item = self.grid.currentItem()
        if not item or item.isHidden():
            return
        try:
            dialog = Editor(paths, paths.index(item.data(Qt.ItemDataRole.UserRole)), self.cfg, self)
            dialog.exec()
            if dialog.exported:
                self.reload()
            else:
                self.grid.setCurrentItem(self.by_path[paths[dialog.index]])
                for path in dialog.changed:
                    if path in self.by_path:
                        self.waiting.append(path)
                self.schedule()
            dialog.deleteLater()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Cannot open photo", str(error))
