import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from pathlib import Path
from typing import cast

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import DISPLAY_VERSION as VERSION
from . import ROOT, addons, config, startup
from .build_info import BUILD_ID, REPOSITORY
from .captions import DEFAULT_CAPTION, FIELDS, validate_caption
from .controls import Dropdown, Keycaps, glyph, text_style
from .domain import Fix
from .export import filename
from .folderguide import FolderGuide
from .photo_metadata import caption
from .photo_preview import PhotoPreviews, sample_photo
from .simulators import FAMILIES, SHORT, TITLES, matches, supported
from .updates import Updater


def button(text, slot, primary=False):
    b = QPushButton(text)
    if primary:
        text_style(b, "primary")
    b.clicked.connect(slot)
    return b


def combo(options, key):
    box = Dropdown()
    for value, text in options.items():
        box.addItem(text, value)
    box.setCurrentIndex(box.findData(key))
    return box


def check(name, value):
    box = QCheckBox(name)
    box.setChecked(value)
    return box


def row(*widgets):
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        layout.addWidget(w)
    return widget


def shortcut_field(edit: QKeySequenceEdit, name: str, *, recording=False):
    """Show keycaps at rest and let Qt record a single native chord on activation."""
    edit.setAccessibleName(name)
    edit.setMaximumSequenceLength(1)
    stack = QStackedWidget()
    face = QPushButton()
    face.setAutoDefault(False)
    face.setFixedHeight(42)
    face.setToolTip("Click to record a shortcut")
    layout = QHBoxLayout(face)
    layout.setContentsMargins(9, 3, 9, 3)
    caps = Keycaps()
    layout.addWidget(caps)
    stack.addWidget(face)
    stack.addWidget(edit)
    stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def preview():
        caps.set_sequence(edit.keySequence())
        caps.setVisible(bool(caps.keys))
        face.setText("" if caps.keys else "Record shortcut")
        face.setAccessibleName(f"{name} · {caps.accessibleName() or 'Record shortcut'}")

    def record():
        stack.setCurrentWidget(edit)
        edit.setFocus()

    face.clicked.connect(record)
    edit.keySequenceChanged.connect(preview)
    edit.editingFinished.connect(lambda: stack.setCurrentWidget(face))
    preview()
    if recording:
        record()
    return stack


class ShortcutDialog(QDialog):
    """Record the shortcut shown on the dashboard without editing unrelated settings."""

    def __init__(self, parent, targets):
        super().__init__(parent)
        self.cfg = deepcopy(parent.cfg)
        self.offline = parent.offline
        msfs = "msfs" in targets
        self.setWindowTitle("Change capture shortcut" if msfs else "Change displayed shortcut")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        hint = QLabel(
            "Press Ctrl, Alt or Shift with a letter, digit or F1–F11. "
            "The shortcut works during a flight with the simulator in front."
            if msfs
            else "Set the shortcut in X-Plane → Settings → Keyboard first. "
            "Record the same keys here to display them on the dashboard."
        )
        hint.setFixedWidth(360)
        hint.setWordWrap(True)
        text_style(hint, "muted")
        layout.addWidget(hint)
        self.recorders: dict[str, QKeySequenceEdit] = {}
        for target in targets:
            name = FAMILIES["msfs"] if msfs else TITLES[target]
            value = self.cfg.shortcut if msfs else self.cfg.xp_shortcuts.get(target, "")
            title = QLabel(name)
            text_style(title, "section")
            layout.addWidget(title)
            edit = QKeySequenceEdit(QKeySequence.fromString(value))
            edit.installEventFilter(self)
            self.recorders[target] = edit
            field = shortcut_field(edit, name + " shortcut", recording=len(self.recorders) == 1)
            field.setFixedHeight(42)
            clear = button("Clear", edit.clear)
            clear.setAutoDefault(False)
            layout.addWidget(row(field, clear))
        self.error = QLabel()
        self.error.setFixedWidth(360)
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.hide()
        for recorder in self.recorders.values():
            recorder.keySequenceChanged.connect(self.error.hide)
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = button("Cancel", self.reject)
        cancel.setAutoDefault(False)
        actions.addWidget(cancel)
        save = button("Save", self.accept, primary=True)
        save.setDefault(True)
        actions.addWidget(save)
        layout.addLayout(actions)
        self.recorders[targets[0]].setFocus()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.reject()
            return True
        return super().eventFilter(obj, event)

    def accept(self):
        for target, edit in self.recorders.items():
            keys = edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
            if target == "msfs":
                self.cfg.shortcut = keys
            elif keys:
                self.cfg.xp_shortcuts[target] = keys
            else:
                self.cfg.xp_shortcuts.pop(target, None)
        try:
            if self.offline:
                self.cfg.validate()
            else:
                self.cfg.save()
        except (OSError, ValueError) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        super().accept()


def sim_options(cfg):
    enabled = [k for k in supported() if k in cfg.enabled]
    if not enabled:
        return {"auto": "No simulators enabled"}
    if len(enabled) == 1:
        return {cfg.sim: TITLES[enabled[0]]}
    return {
        "auto": "All enabled simulators",
        **{k: TITLES[k] for k in enabled},
        **({cfg.sim: f"Any {FAMILIES[cfg.sim]}"} if cfg.sim in FAMILIES else {}),
    }


def folder_options():
    return {
        "auto": "Any enabled simulator",
        **{k: SHORT[k] for k in supported()},
        **{
            k: f"Any {name} edition"
            for k, name in FAMILIES.items()
            if any(matches(k, s) for s in supported())
        },
    }


def tray_label():
    if sys.platform == "darwin":
        return "menu bar"
    return "system tray" if sys.platform == "win32" else "desktop panel"


def browse_install(parent, sim):
    guide = FolderGuide(sim, parent)
    item = guide.item if guide.exec() else None
    guide.deleteLater()
    return item


MODES = {"png": "Lossless PNG", "both": "PNG + JPEG for Apple Photos", "jpeg": "JPEG only · SDR"}


class AddonPath(QLabel):
    """Elide the middle without losing the drive, the destination or the full path."""

    def __init__(self, path):
        super().__init__()
        text_style(self, "muted")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setToolTip(path)
        self.setAccessibleName(path)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        metrics = self.fontMetrics()
        path = Path(self.toolTip())
        text = str(path)
        if metrics.horizontalAdvance(text) > self.width():
            # Prefer intact folder names on both sides of the ellipsis.
            for start in range(max(2, len(path.parts) - 4), len(path.parts) - 1):
                text = str(Path(path.anchor, "…", *path.parts[start:]))
                if metrics.horizontalAdvance(text) <= self.width():
                    break
        self.setText(metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, self.width()))


def toolbar_path(item, indent=0):
    path = str(item.target)
    directory = QHBoxLayout()
    directory.setContentsMargins(indent, 0, 0, 0)
    directory.addWidget(AddonPath(path), 1)
    copy = button("", lambda: QApplication.clipboard().setText(path))
    copy.setObjectName("copyPath")
    copy.setIcon(QIcon(glyph("copy")))
    copy.setToolTip("Copy full path")
    copy.setAccessibleName(f"Copy full path for {TITLES[item.kind]}")
    directory.addWidget(copy)
    return directory


def toolbar_info(item, version):
    source = "Microsoft Store" if item.edition == "Store" else item.edition
    component = "Plugin" if item.xp else "Toolbar"
    info = QLabel(f"{source}  ·  {component} {version or ''}".strip())
    info.setTextFormat(Qt.TextFormat.PlainText)
    text_style(info, "muted")
    return info


class ToolbarConfirmation(QDialog):
    def __init__(self, parent, selection, action):
        super().__init__(parent)
        self.setWindowTitle("GeoShottr · Toolbar")
        remove = action == "Remove"
        components = {"plugin" if item.xp else "toolbar" for item in selection}
        noun = next(iter(components)) if len(components) == 1 else "component"
        if len(selection) > 1:
            noun = f"{len(selection)} {noun}s"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)
        title = QLabel(f"{action} {noun}?")
        text_style(title, "title")
        layout.addWidget(title)
        message = QLabel(
            "Only managed files will be removed. Your screenshots and edits stay in place."
            if remove
            else "Close the simulator first. Changes take effect the next time it starts."
        )
        message.setWordWrap(True)
        text_style(message, "muted")
        layout.addWidget(message)
        targets = QWidget()
        cards = QVBoxLayout(targets)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(8)
        for item in selection:
            card = QWidget()
            card.setObjectName("simRow")
            content = QVBoxLayout(card)
            content.setContentsMargins(14, 12, 12, 8)
            content.setSpacing(4)
            name = QLabel(TITLES[item.kind])
            text_style(name, "section")
            content.addWidget(name)
            version = item.installed
            if not remove:
                version = (
                    f"{version} → {addons.VERSION}"
                    if version and version != addons.VERSION
                    else addons.VERSION
                )
            content.addWidget(toolbar_info(item, version))
            content.addLayout(toolbar_path(item))
            cards.addWidget(card)
        scroll = QScrollArea()
        scroll.setObjectName("addons")
        scroll.setWidgetResizable(True)
        scroll.setWidget(targets)
        scroll.setFixedHeight(min(244, targets.sizeHint().height() + 2))
        layout.addWidget(scroll)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = button("Cancel", self.reject)
        cancel.setDefault(True)
        cancel.setFocus()
        actions.addWidget(cancel)
        self.confirm = button(action, self.accept, not remove)
        self.confirm.setAutoDefault(False)
        if remove:
            self.confirm.setObjectName("remove")
        actions.addWidget(self.confirm)
        layout.addLayout(actions)
        self.setMinimumWidth(456)
        self.resize(520, self.minimumSizeHint().height())


class ToolbarPanel(QWidget):
    changed = Signal(object)
    finished = Signal()

    def __init__(self, parent=None, *, uninstall=False, standalone=False, connection=None):
        super().__init__(parent)
        self.uninstall = uninstall
        self.standalone = standalone
        self.loaded = False
        self.extra = []
        self.options = []
        self.states = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(14)
        header = QHBoxLayout()
        heading = QLabel("Remove toolbar and plugins" if uninstall else "In-flight toolbar")
        text_style(heading, "title")
        header.addWidget(heading)
        header.addStretch()
        refresh = button("Check again", self.update_list)
        refresh.setIcon(QIcon(glyph("refresh")))
        header.addWidget(refresh)
        layout.addLayout(header)
        message = QLabel(
            "Select the installations to remove. Your screenshots and preferences will stay in place."
            if uninstall
            else "Close the simulator before making changes. Confirmed changes apply immediately."
        )
        text_style(message, "muted")
        message.setWordWrap(True)
        layout.addWidget(message)
        if connection is not None:
            layout.addWidget(connection)
        self.list = QScrollArea()
        self.list.setObjectName("addons")
        self.list.setWidgetResizable(True)
        self.list.setMinimumHeight(68)
        layout.addWidget(self.list, 1)
        if not uninstall:
            self.manual = combo(
                {k: TITLES[k] for k in ("msfs2024", "msfs2020", "xp12", "xp11") if k in supported()},
                "msfs2024" if sys.platform == "win32" else "xp12",
            )
            self.manual.setAccessibleName("Simulator to add manually")
            manual = QHBoxLayout()
            manual.addWidget(QLabel("Add manually"))
            manual.addStretch()
            manual.addWidget(self.manual)
            browse = button("Browse for folder…", self.browse)
            browse.setIcon(QIcon(glyph("folder")))
            manual.addWidget(browse)
            layout.addLayout(manual)
        actions = QHBoxLayout()
        self.remove = None
        if not standalone and not uninstall:
            self.remove = button("Remove selected…", lambda: self.apply(True))
            self.remove.setObjectName("remove")
            actions.addWidget(self.remove)
        actions.addStretch()
        if standalone:
            actions.addWidget(button("Keep installed" if uninstall else "Desktop only", parent.reject))
        self.primary = button(
            "Remove selected…" if uninstall else "Install or repair…",
            lambda: self.apply(uninstall),
            True,
        )
        if uninstall:
            self.primary.setObjectName("remove")
        actions.addWidget(self.primary)
        layout.addLayout(actions)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        text_style(self.feedback, "muted")
        self.feedback.hide()
        layout.addWidget(self.feedback)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.loaded:
            self.update_list()

    def update_actions(self):
        states = {self.states[item] for cb, item in self.options if cb.isEnabled() and cb.isChecked()}
        if self.remove is not None:
            self.remove.setEnabled(bool(states - {"absent"}))
        self.primary.setEnabled(bool(states))
        if not self.uninstall:
            action = "Install or repair"
            if states == {"absent"}:
                action = "Install"
            elif states == {"verified"}:
                action = "Reinstall"
            elif states == {"update"}:
                action = "Update"
            elif states and states <= {"verified", "repair"}:
                action = "Repair"
            self.install_action = action
            self.primary.setText(action + "…")

    def simulator_row(self, item, version, selected):
        result = addons.inspect_install(item)
        self.states[item] = result.state
        card = QWidget()
        card.setObjectName("simRow")
        content = QVBoxLayout(card)
        content.setContentsMargins(12, 10, 10, 8)
        content.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(11)
        cb = check(TITLES[item.kind], result.selectable and selected)
        text_style(cb, "simName")
        cb.setEnabled(result.selectable)
        cb.setAccessibleDescription(f"{item.edition}. {result.message}. {item.target}")
        cb.toggled.connect(self.update_actions)
        self.options.append((cb, item))
        top.addWidget(cb)
        top.addStretch()
        state = QLabel(
            {
                "verified": "Files verified",
                "unavailable": "Folder unavailable",
                "absent": "Not installed",
                "repair": "Repair needed",
                "manual": "Installed manually",
                "update": "Update available",
                "review": "Check files",
            }[result.state]
        )
        text_style(state, "addonState")
        state.setProperty("state", result.state)
        state.setToolTip(result.message)
        top.addWidget(state)
        content.addLayout(top)
        info = toolbar_info(item, version)
        info.setIndent(25)
        content.addWidget(info)
        if result.state == "review":
            detail = QLabel(result.message)
            detail.setTextFormat(Qt.TextFormat.PlainText)
            detail.setWordWrap(True)
            content.addWidget(detail)
        content.addLayout(toolbar_path(item, 25))
        return card

    def update_list(self):
        self.loaded = True
        self.feedback.hide()
        selected = {(i.kind, i.target): cb.isChecked() for cb, i in self.options}
        self.options = []
        self.states.clear()
        wrap = QWidget()
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        targets = {(i.kind, i.target.resolve()): i for i in addons.discover() + self.extra}
        for item in targets.values():
            installed = item.installed
            if self.uninstall and not installed:
                continue
            col.addWidget(
                self.simulator_row(
                    item, installed, selected.get((item.kind, item.target), bool(installed))
                )
            )
        if not self.options:
            empty = QLabel(
                "No managed installations found."
                if self.uninstall
                else "No simulators found. Choose a simulator and browse for its folder below."
            )
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setMinimumHeight(84)
            empty.setObjectName("simRow")
            col.addWidget(empty)
        col.addStretch()
        self.list.setWidget(wrap)
        self.update_actions()
        if self.standalone:
            self.list.setMinimumHeight(min(252, wrap.sizeHint().height()))

    def browse(self):
        sim = self.manual.currentData()
        item = browse_install(self, sim)
        if not item:
            return
        self.extra.append(item)
        self.update_list()
        for cb, i in self.options:
            if i.kind == item.kind and i.target == item.target and cb.isEnabled():
                cb.setChecked(True)
                self.list.ensureWidgetVisible(cb)

    def apply(self, remove):
        selection = [
            i
            for cb, i in self.options
            if cb.isChecked() and cb.isEnabled() and (not remove or i.installed)
        ]
        if not selection:
            QMessageBox.information(self, "GeoShottr", "Select a valid installation first.")
            return
        if len({i.target.resolve() for i in selection}) != len(selection):
            QMessageBox.warning(
                self, "Shared folder", "Choose separate add-on folders for the two editions."
            )
            return
        review = ToolbarConfirmation(self, selection, "Remove" if remove else self.install_action)
        accepted = review.exec()
        review.deleteLater()
        if not accepted:
            return
        applied = []
        errors = []
        for item in selection:
            try:
                addons.apply(item, remove)
                applied.append((item, remove))
            except Exception as exc:
                errors.append(item.label + " · " + str(exc))
        self.update_list()
        if errors:
            QMessageBox.warning(self, "Some components were skipped", "\n".join(errors))
        if applied:
            self.feedback.setText("Changes applied. Restart the simulator to load them.")
            self.feedback.show()
            self.changed.emit(applied)
        if not errors:
            self.finished.emit()


class Setup(QDialog):
    """Standalone installer and uninstaller host for the same toolbar controls."""

    def __init__(self, parent=None, uninstall=False):
        super().__init__(parent)
        self.setWindowTitle("GeoShottr · Toolbar")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.toolbar = ToolbarPanel(self, uninstall=uninstall, standalone=True)
        layout.addWidget(self.toolbar)
        self.toolbar.update_list()
        self.toolbar.finished.connect(self.accept)
        self.resize(640, self.minimumSizeHint().height())


class AboutBanner(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("GeoShottr · cockpit at dusk over the Ohio Valley")
        self.image = QPixmap(str(ROOT / "images/hero.jpg"))
        self.setMinimumHeight(130)

    def paintEvent(self, event):
        if self.image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        area = QRectF(
            (self.width() - size.width()) / 2,
            (self.height() - size.height()) / 2,
            size.width(),
            size.height(),
        )
        shape = QPainterPath()
        shape.addRoundedRect(area, 12, 12)
        painter.setClipPath(shape)
        painter.drawPixmap(area, self.image, QRectF(self.image.rect()))
        painter.end()


class Tour(QDialog):
    """An explicit installation scan. Only Finish writes to the selected folders."""

    def __init__(self, cfg, parent=None, *, paused=False):
        super().__init__(parent)
        self.cfg = deepcopy(cfg)
        self.setWindowTitle("Set up GeoShottr")
        self.setObjectName("preferences")
        self.resize(708, self.height())
        self.platform = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
        self.options = {}
        self.addon_notes = {}
        self.results = []
        self.manual_items = []
        self.sources = {}
        self.extra_sources = []
        self.monitor_states = {}
        self.scanned = False
        self.job = None
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.finish_scan)
        self.finished.connect(self.stop_scan)
        layout = QVBoxLayout(self)
        self.tour_layout = layout
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)
        self.progress = QLabel()
        text_style(self.progress, "small")
        layout.addWidget(self.progress)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        intro = self.page(
            "Choose your simulators",
            "Scan this PC for Microsoft Flight Simulator 2020, Microsoft Flight Simulator 2024 and X-Plane 11 or 12."
            if sys.platform == "win32"
            else "Scan this Mac for X-Plane 11 and 12 in Applications, Steam and your X-Plane installation records."
            if sys.platform == "darwin"
            else "Scan for X-Plane 11 and 12 in your home folder, Steam libraries and X-Plane installation records.",
        )
        self.scan_button = button("Scan for simulators", self.scan, True)
        self.scan_button.setIcon(QIcon(glyph("refresh", "#132337")))
        self.manual = QPushButton("Add manually")
        self.manual.setObjectName("manualSim")
        self.manual.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        menu = QMenu(self.manual)
        for kind in supported():
            menu.addAction(TITLES[kind], partial(self.add_manual, kind))
        self.manual.setMenu(menu)
        intro.addWidget(row(self.scan_button, self.manual))
        self.summary = self.caption("Scanning starts only when you click Scan for simulators.")
        intro.addWidget(self.summary)
        self.results_view = QStackedWidget()
        self.banner = AboutBanner()
        self.results_view.addWidget(self.banner)
        self.sim_list = self.scroll_area()
        self.results_view.addWidget(self.sim_list)
        intro.addWidget(self.results_view, 1)
        self.choice_note = self.caption("You can run setup again from Settings → General.")
        intro.addWidget(self.choice_note)
        folders = self.page("Monitor screenshot folders", "")
        self.folder_heading = cast(QLabel, folders.itemAt(0).widget())
        self.explanation = cast(QLabel, folders.itemAt(1).widget())
        self.add_source = button("Add folder…", self.choose_source)
        self.monitor_header = row(QLabel("Folders to monitor"), self.add_source)
        cast(QHBoxLayout, self.monitor_header.layout()).setStretch(0, 1)
        folders.addWidget(self.monitor_header)
        self.source_list = self.scroll_area()
        folders.addWidget(self.source_list, 1)
        self.output_label = QLabel()
        folders.addWidget(self.output_label)
        self.destination = QLineEdit(cfg.dest or str(config.suggested_output()))
        self.destination.setAccessibleName("Output folder")
        folders.addWidget(row(self.destination, button("Browse…", self.choose_dest)))
        self.folder_status = self.caption("")
        self.exists_mark = QLabel()
        self.exists_mark.setPixmap(glyph("check", "#29b589", 20))
        self.exists_mark.setAccessibleName("Existing folder")
        self.destination.textChanged.connect(self.check_destination)
        self.check_destination()
        status_row = QHBoxLayout()
        status_row.addWidget(self.exists_mark)
        status_row.addWidget(self.folder_status, 1)
        status_row.addWidget(
            button("Use Pictures", lambda: self.destination.setText(str(config.suggested_output())))
        )
        folders.addLayout(status_row)
        from .flight_ui import MODES as FLIGHT_MODES

        self.grouping = combo(FLIGHT_MODES, cfg.grouping)
        self.flight_setup = button("SimBrief and tail number…", self.configure_flights)
        grouping = QHBoxLayout()
        grouping.setSpacing(12)
        grouping.addWidget(QLabel("Flight Folders"))
        grouping.addWidget(self.grouping)
        grouping.addStretch()
        grouping.addWidget(self.flight_setup)
        folders.addLayout(grouping)
        final = self.page(
            "Take your first shot",
            "Use your usual screenshot shortcut or the optional in-flight panel. Open Gallery to compare and edit shots. Your original files stay untouched.",
        )
        self.final_title = cast(QLabel, final.itemAt(0).widget())
        self.final_text = cast(QLabel, final.itemAt(1).widget())
        self.panels = (intro, folders, final)
        self.mode = combo(MODES, cfg.mode)
        self.feet = combo({True: "Feet", False: "Meters"}, cfg.feet)
        choices = QHBoxLayout()
        choices.setSpacing(12)
        choices.addWidget(QLabel("File format"))
        choices.addWidget(self.mode)
        choices.addSpacing(14)
        choices.addWidget(QLabel("Altitude"))
        choices.addWidget(self.feet)
        choices.addStretch()
        final.addLayout(choices)
        self.review = self.caption("")
        final.addWidget(self.review)
        self.access = self.caption("")
        final.addWidget(self.access)
        from .access import AccessGuide

        self.guide = AccessGuide()
        self.guide.paused = paused
        final.addWidget(self.guide, 1)
        final.addWidget(self.caption("Set fonts, colors and update preferences in Settings."))
        self.back = button("Back", self.previous_step)
        self.advance = button("Next", self.next_step, True)
        controls = QHBoxLayout()
        controls.addWidget(button("Cancel" if parent or cfg.tour_done else "Skip tour", self.reject))
        controls.addStretch()
        controls.addWidget(self.back)
        controls.addWidget(self.advance)
        layout.addLayout(controls)
        self.ensurePolished()
        self.show_step(0)

    def caption(self, content):
        label = QLabel(content)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        text_style(label, "muted")
        return label

    def page(self, title, description):
        screen = QWidget()
        panel = QVBoxLayout(screen)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(11)
        heading = QLabel(title)
        text_style(heading, "title")
        panel.addWidget(heading)
        panel.addWidget(self.caption(description))
        self.pages.addWidget(screen)
        return panel

    def scroll_area(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("addons")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return scroll

    def fit_step(self):
        """Measure only the visible page. Qt normally reserves the tallest page in a stack."""
        outer = self.tour_layout
        margins = outer.contentsMargins()
        width = self.width() - margins.left() - margins.right()
        step = self.pages.currentIndex()
        panel = self.panels[step]
        if step == 0 and self.results_view.currentWidget() is self.banner:
            image = self.banner.image
            height = round(width * image.height() / max(1, image.width()))
            self.results_view.setFixedHeight(max(self.banner.minimumHeight(), height))
        elif step in (0, 1):
            scroll = self.sim_list if step == 0 else self.source_list
            content = scroll.widget()
            if content:
                content.ensurePolished()
                height = content.heightForWidth(width)
                if height < 0:
                    height = content.sizeHint().height()
                # About four simulator cards or six folders fit before scrolling.
                limit = 330 if step == 0 else 240
                scroll.setFixedHeight(min(height + 2 * scroll.frameWidth(), limit))
                if step == 0:
                    self.results_view.setFixedHeight(scroll.height())
        panel.invalidate()
        self.pages.setFixedHeight(panel.totalHeightForWidth(width))
        outer.invalidate()
        self.setFixedHeight(outer.totalHeightForWidth(self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.width() != event.oldSize().width():
            self.fit_step()

    def previous_step(self):
        if self.pages.currentIndex() == 1:
            self.monitor_states.update({p: box.isChecked() for p, (box, _) in self.sources.items()})
        self.show_step(self.pages.currentIndex() - 1)

    def show_step(self, n):
        self.pages.setCurrentIndex(n)
        self.progress.setText(f"GeoShottr for {self.platform}     /     Setup     {n + 1} of 3")
        self.back.setEnabled(n > 0)
        self.advance.setText("Finish" if n == 2 else "Next")
        self.advance.setEnabled(n > 0 or (self.job is None and (self.scanned or bool(self.options))))
        if n == 2:
            self.final_title.setText("Take your first shot" if self.selected() else "Open Gallery")
            self.final_text.setText(
                "Use your screenshot shortcut or the in-flight panel. Open Gallery to compare and edit shots. Your original files stay untouched."
                if self.selected_plugins()
                else "Use your screenshot shortcut during a flight. Open Gallery to compare and edit shots. Your original files stay untouched."
                if self.selected()
                else "Browse and edit existing screenshots. To start capturing flights, run the setup tour again from Settings → General."
            )
            available = QSystemTrayIcon.isSystemTrayAvailable()
            self.guide.status = (
                "Paused"
                if self.guide.paused
                else "Waiting for simulator"
                if self.selected()
                else "Gallery only"
            )
            self.guide.setVisible(available)
            if available:
                click = "Click" if sys.platform == "darwin" else "Right-click"
                hint = (
                    f"GeoShottr will be available in the {tray_label()}. "
                    f"{click} its icon and choose Open GeoShottr."
                )
            else:
                hint = "This desktop has no active tray. Use the app launcher to reopen GeoShottr."
            self.access.setText(hint)
        self.fit_step()

    def find_installs(self):
        saved = [addons.Install(k, Path(v), "Saved") for k, v in self.cfg.roots.items()]
        installs = {(i.kind, i.root.resolve()): i for i in saved + addons.discover()}
        return [
            (i, addons.inspect_install(i))
            for i in installs.values()
            if i.kind in supported() and (i.valid or i.detected)
        ]

    def scan(self):
        if self.job is not None:
            return
        self.scan_button.setEnabled(False)
        self.manual.setEnabled(False)
        self.advance.setEnabled(False)
        self.summary.setText("Scanning for installed simulators and checking add-ons…")
        pool = ThreadPoolExecutor(1, thread_name_prefix="simulator-scan")
        self.job = pool.submit(self.find_installs)
        pool.shutdown(wait=False)
        self.poll.start(60)

    def stop_scan(self):
        self.poll.stop()
        if self.job is not None:
            self.job.cancel()

    def finish_scan(self):
        if self.job is None or not self.job.done():
            return
        self.poll.stop()
        self.scan_button.setEnabled(True)
        self.scan_button.setText("Scan again")
        self.manual.setEnabled(True)
        job, self.job = self.job, None
        try:
            self.results = job.result()
        except Exception as error:
            self.summary.setText(f"Scan failed. Try again or add a folder manually. {error}")
            self.show_step(0)
            return
        self.scanned = True
        self.display_installs()

    def add_manual(self, kind):
        item = browse_install(self, kind)
        if item:
            self.manual_items.append((item, addons.inspect_install(item)))
            self.display_installs()

    def display_installs(self):
        previous = {
            (i.kind, i.root): (a.isChecked(), p.property("preference"))
            for i, (a, p, _) in self.options.items()
        }
        self.options.clear()
        self.addon_notes.clear()
        choices = {
            (i.kind, i.root.resolve()): (i, state) for i, state in self.results + self.manual_items
        }
        group = QWidget()
        col = QVBoxLayout(group)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        for item, state in choices.values():
            kind = item.kind
            card = QWidget()
            card.setObjectName("simRow")
            box = QVBoxLayout(card)
            box.setContentsMargins(12, 9, 12, 8)
            box.setSpacing(4)
            line = QHBoxLayout()
            selected = (
                kind in self.cfg.enabled
                and Path(self.cfg.roots.get(kind, str(item.root))).resolve() == item.root.resolve()
            )
            installed = state.state in ("verified", "manual")
            use = installed and (
                not self.cfg.tour_done or (self.cfg.panel and kind in self.cfg.plugins)
            )
            selected, use = previous.get((kind, item.root), (selected or item.edition == "Manual", use))
            enabled = check(TITLES[kind], selected)
            text_style(enabled, "simName")
            line.addWidget(enabled)
            line.addStretch()
            action = {
                "verified": "Use installed",
                "manual": "Use installed",
                "repair": "Repair",
                "update": "Update",
                "absent": "Install",
            }.get(state.state, "Check")
            component = "plugin" if item.xp else "toolbar"
            addon = check(f"{action} {component}", use and selected)
            addon.setProperty("preference", use)
            addon.setToolTip(f"{state.message}\n{item.target}")
            addon.setAccessibleName(f"{action} {component} for {SHORT[kind]}")
            line.addWidget(addon)
            box.addLayout(line)
            detail = QHBoxLayout()
            edition = "Microsoft Store" if item.edition == "Store" else item.edition
            detail.addWidget(self.caption(edition + "   ·"))
            detail.addWidget(AddonPath(str(item.root)), 1)
            box.addLayout(detail)
            note = self.caption("")
            self.addon_notes[item] = note
            box.addWidget(note)
            if state.state in ("review", "unavailable"):
                box.addWidget(
                    self.caption(
                        state.message
                        if state.state == "review"
                        else "Start the simulator once, then scan again to locate the add-on folder."
                    )
                )
            self.options[item] = (enabled, addon, state)
            enabled.toggled.connect(self.update_choices)
            addon.toggled.connect(partial(self.addon_toggled, addon))
            col.addWidget(card)
        col.addStretch()
        self.sim_list.setWidget(group)
        self.results_view.setCurrentIndex(1)
        self.results_view.setVisible(bool(choices))
        count = len(choices)
        self.summary.setText(
            f"{count} installation{'s' if count != 1 else ''} found. Select each simulator to enable. Add-ons are optional."
            if count
            else "No simulators found. Run your simulator once and scan again, or choose Add manually."
        )
        self.update_choices()
        self.show_step(0)

    def addon_toggled(self, addon, checked):
        addon.setProperty("preference", checked)
        self.update_choices()

    def update_choices(self):
        for item, (enabled, addon, state) in self.options.items():
            can_use = enabled.isChecked() and state.state in (
                "absent",
                "verified",
                "manual",
                "update",
                "repair",
            )
            addon.setEnabled(can_use)
            addon.blockSignals(True)
            addon.setChecked(can_use and bool(addon.property("preference")))
            addon.blockSignals(False)
            name = "Plugin" if item.xp else "Toolbar"
            note = self.addon_notes[item]
            message = ""
            if state.state in ("verified", "manual"):
                if addon.isChecked():
                    message = f"{name} installed. Uncheck to disconnect it and keep its files."
                elif enabled.isChecked():
                    message = (
                        f"{name} stays installed but disconnected. The simulator may still show it."
                    )
                else:
                    message = f"{name} installed. Enable the simulator to connect it."
            elif state.state in ("absent", "repair", "update") and enabled.isChecked():
                if addon.isChecked():
                    message = f"{addon.text()} when you click Finish."
                elif state.state == "absent":
                    message = f"{name} not installed. Leave unchecked for desktop capture only."
                else:
                    message = f"{name} stays disconnected. Existing files will be kept."
            note.setText(message)
            note.setVisible(bool(message))
            addon.setAccessibleDescription(message or state.message)
        selected = self.selected()
        self.choice_note.setText(
            "Close the selected simulators before Finish. Only checked add-ons will be installed or updated."
            if self.install_requests()
            else "Manage the in-flight toolbar and plugins later in Settings → Toolbar."
            if selected
            else "No simulator selected. You can continue with Gallery only."
        )
        self.fit_step()

    def selected(self):
        return [i for i, (enabled, _, _) in self.options.items() if enabled.isChecked()]

    def install_requests(self):
        return [
            i
            for i in self.selected()
            if self.options[i][1].isChecked()
            and self.options[i][2].state in ("absent", "repair", "update")
        ]

    def selected_plugins(self):
        return [
            i
            for i in self.selected()
            if self.options[i][1].isEnabled() and self.options[i][1].isChecked()
        ]

    def show_sources(self):
        active = [i.kind for i in self.selected()]
        plugins = self.selected_plugins()
        windows = [SHORT[k] for k in active if k.startswith("msfs")]
        toolbar = [i.simulator for i in plugins if not i.xp]
        text = "GeoShottr monitors these folders for new screenshots, then saves a copy with your aircraft’s location. Originals stay in place."
        direct = []
        if windows and self.cfg.shortcut and (self.cfg.direct or toolbar):
            direct.append(f"{' and '.join(windows)} shortcut")
        if toolbar:
            direct.append(
                "toolbar" if direct and toolbar == windows else f"{' and '.join(toolbar)} toolbar"
            )
        if direct:
            verb = "save" if len(direct) > 1 else "saves"
            text += f" The {' and '.join(direct)} {verb} directly to the output folder."
        if any(i.xp for i in plugins):
            text += (
                " The X-Plane plugin saves originals in Output. Tagged copies go to the folder below."
            )
        self.explanation.setText(
            text
            if active
            else "Gallery only. Choose where to save edited photos. Return to the first step to enable a simulator."
        )
        self.folder_heading.setText(
            "Monitor screenshot folders" if active else "Choose an output folder"
        )
        self.output_label.setText(
            "Save geotagged screenshots and Gallery exports in" if active else "Save Gallery exports in"
        )
        self.monitor_header.setVisible(bool(active))
        self.source_list.setVisible(bool(active))
        self.sources.clear()
        self.source_group = QWidget()
        self.source_box = QVBoxLayout(self.source_group)
        self.source_box.setContentsMargins(0, 0, 0, 0)
        self.source_box.setSpacing(5)
        self.source_box.addStretch()
        required = {(i.root / "Output").resolve() for i in self.selected_plugins() if i.xp}
        known = config.known_folders(self.selected())
        # Older profiles grouped both editions together. Keep their custom filters.
        owners = {Path(path).resolve(): kind for path, kind, _ in known}
        owners.update({(i.root / "Output").resolve(): i.kind for i in self.options if i.xp})
        for path, owner, pattern in self.cfg.folders + known + list(self.extra_sources):
            p = Path(path).resolve()
            if owner in FAMILIES and p in owners and matches(owner, owners[p]):
                owner = owners[p]
            if not any(matches(owner, k) for k in active):
                continue
            if p in self.sources:
                continue
            self.add_monitor(path, owner, pattern, required=p in required)
        self.source_list.setWidget(self.source_group)
        self.source_hint = self.caption("No folders selected. Use Add folder to monitor screenshots.")
        self.source_box.insertWidget(0, self.source_hint)
        self.source_hint.setVisible(not self.sources)

    def add_monitor(self, path, owner, pattern, required=False):
        p = Path(path).resolve()
        if p in self.sources:
            self.sources[p][0].setChecked(True)
            return
        card = QWidget()
        card.setObjectName("simRow")
        line = QHBoxLayout(card)
        line.setContentsMargins(11, 9, 12, 9)
        previous = self.cfg.tour_done and any(matches(owner, k) for k in self.cfg.roots)
        default = (
            not previous or any(Path(f[0]).resolve() == p for f in self.cfg.folders)
        ) and p.is_dir()
        choose = check("", required or self.monitor_states.get(p, default))
        choose.setAccessibleName("Monitor " + path)
        choose.setEnabled(not required)
        choose.setToolTip("Required by the X-Plane plugin" if required else "Monitor this folder")
        line.addWidget(choose)
        line.addWidget(AddonPath(path), 1)
        names = [SHORT[i.kind] for i in self.selected() if matches(owner, i.kind)]
        line.addWidget(self.caption(" · ".join(names) + (" · Plugin" if required else "")))
        self.sources[p] = (choose, [path, owner, pattern])
        self.source_box.insertWidget(self.source_box.count() - 1, card)

    def choose_source(self):
        folder = QFileDialog.getExistingDirectory(self, "Monitor screenshots in")
        if folder:
            values = [folder, "auto", "*"]
            self.extra_sources.append(values)
            self.monitor_states[Path(folder).resolve()] = True
            self.add_monitor(*values)
            self.source_hint.hide()
            self.fit_step()

    def choose_dest(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", self.destination.text())
        if folder:
            self.destination.setText(folder)

    def check_destination(self):
        folder = Path(self.destination.text().strip() or config.suggested_output())
        exists = folder.is_absolute() and folder.is_dir()
        self.exists_mark.setVisible(exists)
        if not folder.is_absolute():
            message = "Choose an absolute folder path."
        elif exists:
            message = "Folder already exists!"
        elif folder.exists():
            message = "This path is a file. Choose a folder."
        else:
            message = "GeoShottr creates the output folder when you finish setup."
        self.folder_status.setText(message)

    def configure_flights(self):
        from .flight_ui import FlightOptions

        dialog = QDialog(self)
        dialog.setWindowTitle("Flight Folders and SimBrief")
        dialog.resize(550, 410)
        layout = QVBoxLayout(dialog)
        options = FlightOptions(self.cfg)
        options.mode.setCurrentIndex(self.grouping.currentIndex())
        layout.addWidget(options)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec():
            options.apply(self.cfg)
            self.grouping.setCurrentIndex(options.mode.currentIndex())
        dialog.deleteLater()

    def configuration(self):
        cfg = deepcopy(self.cfg)
        cfg.remember_outputs(self.cfg)
        cfg.enabled = [i.kind for i in self.selected()]
        cfg.roots = {i.kind: str(i.root) for i in self.selected()}
        cfg.plugins = [i.kind for i in self.selected_plugins()]
        cfg.sim = "auto"
        if cfg.plugins:
            cfg.panel = True
        if any(k.startswith("msfs") for k in cfg.plugins):
            cfg.direct = True
        cfg.folders = []
        for path, (box, values) in self.sources.items():
            if box.isChecked():
                if not path.is_dir() and box.isEnabled():
                    raise ValueError(f"Select an existing folder to monitor.\n{path}")
                cfg.folders.append(values)
        cfg.dest = self.destination.text().strip() or str(config.suggested_output())
        cfg.grouping = self.grouping.currentData()
        cfg.mode = self.mode.currentData()
        cfg.feet = self.feet.currentData()
        cfg.tour_done = True
        return cfg.validate()

    def next_step(self):
        n = self.pages.currentIndex()
        if n == 0:
            if not self.advance.isEnabled():
                return
            items = self.selected()
            if len({i.kind for i in items}) != len(items):
                QMessageBox.warning(
                    self, "Select one installation", "Choose one installation per simulator version."
                )
                return
            if len({i.target.resolve() for i in self.selected_plugins()}) != len(
                self.selected_plugins()
            ):
                QMessageBox.warning(
                    self, "Shared folder", "Choose separate add-on folders for the two editions."
                )
                return
            self.show_sources()
            self.check_destination()
            self.show_step(1)
            return
        try:
            cfg = self.configuration()
            config.simbrief_account(cfg.pilot_id, cfg.simbrief_username)
            self.monitor_states.update({p: box.isChecked() for p, (box, _) in self.sources.items()})
            if n == 1:
                requested = ", ".join(i.simulator for i in self.install_requests())
                changes = []
                if requested:
                    changes.append("Install or update on Finish · " + requested)
                disconnected = [
                    i.simulator
                    for i, (_, addon, status) in self.options.items()
                    if status.state in ("verified", "manual", "repair", "update")
                    and not addon.isChecked()
                ]
                if disconnected:
                    changes.append("Keep installed and disconnected · " + ", ".join(disconnected))
                self.review.setText("\n".join(changes) or "No add-on files will change.")
                self.show_step(2)
                return
            prepare_output(cfg)
            for item in self.install_requests():
                state = addons.inspect_install(item)
                if state.state == "verified":
                    continue
                if not state.selectable or state.state not in ("absent", "repair", "update"):
                    raise ValueError(state.message)
                addons.apply(item)
            self.cfg = cfg
            self.accept()
        except Exception as error:
            QMessageBox.warning(self, "Check setup", str(error))


def prepare_output(cfg):
    cfg.validate()
    folder = Path(cfg.dest)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder):
        pass
    if sys.platform == "win32" and cfg.msfs2024_capture == "devmode" and cfg.allows("msfs2024"):
        config.native_inbox(cfg.native_folder).mkdir(parents=True, exist_ok=True)


class CaptureChoice(QRadioButton):
    """One keyboard-selectable option, including its explanation."""

    def __init__(self, name, description, default):
        super().__init__()
        self.setObjectName("captureChoice")
        self.setAccessibleName(name + (" (GeoShottr default)" if default else ""))
        self.setAccessibleDescription(description)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(34, 10, 10, 10)
        self.content.setSpacing(4)
        heading = QHBoxLayout()
        title = QLabel(name)
        text_style(title, "section")
        heading.addWidget(title)
        if default:
            badge = QLabel("GeoShottr default")
            text_style(badge, "count")
            heading.addWidget(badge)
        heading.addStretch()
        self.content.addLayout(heading)
        details = QLabel(description)
        text_style(details, "muted")
        details.setWordWrap(True)
        self.content.addWidget(details, 1, Qt.AlignmentFlag.AlignTop)
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def hitButton(self, pos):
        return self.rect().contains(pos)


class NativeOptions(QDialog):
    methods = {
        "window": ("Window", "One press at window resolution. Best for everyday shots and HDR."),
        "simconnect": (
            "Native · Current view",
            "One press for a simulator BMP.\nNo size or UI controls.",
        ),
        "devmode": ("Native · DevMode PNG", "Choose up to 8K or hide the UI.\nSave manually in MSFS."),
    }

    def __init__(self, parent, mode, size, folder):
        super().__init__(parent)
        self.setWindowTitle("Capture Type · Microsoft Flight Simulator 2024")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(11)
        options = QHBoxLayout()
        options.setSpacing(8)
        self.choices = {}
        for key, (name, description) in self.methods.items():
            choice = CaptureChoice(name, description, key == config.Settings.msfs2024_capture)
            options.addWidget(choice, 1)
            self.choices[key] = choice
        layout.addLayout(options)
        shortcut = parent.key.keySequence().toString()
        toolbar = parent.panel.isChecked() and "msfs2024" in parent.cfg.plugins
        if shortcut:
            self.trigger = f"Press {shortcut}" + (" or use the toolbar" if toolbar else "")
        else:
            self.trigger = (
                "Use the toolbar" if toolbar else "Set a shortcut in Settings → Capture and press it"
            )
        self.direct = parent.direct.isChecked()
        self.output = {
            "png": "one tagged PNG",
            "both": "two tagged files (PNG and JPEG)",
            "jpeg": "one tagged JPEG",
        }[parent.mode.currentData()]
        self.title = QLabel()
        text_style(self.title, "section")
        layout.addWidget(self.title)
        self.form = self.devmode_form(folder)
        layout.addLayout(self.form)
        self.instructions = QLabel()
        self.instructions.setWordWrap(True)
        self.instructions.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.instructions)
        layout.addStretch()
        layout.addLayout(self.capture_notes())
        actions = QHBoxLayout()
        save = QLabel("Click Apply, then Save in Settings.")
        text_style(save, "muted")
        actions.addWidget(save)
        actions.addStretch()
        actions.addWidget(button("Cancel", self.reject))
        actions.addWidget(button("Apply", self.accept, True))
        layout.addLayout(actions)
        # Size once for the longest DevMode instructions so changing modes won't move the dialog.
        self.choices["devmode"].setChecked(True)
        self.refresh()
        self.ensurePolished()
        margins = layout.contentsMargins()
        card = max(b.content.minimumSize().width() for b in self.choices.values())
        count = len(self.choices)
        width = max(
            774, margins.left() + margins.right() + card * count + options.spacing() * (count - 1)
        )
        self.setMinimumSize(width, layout.heightForWidth(width))
        self.resize(self.minimumSize())
        self.size_choice.setCurrentIndex(self.size_choice.findData(size))
        self.choices[mode].setChecked(True)
        self.refresh()
        for choice in self.choices.values():
            choice.clicked.connect(self.refresh)
        self.size_choice.currentIndexChanged.connect(self.refresh)

    def devmode_form(self, folder):
        self.size_choice = combo(
            {
                key: (f"{key.upper()} · {dims[0]} × {dims[1]}" if dims else "Original · any size")
                for key, dims in config.NATIVE_SIZES.items()
            },
            "original",
        )
        self.folder = QLineEdit(folder or str(config.native_inbox("")))
        self.folder.setAccessibleName("DevMode source folder")
        copy = button(
            "",
            lambda: QApplication.clipboard().setText(
                str(config.native_inbox(self.folder.text().strip()))
            ),
        )
        copy.setObjectName("copyPath")
        copy.setIcon(QIcon(glyph("copy")))
        copy.setToolTip("Copy the folder path to paste into the MSFS save dialog")
        copy.setAccessibleName("Copy DevMode folder path")
        self.size_choice.setAccessibleName("Required DevMode PNG size")
        form = QFormLayout()
        form.setVerticalSpacing(9)
        size_hint = QLabel("Choose the size in MSFS. GeoShottr checks it without upscaling.")
        size_hint.setWordWrap(True)
        text_style(size_hint, "muted")
        form.addRow("Required size", row(self.size_choice, size_hint))
        form.addRow("Save PNGs in", row(self.folder, copy, button("Browse…", self.browse)))
        return form

    def capture_notes(self):
        notes = QGridLayout()
        notes.setHorizontalSpacing(16)
        notes.setVerticalSpacing(7)
        self.files = QLabel()
        self.position = QLabel()
        self.hdr = QLabel()
        self.reshade = QLabel()
        restart = QLabel(
            "No simulator restart needed to switch modes. Restart MSFS after a toolbar install or update."
        )
        for i, (name, detail) in enumerate(
            (
                ("Files saved", self.files),
                ("GPS position", self.position),
                ("HDR", self.hdr),
                ("ReShade", self.reshade),
                ("Restart", restart),
            )
        ):
            detail.setWordWrap(True)
            text_style(detail, "muted")
            notes.addWidget(QLabel(name), i, 0, Qt.AlignmentFlag.AlignTop)
            notes.addWidget(detail, i, 1)
        notes.setColumnStretch(1, 1)
        return notes

    @property
    def method(self):
        return next(key for key, choice in self.choices.items() if choice.isChecked())

    def browse(self):
        path = QFileDialog.getExistingDirectory(
            self, "MSFS 2024 DevMode screenshots", self.folder.text()
        )
        if path:
            self.folder.setText(str(Path(path)))

    def refresh(self):
        mode = self.method
        for i in (0, 1):
            self.form.setRowVisible(i, mode == "devmode")
        if mode == "devmode":
            key = self.size_choice.currentData()
            size = "any size" if key == "original" else key.upper()
            self.title.setText("Set up a guided screenshot in Developer Mode")
            self.instructions.setText(
                "1. Enable Developer Mode in MSFS. Use a folder separate from output and monitored folders.\n"
                f"2. {self.trigger} to prepare a shot. You have 90 seconds to save it.\n"
                f"3. In Tools → Screenshot, choose {size} without UI for a clean shot. Save one new PNG in the folder above."
            )
            self.position.setText("GeoShottr uses the aircraft position when MSFS creates the PNG.")
        elif mode == "simconnect":
            self.title.setText("Let the simulator take the shot")
            self.instructions.setText(
                f"{self.trigger} during a flight. MSFS chooses the resolution. The simulator UI may appear.\n\n"
                "GeoShottr waits 12 seconds for one new BMP in Pictures or Documents\\Pictures. "
                "Avoid saving other BMPs there during that time.\n\n"
                "If MSFS produces no file, try Window or DevMode PNG. GeoShottr won’t switch modes on its own."
            )
            self.position.setText(
                "GeoShottr uses the aircraft position when it asks MSFS for the shot."
            )
        else:
            self.title.setText("Capture the simulator window as displayed")
            setup = (
                ""
                if self.direct
                else "Enable shortcut and toolbar capture in Settings → Capture first. "
            )
            self.instructions.setText(
                f"{setup}Keep MSFS in the foreground during a flight. {self.trigger}.\n\n"
                "GeoShottr uses the window’s output resolution. An 8K render displayed at 4K produces a 4K screenshot.\n\n"
                "Visible menus and overlays may appear. Choose DevMode PNG for 8K or to hide the simulator UI."
            )
            self.position.setText("GeoShottr matches the aircraft position to the captured frame.")
        if mode == "window":
            self.files.setText(f"GeoShottr saves {self.output} with no extra original.")
            self.hdr.setText(
                "Enable Windows HDR and choose PNG or PNG + JPEG in Settings → Capture. JPEG is always SDR."
            )
            effects = "Window capture may include ReShade."
        else:
            source = "PNG" if mode == "devmode" else "BMP"
            files = f"GeoShottr keeps the original {source} and saves {self.output}."
            if not self.direct:
                files += " Saving enables direct capture."
            self.files.setText(files)
            self.hdr.setText(
                "Native HDR is not guaranteed. For HDR, use Window with PNG and enable Windows HDR."
            )
            effects = "Native shots may omit ReShade."
        self.reshade.setText(
            effects + " To keep effects, use ReShade’s key and monitor its PNG folder."
        )


class CaptionEditor(QDialog):
    def __init__(self, parent, template, kind, places):
        super().__init__(parent)
        self.setWindowTitle("Customize flight caption")
        self.setObjectName("captionEditor")
        self.resize(740, 480)
        self.kind, self.places = kind, places
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(10)
        panes = QGridLayout()
        panes.setHorizontalSpacing(14)
        layout.addLayout(panes, 1)
        self.editor = QPlainTextEdit(template)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("No caption for this sample flight")
        for col, (title, pane) in enumerate(
            (("Your template", self.editor), ("Live preview · Sample flight", self.preview))
        ):
            label = QLabel(title)
            text_style(label, "section")
            pane.setAccessibleName(title)
            pane.setTabChangesFocus(True)
            panes.addWidget(label, 0, col)
            panes.addWidget(pane, 1, col)
            panes.setColumnStretch(col, 1)
        help_text = QLabel(
            "Type your own text or insert a detail at the cursor. "
            "If a detail is missing, GeoShottr skips its entire line."
        )
        help_text.setWordWrap(True)
        text_style(help_text, "muted")
        layout.addWidget(help_text)
        buttons = QGridLayout()
        buttons.setSpacing(6)
        for i, (key, (name, _)) in enumerate(FIELDS.items()):
            token = "{" + key + "}"
            add = button(name, partial(self.insert, token))
            add.setToolTip("Insert " + token)
            add.setAutoDefault(False)
            buttons.addWidget(add, i // 4, i % 4)
        layout.addLayout(buttons)
        self.status = QLabel()
        self.status.setWordWrap(True)
        text_style(self.status, "small")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.addWidget(button("Restore default", lambda: self.editor.setPlainText(DEFAULT_CAPTION)))
        actions.addStretch()
        actions.addWidget(button("Cancel", self.reject))
        self.apply = button("Apply", self.accept, True)
        actions.addWidget(self.apply)
        layout.addLayout(actions)
        self.editor.textChanged.connect(self.refresh)
        self.refresh()

    def insert(self, token):
        self.editor.insertPlainText(token)
        self.editor.setFocus()

    def refresh(self):
        template = self.editor.toPlainText()
        try:
            validate_caption(template)
        except ValueError as error:
            self.apply.setEnabled(False)
            self.status.setText(str(error))
            self.preview.clear()
            return
        self.apply.setEnabled(True)
        self.status.setText(
            f"{len(template)} / 512 characters   ·   {self.editor.blockCount()} / 12 lines"
            "      The photo stores the full template, including skipped lines."
        )
        self.preview.setPlainText(caption(sample_photo(self.kind, self.places, template)))


class Preferences(QDialog):
    switches = (
        "camera_make_enabled",
        "camera_model_enabled",
        "captions",
        "minimized",
        "tray",
        "notify",
        "sound",
        "panel",
        "polling",
        "private",
        "places",
        "replace",
        "feet",
        "direct",
    )

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("GeoShottr settings")
        self.setObjectName("preferences")
        self.resize(805, 540)
        self.cfg = deepcopy(settings)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.tabBar().setStyleSheet("QTabBar::tab { padding: 9px 10px; }")
        layout.addWidget(tabs)
        general = QWidget()
        tabs.addTab(general, "General")
        watch = QWidget()
        tabs.addTab(watch, "Folders")
        folders = QVBoxLayout(watch)
        folders.addWidget(
            QLabel(
                "Monitor new screenshots only. Each folder can have its own simulator and filename filter."
            )
        )
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Screenshot folder", "Simulator", "Filename filter"])
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 205)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        folders.addWidget(self.table)
        for p, s, f in settings.folders:
            self.add(p, s, f)
        folders.addWidget(
            row(
                button("Add folder…", self.add_folder),
                button("Remove", self.remove),
                button("Detect", self.detect),
                button("Import .env…", self.import_env),
            )
        )
        self.polling = check("Use polling for network or unreliable folders", settings.polling)
        folders.addWidget(self.polling)
        self.dest = QLineEdit(settings.dest or str(config.suggested_output()))
        self.dest.setPlaceholderText(str(config.suggested_output()))
        folders.addWidget(QLabel("Default output for geotagged screenshots and Gallery exports"))
        folders.addWidget(
            row(
                self.dest,
                button("Browse…", self.choose_dest),
                button("Use Pictures", lambda: self.dest.setText(str(config.suggested_output()))),
            )
        )
        capture = QWidget()
        tabs.addTab(capture, "Capture")
        form = QFormLayout(capture)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setVerticalSpacing(12)
        self.sim = combo(sim_options(settings), settings.sim)
        self.mode = combo(MODES, settings.mode)
        form.addRow("Simulator", self.sim)
        form.addRow("Format", self.mode)
        form.addRow(QLabel("For Apple Photos, sync the JPEG. Choose PNG + JPEG to keep both."))
        self.direct = check("", settings.direct)
        self.key = QKeySequenceEdit(QKeySequence.fromString(settings.shortcut), capture)
        if sys.platform == "win32":
            form.addRow(self.direct)
            form.addRow(
                QLabel("Window capture supports HDR PNG. For MSFS 2024 native shots, see Experimental.")
            )
            self.keys = row(
                shortcut_field(self.key, "Capture shortcut"),
                button("Clear", self.key.clear),
                button("Check", self.test_key),
            )
            self.update_capture_controls(settings)
            form.addRow("Capture shortcut", self.keys)
        else:
            self.key.hide()
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.port)
        form.addRow("X-Plane UDP port", self.port)
        self.xp_keys: dict[str, QKeySequenceEdit] = {}
        for kind in ("xp11", "xp12"):
            if kind not in settings.enabled:
                continue
            recorder = QKeySequenceEdit(QKeySequence.fromString(settings.xp_shortcuts.get(kind, "")))
            self.xp_keys[kind] = recorder
            name = TITLES[kind] + " keys"
            form.addRow(name, row(shortcut_field(recorder, name), button("Clear", recorder.clear)))
        if self.xp_keys:
            help_text = QLabel(
                "Set the shortcut in X-Plane → Settings → Keyboard. Record the same keys here "
                "to show them on the dashboard. This does not change X-Plane’s bindings."
            )
            help_text.setWordWrap(True)
            text_style(help_text, "muted")
            form.addRow(help_text)
        self.toolbar_changed = False
        self.panel = check("Connect to installed toolbars and plugins", settings.panel)
        self.toolbar = ToolbarPanel(connection=self.panel)
        self.toolbar.changed.connect(self.toolbar_applied)
        tabs.addTab(self.toolbar, "Toolbar")
        output = QWidget()
        tabs.addTab(output, "Metadata")
        meta = QFormLayout(output)
        meta.setVerticalSpacing(14)
        self.template = QLineEdit(settings.template)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.template.textChanged.connect(self.preview_name)
        self.sim.currentIndexChanged.connect(self.preview_name)
        self.preview_name()
        meta.addRow("Filename", self.template)
        meta.addRow(QLabel("Use {name}, {sim}, {date} or {time}. Times use UTC."))
        meta.addRow("Preview", self.preview)
        self.feet = check("Display altitude in feet (EXIF always uses meters)", settings.feet)
        self.private = check("Remove Game DVR text fields from PNG copies", settings.private)
        self.replace = check("Replace existing GPS in new copies", settings.replace)
        self.places = check("Add an offline place name to the copy (approximate)", settings.places)
        for widget in (self.feet, self.places, self.private, self.replace):
            meta.addRow(widget)
        meta.addRow(QLabel("Anyone with a tagged copy can read the simulated aircraft position."))
        form = QFormLayout(general)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setVerticalSpacing(7)
        self.theme = combo(
            {i: i for i in ("System", "Light", "Dark", "Graphite", "Nordic", "Dusk", "Sand")},
            settings.theme,
        )
        names = [
            "Zalando Sans",
            *[f for f in QFontDatabase.families() if f != "Zalando Sans" and not f.startswith("@")],
        ]
        self.family = combo(
            {i: i for i in names}, settings.font if settings.font in names else "Zalando Sans"
        )
        self.family.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        form.addRow("Color theme", self.theme)
        form.addRow("Interface font", self.family)
        self.history = QSpinBox()
        self.history.setRange(1, 50)
        self.history.setValue(settings.history)
        form.addRow("Recent shots per session", self.history)
        for key, title in [
            ("startup", "Launch at login"),
            ("minimized", f"Start in the {tray_label()} when available"),
            ("tray", f"Close to the {tray_label()} when available"),
            ("notify", "Show save notifications"),
            ("sound", "Play a sound when saved"),
        ]:
            box = check(title, getattr(settings, key))
            setattr(self, key, box)
            form.addRow(box)
            if (
                sys.platform.startswith("linux")
                and key in ("minimized", "tray")
                and not QSystemTrayIcon.isSystemTrayAvailable()
            ):
                box.setEnabled(False)
                box.setToolTip(
                    "Your desktop does not provide a tray icon. GeoShottr opens in a window."
                )
        self.use_defaults = check("Start each session with my defaults", settings.use_defaults)
        form.addRow(self.use_defaults)
        hint = QLabel(
            "Save your defaults below to keep them separate from changes you make during a flight."
        )
        text_style(hint, "muted")
        form.addRow(hint)
        form.addRow(button("Run setup tour…", self.tour))
        self.updater = getattr(parent, "updater", None) or Updater(self)
        from .flight_ui import FlightOptions

        self.flight_options = FlightOptions(settings)
        tabs.addTab(self.flight_options, "Flights")
        tabs.addTab(self.updates_tab(), "Updates")
        tabs.addTab(self.experimental_tab(settings), "Experimental")
        tabs.addTab(self.about_tab(), "About")
        self.save_preset = check("Save as my defaults", False)
        self.save_preset.setToolTip(
            "Save this setup as your personal preset when you click Save. Login settings stay separate."
        )
        self.load_preset = button("Load my defaults", self.load_defaults)
        self.load_preset.setToolTip("Review your personal settings before applying them with Save.")
        self.load_preset.setEnabled((config.DATA / "defaults.json").is_file())
        self.save_preset.toggled.connect(self.preset_changed)
        self.preset_changed()
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.commit)
        controls.rejected.connect(self.reject)
        personal = row(self.load_preset, self.save_preset)
        layout.addWidget(row(personal, controls))
        tabs.currentChanged.connect(lambda i: personal.setVisible(tabs.tabText(i) != "About"))

    def experimental_tab(self, settings):
        page = QWidget()
        stack = QVBoxLayout(page)
        stack.setContentsMargins(14, 9, 14, 12)
        stack.setSpacing(10)
        stack.addWidget(self.capture_section(page))
        self.fill_capture(settings)
        layout = QHBoxLayout()
        stack.addLayout(layout, 1)
        layout.setSpacing(21)
        controls = QVBoxLayout()
        controls.setSpacing(7)
        layout.addLayout(controls, 9)
        title = QLabel("Camera information")
        text_style(title, "section")
        controls.addWidget(title)
        hint = QLabel("Choose fields for new captures. Edits keep existing camera details.")
        hint.setWordWrap(True)
        text_style(hint, "muted")
        controls.addWidget(hint)
        self.camera_make_enabled = check("Make", settings.camera_make_enabled)
        self.camera_model_enabled = check("Model", settings.camera_model_enabled)
        self.camera_make = QLineEdit(settings.camera_make)
        self.model = QLineEdit(settings.model)
        for switch, control, guidance in (
            (self.camera_make_enabled, self.camera_make, "use the simulator name if blank"),
            (
                self.camera_model_enabled,
                self.model,
                "any camera make and model,\ne.g., “iPhone 23 Pro Max” or “Sony a7rIV”",
            ),
        ):
            # Keep the explicit line breaks so Settings can size itself for the chosen font.
            label = QLabel(f"({guidance})")
            text_style(label, "muted")
            line = QHBoxLayout()
            line.setSpacing(6)
            line.addWidget(switch)
            line.addWidget(label, 1)
            line.setAlignment(switch, Qt.AlignmentFlag.AlignTop)
            controls.addLayout(line)
            control.setMaxLength(80)
            control.setAccessibleName("Camera " + switch.text().lower())
            control.setAccessibleDescription(guidance)
            controls.addWidget(control)
            switch.toggled.connect(self.preview_camera)
        preset = button("Use GeoShottr 1.x preset", self.camera_preset)
        preset.setToolTip(
            "Turns on Make and Model. Make follows the simulator name.\n"
            f"Model becomes {config.LEGACY_CAMERA_MODEL}. Your caption stays unchanged.\n"
            "Click Save to apply."
        )
        preset.setAccessibleDescription(preset.toolTip())
        controls.addWidget(preset, 0, Qt.AlignmentFlag.AlignLeft)
        controls.addSpacing(4)
        self.caption_template = settings.caption_template
        self.captions = check("Add a flight caption", settings.captions)
        self.customize = button("Customize…", self.customize_caption)
        self.customize.setAccessibleName("Customize flight caption")
        row = QHBoxLayout()
        row.addWidget(self.captions)
        row.addStretch()
        row.addWidget(self.customize)
        controls.addLayout(row)
        note = QLabel(
            "Turning captions off keeps GPS. For a private copy, uncheck Keep EXIF on export."
        )
        note.setWordWrap(True)
        text_style(note, "muted")
        controls.addWidget(note)
        controls.addStretch()
        self.preview_hint = QLabel()
        self.preview_hint.setWordWrap(True)
        text_style(self.preview_hint, "muted")
        controls.addWidget(self.preview_hint)

        self.photo_previews = PhotoPreviews()
        layout.addWidget(self.photo_previews, 10)
        self.captions.toggled.connect(self.preview_camera)
        self.model.textChanged.connect(self.preview_camera)
        self.camera_make.textChanged.connect(self.preview_camera)
        self.places.toggled.connect(self.preview_camera)
        self.sim.currentIndexChanged.connect(self.preview_camera)
        self.preview_camera()
        return page

    def capture_section(self, page):
        section = QFrame(page)
        section.setObjectName("captureType")
        section.setVisible(sys.platform == "win32")
        line = QHBoxLayout(section)
        line.setContentsMargins(0, 0, 0, 8)
        line.setSpacing(12)
        description = QVBoxLayout()
        description.setSpacing(3)
        heading = QHBoxLayout()
        heading.setSpacing(6)
        title = QLabel("Capture Type")
        text_style(title, "section")
        scope = QLabel("(Microsoft Flight Simulator 2024 only)")
        text_style(scope, "muted")
        section.setAccessibleName(f"{title.text()} {scope.text()}")
        heading.addWidget(title, 0, Qt.AlignmentFlag.AlignBaseline)
        heading.addWidget(scope, 0, Qt.AlignmentFlag.AlignBaseline)
        heading.addStretch()
        description.addLayout(heading)
        self.capture_summary = QLabel()
        self.capture_summary.setWordWrap(True)
        text_style(self.capture_summary, "muted")
        description.addWidget(self.capture_summary)
        line.addLayout(description, 1)
        self.capture_options = button("Change…", self.customize_capture)
        self.capture_options.setAccessibleName("Change Microsoft Flight Simulator 2024 capture type")
        line.addWidget(self.capture_options)
        return section

    def fill_capture(self, settings):
        self.msfs2024_capture = settings.msfs2024_capture
        self.native_folder = settings.native_folder
        self.native_size = settings.native_size
        self.capture_options.setEnabled("msfs2024" in settings.enabled)
        self.capture_options.setToolTip(
            "Choose how Microsoft Flight Simulator 2024 takes screenshots. No sim restart needed."
            if "msfs2024" in settings.enabled
            else "Enable Microsoft Flight Simulator 2024 in setup."
        )
        self.capture_label()

    def capture_label(self):
        if not self.capture_options.isEnabled():
            text = "Enable Microsoft Flight Simulator 2024 in setup to switch from Window (GeoShottr default)."
        elif self.msfs2024_capture == "devmode":
            size = "Original" if self.native_size == "original" else self.native_size.upper()
            text = f"Native · DevMode PNG · {size}   ·   Window is the GeoShottr default."
        elif self.msfs2024_capture == "simconnect":
            text = "Native · Current view · BMP   ·   Window is the GeoShottr default."
        else:
            text = "Window (GeoShottr default) · SDR / HDR"
        self.capture_summary.setText(text)
        self.capture_options.setAccessibleDescription(text)

    def customize_capture(self):
        dialog = NativeOptions(self, self.msfs2024_capture, self.native_size, self.native_folder)
        if dialog.exec():
            self.msfs2024_capture = dialog.method
            self.native_size = dialog.size_choice.currentData()
            self.native_folder = dialog.folder.text().strip()
            if self.msfs2024_capture != "window":
                self.direct.setChecked(True)
            self.capture_label()
        dialog.deleteLater()

    def camera_preset(self):
        self.camera_make.clear()
        self.model.setText(config.LEGACY_CAMERA_MODEL)
        self.camera_make_enabled.setChecked(True)
        self.camera_model_enabled.setChecked(True)

    def sample_simulator(self):
        selector = self.sim.currentData() or "auto"
        return next((k for k in self.cfg.enabled if matches(selector, k)), supported()[0])

    def customize_caption(self):
        dialog = CaptionEditor(
            self, self.caption_template, self.sample_simulator(), self.places.isChecked()
        )
        if dialog.exec():
            self.caption_template = dialog.editor.toPlainText()
            self.preview_camera()
        dialog.deleteLater()

    def preview_camera(self):
        self.camera_make.setEnabled(self.camera_make_enabled.isChecked())
        self.model.setEnabled(self.camera_model_enabled.isChecked())
        self.customize.setEnabled(self.captions.isChecked())
        make = self.camera_make.text().strip() if self.camera_make_enabled.isChecked() else None
        model = self.model.text().strip() if self.camera_model_enabled.isChecked() else ""
        if any(not value.isascii() or not value.isprintable() for value in (make or "", model)):
            self.preview_hint.setText("Use printable ASCII characters for EXIF camera fields.")
            return
        self.preview_hint.setText("Sample flight · Each app may display different details.")
        self.photo_previews.display(
            self.sample_simulator(),
            make,
            model,
            self.places.isChecked(),
            self.captions.isChecked(),
            self.caption_template,
        )

    def update_capture_controls(self, settings):
        if sys.platform != "win32":
            return
        msfs = " and ".join(SHORT[k] for k in settings.enabled if k.startswith("msfs"))
        self.direct.setText(f"Enable shortcut and toolbar capture in {msfs or FAMILIES['msfs']}")
        self.direct.setEnabled(bool(msfs))
        self.keys.setEnabled(bool(msfs))

    def toolbar_applied(self, changes):
        # File actions are confirmed separately. Save only the matching connection
        # changes now, keeping the user's other edits pending until Save.
        draft = self.read_fields()
        for item, remove in changes:
            kind = item.kind
            for cfg in (self.cfg, draft):
                if remove:
                    if kind in cfg.plugins:
                        cfg.plugins.remove(kind)
                    continue
                if kind not in cfg.enabled:
                    cfg.enabled.append(kind)
                if kind not in cfg.plugins:
                    cfg.plugins.append(kind)
                cfg.roots[kind] = str(item.root)
                if not cfg.allows(kind):
                    cfg.sim = "auto"
                cfg.panel = True
                if item.xp:
                    source = item.root / "Output"
                    if not any(Path(f[0]) == source for f in cfg.folders):
                        cfg.folders.append([str(source), kind, "*.png"])
                else:
                    cfg.direct = True
        self.fill(draft)
        try:
            self.cfg.save()
        except (OSError, ValueError) as exc:
            self.toolbar.feedback.setText(
                "Files changed. Check the connection settings and click Save."
            )
            QMessageBox.warning(self, "Check simulator settings", str(exc))
        else:
            self.toolbar_changed = True

    def updates_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 22, 20, 20)
        layout.setSpacing(16)
        title = QLabel(f"GeoShottr {VERSION}   ·   {BUILD_ID}")
        text_style(title, "section")
        layout.addWidget(title)
        layout.addWidget(QLabel("Stable releases from GitHub"))
        self.updates = combo(
            {
                "manual": "Only when I check",
                "notify": "Check daily and notify me",
                "auto": "Download automatically and install when I quit",
            },
            self.cfg.updates,
        )
        layout.addWidget(self.updates)
        hint = QLabel(
            f"Checks run at startup and daily when enabled. Updates are verified against the release SHA-256 and installed on Quit. Closing to the {tray_label()} keeps the app running. "
            + (
                "On Windows, Setup installs a per-user copy. Portable folders stay in place."
                if sys.platform == "win32"
                else "Run from a writable installed app or AppImage to apply updates."
            )
        )
        text_style(hint, "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()
        self.update_state = QLabel()
        self.update_state.setTextFormat(Qt.TextFormat.PlainText)
        self.update_state.setWordWrap(True)
        layout.addWidget(self.update_state)
        self.check_updates = button("Check now", lambda: self.updater.start())
        self.download = button(
            "Download and install on Quit", lambda: self.updater.start(fetch=True), True
        )
        self.cancel_update = button("Cancel update", self.updater.cancel)
        layout.addWidget(row(self.check_updates, self.download, self.cancel_update))
        self.updater.changed.connect(self.reflect_update)
        self.reflect_update()
        return page

    def reflect_update(self):
        u = self.updater
        self.update_state.setText(u.status)
        self.check_updates.setEnabled(not u.busy and not u.ready)
        self.download.setVisible(bool(u.release and not u.ready and not u.busy))
        self.cancel_update.setVisible(bool(u.ready or u.busy))

    def about_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(16)
        layout.addWidget(AboutBanner(), 1)
        details = QHBoxLayout()
        details.setSpacing(18)
        for title, value in (("Version", VERSION), ("Build ID", BUILD_ID)):
            group = QVBoxLayout()
            group.setSpacing(1)
            heading = QLabel(title)
            text_style(heading, "small")
            group.addWidget(heading)
            number = QLabel(value)
            text_style(number, "place")
            number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            group.addWidget(number)
            details.addLayout(group)
        self.copy_build = button("Copy details", self.copy_details)
        self.copy_build.setToolTip("Copy the version and build ID for a bug report")
        details.addWidget(self.copy_build)
        details.addStretch()
        self.repo = button("View on GitHub ↗", lambda: QDesktopServices.openUrl(QUrl(REPOSITORY)), True)
        self.repo.setToolTip(REPOSITORY)
        details.addWidget(self.repo)
        layout.addLayout(details)
        credit = QLabel("MIT License   ·   Location data from GeoNames and Natural Earth")
        text_style(credit, "muted")
        layout.addWidget(credit)
        return page

    def tour(self):
        cfg = self.read_fields()
        engine = getattr(self.parentWidget(), "engine", None)
        dialog = Tour(cfg, self, paused=bool(engine and engine.paused))
        if dialog.exec():
            self.cfg.tour_done = True
            self.cfg.enabled = dialog.cfg.enabled
            self.cfg.plugins = dialog.cfg.plugins
            self.cfg.roots = dialog.cfg.roots
            self.cfg.library = dialog.cfg.library
            self.fill(dialog.cfg)
            self.commit()

    def copy_details(self):
        QApplication.clipboard().setText(f"GeoShottr {VERSION} · Build {BUILD_ID}")
        self.copy_build.setText("Copied")
        QTimer.singleShot(1600, self.copy_build, lambda: self.copy_build.setText("Copy details"))

    def preset_changed(self):
        if (
            not self.load_preset.isEnabled()
            and not self.save_preset.isChecked()
            and not self.cfg.use_defaults
        ):
            self.use_defaults.setChecked(False)
        self.use_defaults.setEnabled(
            self.save_preset.isChecked() or self.load_preset.isEnabled() or self.cfg.use_defaults
        )

    def load_defaults(self):
        try:
            preset = self.cfg.defaults()
        except (OSError, ValueError, TypeError, AttributeError):
            QMessageBox.warning(
                self, "My defaults", "Could not read your defaults. Save a new set to replace them."
            )
            return
        self.fill(preset)
        self.save_preset.setChecked(False)

    def fill(self, preset):
        self.flight_options.fill(preset)
        self.update_capture_controls(preset)
        self.sim.clear()
        for code, name in sim_options(preset).items():
            self.sim.addItem(name, code)
        self.table.setRowCount(0)
        for folder in preset.folders:
            self.add(*folder)
        self.key.setKeySequence(QKeySequence.fromString(preset.shortcut))
        for kind, recorder in self.xp_keys.items():
            recorder.setKeySequence(QKeySequence.fromString(preset.xp_shortcuts.get(kind, "")))
        for name in ("sim", "mode", "theme", "updates"):
            box = getattr(self, name)
            box.setCurrentIndex(box.findData(getattr(preset, name)))
        for name in ("dest", "template", "model", "camera_make"):
            getattr(self, name).setText(getattr(preset, name))
        for name in ("port", "history"):
            getattr(self, name).setValue(getattr(preset, name))
        for name in self.switches:
            getattr(self, name).setChecked(getattr(preset, name))
        self.family.setCurrentIndex(max(0, self.family.findData(preset.font)))
        self.caption_template = preset.caption_template
        self.fill_capture(preset)
        self.preview_camera()

    def preview_name(self):
        try:
            kind = self.sample_simulator()
            sample = Fix("msfs" if kind.startswith("msfs") else "xp", 0, 0, 0, edition=kind)
            self.preview.setText(filename("Screenshot", self.template.text(), sample) + ".png")
        except ValueError:
            self.preview.setText("Use a valid filename")

    def test_key(self):
        try:
            config.chord(self.key.keySequence().toString(QKeySequence.SequenceFormat.PortableText))
            QMessageBox.information(
                self, "Shortcut", "Valid combination. Check for conflicts with your simulator bindings."
            )
        except ValueError as ex:
            QMessageBox.warning(self, "Shortcut", str(ex))

    def add(self, path, sim, pattern):
        i = self.table.rowCount()
        if any(cast(QTableWidgetItem, self.table.item(j, 0)).text() == path for j in range(i)):
            return
        self.table.insertRow(i)
        self.table.setRowHeight(i, 42)
        self.table.setItem(i, 0, QTableWidgetItem(path))
        choices = folder_options()
        selector = combo(choices, sim if sim in choices else "auto")
        # A table fills the entire cell with its widget, regardless of its size policy.
        if i == 0:
            self.table.setColumnWidth(1, selector.widest_width() + 16)
        self.table.setCellWidget(i, 1, row(selector))
        self.table.setItem(i, 2, QTableWidgetItem(pattern))

    def detect(self):
        for values in config.known_folders():
            if any(matches(values[1], kind) for kind in self.cfg.enabled):
                self.add(*values)

    def remove(self):
        for i in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(i)

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select screenshot folder")
        if folder:
            self.add(folder, "xp" if Path(folder).name == "Output" else "auto", "*.png")

    def choose_dest(self):
        folder = QFileDialog.getExistingDirectory(self, "Save copies to")
        if folder:
            self.dest.setText(folder)

    def import_env(self):
        path = QFileDialog.getOpenFileName(self, "Import screenshot paths")[0]
        if path:
            try:
                for folder in config.legacy(Path(path)):
                    self.add(folder, "auto", "*.png")
            except OSError:
                QMessageBox.warning(self, "Import failed", "Could not read settings.")

    def read_fields(self):
        cfg = deepcopy(self.cfg)
        self.flight_options.apply(cfg)
        cfg.folders = [
            [
                cast(QTableWidgetItem, self.table.item(i, 0)).text(),
                cast(Dropdown, self.table.cellWidget(i, 1).findChild(Dropdown)).currentData(),
                cast(QTableWidgetItem, self.table.item(i, 2)).text(),
            ]
            for i in range(self.table.rowCount())
        ]
        cfg.shortcut = self.key.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        for kind, recorder in self.xp_keys.items():
            if recorder.keySequence().isEmpty():
                cfg.xp_shortcuts.pop(kind, None)
            else:
                cfg.xp_shortcuts[kind] = recorder.keySequence().toString(
                    QKeySequence.SequenceFormat.PortableText
                )
        for key in ("sim", "mode", "theme", "updates"):
            setattr(cfg, key, getattr(self, key).currentData())
        for key in ("dest", "template", "model", "camera_make"):
            setattr(cfg, key, getattr(self, key).text().strip())
        for key in ("port", "history"):
            setattr(cfg, key, getattr(self, key).value())
        for key in (*self.switches, "startup", "use_defaults"):
            setattr(cfg, key, getattr(self, key).isChecked())
        cfg.font = self.family.currentData() or "Zalando Sans"
        cfg.caption_template = self.caption_template
        cfg.msfs2024_capture = self.msfs2024_capture
        cfg.native_size = self.native_size
        cfg.native_folder = self.native_folder
        cfg.dest = cfg.dest or str(config.suggested_output())
        return cfg

    def commit(self):
        try:
            cfg = self.read_fields()
            config.simbrief_account(cfg.pilot_id, cfg.simbrief_username)
            previous = self.cfg.startup
            if cfg.dest != self.cfg.dest or cfg.folders != self.cfg.folders:
                cfg.remember_outputs(self.cfg)
            cfg.tour_done = True
            prepare_output(cfg)
            if self.save_preset.isChecked():
                cfg.save_defaults()
            elif cfg.use_defaults:
                try:
                    cfg.defaults()
                except (OSError, ValueError, TypeError, AttributeError) as exc:
                    raise ValueError(
                        "Choose Save as my defaults to create a valid preset first."
                    ) from exc
            if previous != cfg.startup:
                startup.configure(cfg.startup)
            cfg.save()
            self.cfg = cfg
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Check settings", str(exc))
            return
        self.accept()
