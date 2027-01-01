"""Browse existing outputs independently of the simulator and current session."""

import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from .controls import Dropdown, glyph, text_style
from .develop import Edit, History, read_rgb, recipe_path, render
from .dialogs import button
from .domain import aircraft, altitude, coordinates
from .export import read_aircraft
from .filmstrip import THUMBNAIL_SIZE, ContactSheet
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


@dataclass(frozen=True)
class Location:
    place: str = ""
    position: tuple[float, float] | None = None
    metres: float | None = None

    tail: str = ""
    flight: str = ""

    @property
    def identity(self):
        return aircraft(self.tail, self.flight) if self.tail or self.flight else ""

    def display(self, feet: bool, *, compact=False):
        if self.position is None:
            return ""
        coords = coordinates(*self.position, compact=compact)
        if self.metres is None:
            return coords
        gap = " · " if compact else "   ·   "
        return coords + gap + altitude(self.metres, feet)


def _altitude(exif, gps):
    try:
        value = float(gps[6])
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    # GeoShottr 1.x wrote raw SimConnect feet with these camera tags and
    # exactly five GPS fields. Never infer units from altitude alone.
    if (
        set(gps) == {1, 2, 3, 4, 6}
        and exif.get(271) == "Microsoft Flight Simulator"
        and exif.get(272) == "iPhone 19 Pro Max"
    ):
        return value * 0.3048
    ref = gps.get(5, 0)
    if ref in (1, b"\x01"):
        return -value
    return value if ref in (0, b"\x00") else None


def description(path):
    with Image.open(path) as im:
        size = f"{im.width} × {im.height}"
        exif = im.getexif()
        gps = exif.get_ifd(34853)
        tail, flight = read_aircraft(exif)
    try:

        def degrees(tag, refs):
            v, m, s = map(float, gps[tag])
            ref = gps[tag - 1]
            if ref not in refs or v < 0 or not (0 <= m < 60 and 0 <= s <= 60):
                raise ValueError
            return (v + m / 60 + s / 3600) * (-1 if ref == refs[1] else 1)

        lat, lon = degrees(2, ("N", "S")), degrees(4, ("E", "W"))
        if not (abs(lat) <= 90 and abs(lon) <= 180):
            raise ValueError
    except (ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError):
        return size, Location(tail=tail, flight=flight)
    return size, Location(lookup(lat, lon), (lat, lon), _altitude(exif, gps), tail, flight)


def load_tile(path):
    badge = ""
    im = None
    if recipe_path(path).is_file():
        h = History(path)
        if h.unavailable:
            badge = "Offline"
        elif h.dirty or h.current != Edit() or h.original != h.photo:
            badge = "Version" if h.original != h.photo else "Edited"
            if h.dirty:
                badge = "Draft"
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
        self.resize(1150, 794)
        self.setMinimumSize(730, 480)
        self.pool = ThreadPoolExecutor(2, thread_name_prefix="gallery")
        self.epoch = 0
        self.closed = False
        self.by_path: dict[Path, QListWidgetItem] = {}
        self.waiting: list[Path] = []
        self.active = 0
        self.extra: list[Path] = []
        self.content = layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(12)
        self.header = QGridLayout()
        self.header.setColumnStretch(1, 1)
        self.header.setHorizontalSpacing(12)
        layout.addLayout(self.header)
        self.title_bar = title = QHBoxLayout()
        self.back = button("Back to GeoShottr", self.reject)
        self.back.setIcon(QIcon(glyph("back")))
        self.back.setToolTip("Return to the main window (Esc)")
        title.addWidget(self.back)
        title.addSpacing(8)
        heading = QLabel("Gallery")
        text_style(heading, "title")
        title.addWidget(heading)
        self.count = QLabel()
        text_style(self.count, "count")
        title.addWidget(self.count)
        self.header.addLayout(title, 0, 0)
        self.filters = QWidget()
        filters = QHBoxLayout(self.filters)
        filters.setContentsMargins(0, 0, 0, 0)
        self.header.addWidget(self.filters, 0, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search photos")
        self.search.setToolTip("Search by place, folder, filename, tail or flight number")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(174)
        self.search.setFocus()
        self.search.textChanged.connect(self.filter)
        filters.addWidget(self.search, 1)
        self.folder = Dropdown()
        self.folder.setMaximumWidth(190)
        self.folder.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.folder.setMinimumContentsLength(5)
        self.folder.addItem("All folders", None)
        for path in cfg.gallery_paths():
            if path.is_dir() or str(path) == cfg.dest:
                self.add_root(path)
        self.folder.currentIndexChanged.connect(self.reload)
        filters.addWidget(self.folder)
        filters.addWidget(button("Browse…", self.browse))
        filters.addWidget(button("Refresh", self.reload))
        self.reveal = button("Open folder", self.reveal_image)
        self.develop = button("Edit photo", self.open_editor, True)
        self.actions_bar = actions = QHBoxLayout()
        self.group = button("Group Flight", self.group_flight)
        actions.addWidget(self.group)
        actions.addWidget(self.reveal)
        actions.addWidget(self.develop)
        self.header.addLayout(actions, 0, 2)
        self.body = QStackedLayout()
        layout.addLayout(self.body, 1)
        self.grid = ContactSheet()
        self.grid.setObjectName("gallery")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(480, 270))
        self.grid.setWordWrap(False)
        self.grid.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.grid.itemActivated.connect(self.open_viewer)
        self.grid.currentItemChanged.connect(self.selection)
        self.body.addWidget(self.grid)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_style(self.empty, "muted")
        self.body.addWidget(self.empty)
        # Return belongs to the grid. QDialog would otherwise activate Browse
        # as the implicit default when the viewer returns to the selection.
        for control in self.findChildren(QPushButton):
            control.setAutoDefault(False)
        self.result_ready.connect(self.loaded)
        self.finished.connect(self.shutdown)
        self.reload()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_header()

    def arrange_header(self):
        # Keep the actions on the top row. Only the filters move on narrow windows.
        header = self.header
        sides = self.title_bar.minimumSize().width() + self.actions_bar.minimumSize().width()
        needed = sides + self.filters.minimumSizeHint().width() + 2 * header.horizontalSpacing()
        narrow = self.width() - self.content.contentsMargins().left() * 2 < needed
        if narrow != (header.itemAtPosition(1, 0) is not None):
            header.removeWidget(self.filters)
            if narrow:
                header.addWidget(self.filters, 1, 0, 1, 3)
            else:
                header.addWidget(self.filters, 0, 1)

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

    def reload(self, *, select=None):
        self.epoch += 1
        self.restore_path = select
        self.by_path.clear()
        self.grid.clear()
        self.active = 0
        self.waiting.clear()
        self.empty.setText("Looking for screenshots…")
        self.body.setCurrentWidget(self.empty)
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
                item.setData(Qt.ItemDataRole.UserRole, file)
                item.setData(Qt.ItemDataRole.UserRole + 1, date)
                item.setToolTip(str(file))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.grid.addItem(item)
                self.by_path[file] = item
            self.waiting = list(reversed(self.by_path))
            self.filter()
        else:
            self.active -= 1
            item = self.by_path[path]
            if result:
                image, size, location, edited = result
                thumb = QPixmap.fromImage(image).scaled(
                    THUMBNAIL_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                icon = QIcon(thumb)
                icon.addPixmap(thumb, QIcon.Mode.Selected)
                item.setIcon(icon)
                title = location.place or path.stem
                date = item.data(Qt.ItemDataRole.UserRole + 1)
                position = location.display(self.cfg.feet)
                short = location.display(self.cfg.feet, compact=True) or "No GPS"
                caption = "   ·   ".join(filter(None, (location.tail, location.flight, date, edited)))
                item.setText(f"{title}\n{short}\n{caption}")
                detail = "   ·   ".join(filter(None, (location.place, position or "No GPS")))
                item.setToolTip(f"{path}\n{size}\n{detail}\n{location.identity}".strip())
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
            hide = bool(
                text and text not in (file.parent.name + " " + file.name + " " + item.text()).casefold()
            )
            item.setHidden(hide)
            if not hide:
                visible.append(item)
        self.count.setText(f"{len(visible)} photos")
        self.arrange_header()
        if not visible:
            self.empty.setText(
                "No matching shots"
                if text
                else "No images yet. Choose Browse to open a screenshot folder."
            )
        self.body.setCurrentWidget(self.grid if visible else self.empty)
        preferred = self.by_path.get(self.restore_path)
        if preferred is not None and not preferred.isHidden():
            self.select_photo(self.restore_path)
            self.restore_path = None
        elif visible and self.grid.currentItem() not in visible:
            self.grid.setCurrentItem(visible[0])
        self.selection()

    def selection(self):
        item = self.grid.currentItem()
        valid = item is not None and not item.isHidden()
        self.group.setEnabled(valid)
        self.reveal.setEnabled(valid)
        self.develop.setEnabled(valid)

    def group_flight(self):
        from .flight_ui import Flights

        items = []
        for file, item in self.by_path.items():
            if not item.isHidden():
                try:
                    items.append((file, file.stat().st_mtime))
                except OSError:
                    continue
        parent = self.parentWidget()
        book = getattr(getattr(parent, "engine", None), "flights", None)
        dialog = Flights(self.cfg, book, self, items=items)
        selected = self.grid.currentItem()
        if selected:
            photo = str(selected.data(Qt.ItemDataRole.UserRole))
            for i, leg in enumerate(dialog.legs):
                if photo in leg.files:
                    dialog.session.setCurrentIndex(i)
                    break
        if dialog.exec() and dialog.output:
            self.add_root(dialog.output)
            self.folder.setCurrentIndex(self.folder.count() - 1)
            self.search.clear()
        dialog.deleteLater()

    def reveal_image(self):
        item = self.grid.currentItem()
        if item:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(item.data(Qt.ItemDataRole.UserRole).parent))
            )

    def select_photo(self, path):
        item = self.by_path.get(path)
        if item is not None and not item.isHidden():
            self.grid.setCurrentItem(item)
            self.grid.scrollToItem(item)
            self.grid.setFocus()

    def open_viewer(self, item):
        from .viewer import Viewer

        if item.isHidden():
            return
        paths = [path for path, item in self.by_path.items() if not item.isHidden()]
        viewer = Viewer(
            paths, paths.index(item.data(Qt.ItemDataRole.UserRole)), self, feet=self.cfg.feet
        )
        edit = viewer.exec()
        index = viewer.index
        viewer.deleteLater()
        self.select_photo(paths[index])
        if edit:
            self.edit_photo(paths, index)

    def open_editor(self):
        item = self.grid.currentItem()
        if not item or item.isHidden():
            return
        paths = [path for path, item in self.by_path.items() if not item.isHidden()]
        self.edit_photo(paths, paths.index(item.data(Qt.ItemDataRole.UserRole)))

    def edit_photo(self, paths, index):
        from .editor import Editor

        try:
            dialog = Editor(paths, index, self.cfg, self)
            dialog.exec()
            if dialog.exported:
                self.reload(select=paths[dialog.index])
            else:
                self.select_photo(paths[dialog.index])
                for path in dialog.changed:
                    if path in self.by_path:
                        self.waiting.append(path)
                self.schedule()
            dialog.deleteLater()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Cannot open photo", str(error))
