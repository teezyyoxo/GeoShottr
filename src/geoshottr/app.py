"""Qt main thread. Worker callbacks cross the thread boundary only via signals."""

import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImageReader, QKeySequence, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import DISPLAY_VERSION as VERSION
from . import ROOT, config, diagnostics, hdr
from .access import tray_commands, tray_mark
from .controls import Keycaps, Segments, glyph, load_ui_font, text_style
from .dialogs import Preferences, Setup, ShortcutDialog, Tour, button, combo, row, sim_options
from .domain import aircraft
from .engine import Engine
from .flight_ui import Dispatch, Flights
from .flightmap import FlightMap
from .places import lookup
from .simulators import FAMILIES, TITLES
from .updates import Updater

WAITING_FOR_POSITION = "Waiting for position"


def artwork():
    return QIcon(str(ROOT / "images/app-256.png"))


def theme(cfg):
    dark = cfg.theme in ("Dark", "Graphite", "Nordic", "Dusk") or (
        cfg.theme == "System" and QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    )
    page, wash, ink, muted, edge, live, hover = (
        ("#141b23", "#1b242e", "#f1f5f9", "#adbece", "#35414d", "#86dfbf", "#2b3948")
        if dark
        else ("#fcfcfb", "#f1f4f6", "#15283c", "#526376", "#d9e0e5", "#127153", "#e6ebf0")
    )
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_ui_font(cfg.font)
    palettes = {
        "Graphite": ("#1b1b1d", "#262628", "#f7f6f5", "#bab9b9", "#414143", "#323235", "#e9d19e"),
        "Nordic": ("#0d2028", "#132c34", "#e4f4f5", "#a0c3c8", "#284852", "#20434b", "#74e4c8"),
        "Dusk": ("#221c2a", "#30263c", "#f5effe", "#c3b2d3", "#493954", "#3e324c", "#e5b1ff"),
        "Sand": ("#fffaf2", "#f3ecdf", "#382b23", "#715e4c", "#deceba", "#eee2d1", "#ffbf70"),
    }
    accent = "#ffb468"
    if cfg.theme in palettes:
        page, wash, ink, muted, edge, hover, accent = palettes[cfg.theme]
    app.setProperty("filmColors", [page, wash, ink, muted, edge, hover, accent])
    styles = f"""
        QWidget {{font-size:14px;letter-spacing:-0.1px;color:{ink};background:{page};}}
        QListWidget#gallery {{border:0px;outline:0;background:{page};}}
        QListWidget#gallery::item {{border-radius:8px;padding:6px;color:{ink};}}
        QListWidget#gallery::item:hover {{background:{hover};}}
        QListWidget#gallery::item:selected {{background:{wash};border:1px solid {accent};}}
        QSlider::groove:horizontal {{height:4px;background:{edge};border-radius:2px;}}
        QSlider::handle:horizontal {{width:12px;background:{accent};border:1px solid #af8159;border-radius:7px;margin:-5px 0;}}
        QSlider::sub-page:horizontal {{background:{accent};border-radius:2px;}}
        QSlider {{min-height:18px;}}
        QMainWindow,QDialog,QMenu,QTableWidget {{background:{page};}}
        QLabel {{background:transparent;}}
        QWidget#aside, QWidget#aside QWidget {{background:{wash};}}
        QWidget#aside {{border-left:1px solid {edge};}}
        QWidget#header {{border-bottom:1px solid {edge};}}
        QFrame#captureType {{border:none;border-bottom:1px solid {edge};}}
        QRadioButton#captureChoice {{border:1px solid {edge};border-radius:8px;}}
        QRadioButton#captureChoice:hover {{background:{hover};}}
        QRadioButton#captureChoice:checked {{border-color:{accent};background:{wash};}}
        QRadioButton#captureChoice:focus {{border:1px dashed #d08238;}}
        QRadioButton#captureChoice::indicator {{width:12px;height:12px;border:1px solid {muted};
            border-radius:7px;left:11px;subcontrol-position:top left;top:13px;}}
        QRadioButton#captureChoice::indicator:checked {{background:{accent};border-color:#d08238;}}
        QRadioButton#captureChoice QLabel#count {{background:{edge};color:{ink};}}
        QLabel#title {{font-size:21px;letter-spacing:-0.45px;}}
        QLabel#section {{font-size:17px;letter-spacing:-0.22px;}}
        QLabel#captureShortcut {{font-size:16px;}}
        QLabel#muted {{color:{muted};font-size:13px;}}
        QLabel#status {{color:{live};}}
        QLabel#place {{font-size:19px;letter-spacing:-0.22px;}}
        QLabel#coordinates {{color:{muted};font-size:15px;}}
        QLabel#count {{color:{muted};background:{wash};font-size:12px;padding:2px 6px;border-radius:4px;}}
        QLabel#small {{color:{muted};font-size:13px;}}
        QScrollArea#addons, QScrollArea#adjustments {{border:none;}}
        QListWidget#gallery QScrollBar:vertical,QScrollArea#adjustments QScrollBar:vertical {{width:9px;background:{page};}}
        QListWidget#gallery QScrollBar::handle:vertical,QScrollArea#adjustments QScrollBar::handle:vertical {{background:{edge};border-radius:4px;min-height:25px;}}
        QListWidget#gallery QScrollBar::add-line:vertical,QListWidget#gallery QScrollBar::sub-line:vertical,QScrollArea#adjustments QScrollBar::add-line:vertical,QScrollArea#adjustments QScrollBar::sub-line:vertical {{height:0;}}
        QScrollArea#addons QScrollBar:vertical {{width:10px;background:{page};}}
        QScrollArea#addons QScrollBar::handle:vertical {{background:{edge};border-radius:4px;min-height:24px;}}
        QScrollArea#addons QScrollBar::add-line:vertical,QScrollArea#addons QScrollBar::sub-line:vertical {{height:0;}}
        QScrollArea#addons QScrollBar::add-page:vertical,QScrollArea#addons QScrollBar::sub-page:vertical {{background:transparent;}}
        QWidget#simRow {{background:{wash};border:1px solid {edge};border-radius:9px;}}
        QCheckBox#simName {{background:transparent;font-size:16px;spacing:9px;}}
        QCheckBox#simName:disabled {{color:{muted};}}
        QDialog#preferences QCheckBox {{spacing:8px;}}
        QDialog#preferences QCheckBox:disabled {{color:{muted};}}
        QDialog#preferences QCheckBox::indicator {{width:14px;height:14px;border:1px solid {muted};border-radius:4px;background:{page};}}
        QDialog#preferences QCheckBox::indicator:disabled {{border-color:{edge};background:{wash};}}
        QDialog#preferences QCheckBox::indicator:checked {{background:#ffb468;border-color:#ffb468;
            image:url("{(ROOT / "images/check.svg").as_posix()}");}}
        QDialog#preferences QCheckBox::indicator:hover,QDialog#preferences QCheckBox::indicator:focus {{border-color:#d08238;}}
        QCheckBox#simName::indicator {{width:14px;height:14px;border:1px solid {muted};border-radius:4px;background:{page};}}
        QCheckBox#simName::indicator:disabled {{border-color:{edge};background:{wash};}}
        QCheckBox#simName::indicator:checked {{background:#ffb468;border-color:#ffb468;
            image:url("{(ROOT / "images/check.svg").as_posix()}");}}
        QCheckBox#simName::indicator:hover,QCheckBox#simName::indicator:focus {{border-color:#d08238;}}
        QLabel#addonState {{font-size:13px;color:{muted};}}
        QLabel#addonState[state="verified"] {{color:{live};}}
        QLabel#addonState[state="unavailable"], QLabel#addonState[state="repair"],
        QLabel#addonState[state="review"], QLabel#addonState[state="update"] {{
            color:{"#ffc382" if dark else "#914700"};}}
        QPushButton#copyPath {{padding:2px;background:transparent;border:1px solid transparent;}}
        QPushButton#copyPath:hover {{background:{hover};}}
        QPushButton#copyPath:focus {{border:1px solid #d08238;}}
        QPushButton#remove:enabled {{color:{"#ffa9a9" if dark else "#a02424"};}}
        QPushButton#primary:disabled,QPushButton#remove:disabled {{background:{wash};color:{muted};}}
        QWidget#aside QPushButton#segment {{padding:5px 3px;color:{muted};}}
        QWidget#aside QPushButton#segment:checked {{background:{"#41342a" if dark else "#fff0de"};color:{"#ffc382" if dark else "#7b4010"};border:1px solid #e8a259;}}
        QPushButton#more::menu-indicator {{width:0px;}}
        QPushButton#arrow {{padding:2px;}}
        QLabel#photo {{background:#10233a;color:#e8f0f9;border-radius:9px;}}
        QMenu::item {{padding:7px 17px;}} QMenu::item:selected {{background:{hover};}}
        QPushButton,QComboBox,QLineEdit,QSpinBox,QKeySequenceEdit,QWidget#aside QComboBox,QWidget#aside QPushButton {{
            background:{page};border:1px solid {edge};border-radius:7px;padding:5px 9px;min-height:20px;}}
        QPushButton:disabled {{color:{muted};}}
        QDialog#captionEditor QPlainTextEdit {{background:{page};border:1px solid {edge};border-radius:8px;padding:7px;}}
        QDialog#captionEditor QPlainTextEdit:read-only {{background:{wash};}}
        QDialog#captionEditor QPlainTextEdit:focus {{border-color:#d08238;}}
        QPushButton:checked {{background:{hover};border-color:{accent};}}
        QPushButton:hover,QWidget#aside QPushButton:hover {{background:{hover};}}
        QPushButton:focus,QComboBox:focus,QLineEdit:focus {{border:1px solid #d08238;}}
        QPushButton#primary,QWidget#aside QPushButton#primary {{background:#ffb468;color:#10233a;}}
        QPushButton#primary:hover,QWidget#aside QPushButton#primary:hover {{background:#ffc88a;}}
        QComboBox,QWidget#aside QComboBox {{padding-right:0px;}}
        QComboBox::drop-down {{border:0;width:28px;}}
        QPushButton#manualSim {{padding-right:23px;}}
        QPushButton#manualSim::menu-indicator {{subcontrol-position:right center;subcontrol-origin:padding;right:7px;}}
        QComboBox::down-arrow,QPushButton#manualSim::menu-indicator {{
            image:url("{(ROOT / "images/chevron.svg").as_posix()}");width:12px;height:8px;}}
        QSpinBox::up-button,QSpinBox::down-button {{width:22px;border:0;}}
        QSpinBox::up-arrow {{image:url("{(ROOT / "images/chevron-up.svg").as_posix()}");width:10px;height:6px;}}
        QSpinBox::down-arrow {{image:url("{(ROOT / "images/chevron.svg").as_posix()}");width:10px;height:6px;}}
        QScrollArea, QTableWidget, QTabWidget::pane {{border:1px solid {edge};border-radius:6px;}}
        QToolButton#stock {{color:{ink};background:{wash};border:1px solid {edge};border-radius:5px;padding:5px;font-size:13px;}}
        QToolButton#stock:hover {{background:{hover};}}
        QToolButton#stock:checked {{border:2px solid {accent};padding:4px;}}
        QTabBar::tab {{background:{page};color:{muted};border:0;}}
        QTabBar::tab:selected {{color:{ink};}}
        QComboBox QAbstractItemView {{selection-background-color:{hover};selection-color:{ink};}}
        QTableWidget {{gridline-color:{edge};}} QHeaderView::section {{background:{wash};padding:7px;border:0;}}
        QTabBar::tab {{padding:9px 15px;}} QTabBar::tab:selected {{border-bottom:3px solid #f7ab61;}}
        QToolTip {{background:{wash};color:{ink};border:1px solid {edge};}}
    """
    app.setStyleSheet(
        styles.replace("#ffb468", accent)
        .replace("#e8a259", accent)
        .replace("#f7ab61", accent)
        .replace("#41342a", hover)
    )


def label(text, name=""):
    w = QLabel(text)
    text_style(w, name)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def icon_for(paused, live):
    if sys.platform != "darwin" and not paused and live:
        return artwork()
    pix = QPixmap(32, 32)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    QSvgRenderer(tray_mark(paused)).render(painter)
    painter.end()
    ico = QIcon(pix)
    ico.setIsMask(sys.platform == "darwin")
    return ico


def thumbnail(path):
    try:
        if hdr.is_pq(path):
            return hdr.tone_map(path, QSize(1400, 850))
    except (OSError, ValueError, AttributeError):
        from PySide6.QtGui import QImage

        return QImage()
    source = QImageReader(str(path))
    source.setAutoTransform(True)
    size = source.size()
    if size.isValid():
        source.setScaledSize(size.scaled(QSize(1400, 850), Qt.AspectRatioMode.KeepAspectRatio))
    return source.read()


class Window(QMainWindow):
    engine: Engine
    event_received = Signal(int, str, object)
    photo_ready = Signal(object, object)

    def __init__(self, cfg, offline=False, *, setting_up=False):
        super().__init__()
        self.cfg = cfg
        self.offline = offline
        self.setting_up = setting_up or not cfg.tour_done
        self.generation = 0
        self.exiting = False
        self.history: deque[tuple] = deque(maxlen=cfg.history)
        self.index = 0
        self.pixmap = QPixmap()
        self.pool = ThreadPoolExecutor(1)
        self.setWindowTitle("GeoShottr")
        self.setWindowIcon(artwork())
        self.resize(920, 564)
        self.setMinimumHeight(548)
        central = QWidget()
        self.setCentralWidget(central)
        stack = QVBoxLayout(central)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("header")
        self.header = header = QHBoxLayout(bar)
        header.setContentsMargins(16, 10, 16, 10)
        logo = label("")
        logo.setPixmap(artwork().pixmap(32, 32))
        header.addWidget(logo)
        header.addWidget(label("GeoShottr", "title"))
        # Split only the space between the title and Pause equally.
        header.addStretch(1)
        self.status = label("Waiting for simulator", "status")
        self.dot = label("")
        self.dot.setFixedSize(8, 8)
        indicator = QHBoxLayout()
        indicator.setSpacing(4)
        indicator.addWidget(self.dot)
        indicator.addWidget(self.status)
        header.addLayout(indicator)
        header.addStretch(1)
        self.pause_button = button("Pause", self.toggle)
        header.addWidget(self.pause_button)
        self.gallery_button = button("Gallery", self.gallery)
        self.gallery_button.setIcon(QIcon(glyph("gallery")))
        self.gallery_button.setToolTip("Gallery")
        header.addWidget(self.gallery_button)
        self.menu = QMenu(self)
        self.menu.addAction("Settings…", self.preferences)
        self.menu.addAction("Diagnostics…", self.diagnostic)
        self.menu.addAction("Clear recent shots", self.clear)
        self.menu.addSeparator()
        self.menu.addAction(f"Quit GeoShottr {VERSION}", self.quit)
        more = QPushButton("•••")
        more.setObjectName("more")
        more.setAccessibleName("More options")
        more.setToolTip("Settings and more")
        more.setMenu(self.menu)
        header.addWidget(more)
        self.panel_toggle = button("", self.toggle_capture_panel)
        self.panel_toggle.setCheckable(True)
        self.panel_toggle.setIcon(QIcon(glyph("sidebar")))
        header.addWidget(self.panel_toggle)
        stack.addWidget(bar)
        body = QHBoxLayout()
        body.setSpacing(0)
        stack.addLayout(body, 1)
        main = QVBoxLayout()
        main.setContentsMargins(16, 14, 16, 13)
        main.setSpacing(10)
        body.addLayout(main, 1)
        title = QHBoxLayout()
        self.view_title = label("Recent captures", "section")
        title.addWidget(self.view_title)
        self.number = label("0 shots", "count")
        title.addWidget(self.number)
        title.addStretch()
        self.date = label("This session", "muted")
        title.addWidget(self.date)
        self.map_button = button("Live map", self.switch_view)
        self.map_button.setIcon(QIcon(glyph("map")))
        self.map_button.setCheckable(True)
        title.addWidget(self.map_button)
        main.addLayout(title)
        self.flight_label = label("", "muted")
        self.flight_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo = label("", "photo")
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.views = QStackedWidget()
        self.views.addWidget(self.photo)
        self.map = FlightMap()
        self.views.addWidget(self.map)
        main.addWidget(self.views, 1)
        self.onboarding = QWidget(self.photo)
        self.onboarding.setStyleSheet("background:transparent;color:#eaf0f9;")
        welcome = QVBoxLayout(self.onboarding)
        welcome.setSpacing(8)
        welcome.addStretch()
        lens = label("")
        lens.setPixmap(glyph("camera", "#ffb468", 38))
        welcome.addWidget(lens, 0, Qt.AlignmentFlag.AlignCenter)
        welcome.addWidget(
            label("Ready for your first shot", "section"), 0, Qt.AlignmentFlag.AlignCenter
        )
        self.help_text = label("")
        welcome.addWidget(self.help_text, 0, Qt.AlignmentFlag.AlignCenter)
        welcome.addStretch()
        overlay = QVBoxLayout(self.photo)
        overlay.addWidget(self.onboarding)
        footer = QHBoxLayout()
        self.prev = button("", lambda: self.select(1))
        self.next = button("", lambda: self.select(-1))
        for widget, icon, text in [
            (self.prev, "back", "Previous capture"),
            (self.next, "next", "Next capture"),
        ]:
            widget.setObjectName("arrow")
            widget.setAccessibleName(text)
            widget.setToolTip(text)
            widget.setIcon(QIcon(glyph(icon)))
            widget.setFixedSize(32, 32)
        footer.addWidget(self.prev)
        location = QVBoxLayout()
        location.setSpacing(1)
        pin = label("")
        pin.setPixmap(glyph("pin", "#df903d", 18))
        self.place = label("", "place")
        self.place.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.location = row(pin, self.place)
        location.addWidget(self.location, 0, Qt.AlignmentFlag.AlignCenter)
        self.geo = label("", "coordinates")
        self.geo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.geo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        location.addWidget(self.geo)
        footer.addLayout(location, 1)
        footer.addWidget(self.next)
        location.addWidget(self.flight_label)
        main.addLayout(footer)
        self.capture_panel = panel = QWidget()
        panel.setObjectName("aside")
        self.aside = aside = QVBoxLayout(panel)
        aside.setContentsMargins(17, 14, 17, 13)
        aside.setSpacing(6)
        body.addWidget(panel)
        aside.addWidget(label("Capture settings", "section"))
        aside.addSpacing(3)
        self.sim = combo(sim_options(cfg), cfg.sim)
        self.sim.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.sim.setEnabled(len(cfg.enabled) > 1)
        self.mode = Segments({"png": "PNG", "both": "PNG + JPG", "jpeg": "JPEG"}, cfg.mode)
        self.unit = Segments({True: "Feet", False: "Meters"}, cfg.feet)
        self.hint = label("", "muted")
        for text, field in (("Simulator", self.sim), ("Save as", self.mode), ("Altitude", self.unit)):
            aside.addWidget(label(text, "small"))
            aside.addWidget(field)
            if field is self.mode:
                aside.addWidget(self.hint)
            field.currentIndexChanged.connect(self.quick_change)
            if field is not self.unit:
                aside.addSpacing(4)
        aside.addStretch(1)
        self.shortcut = label("", "captureShortcut")
        self.shortcut.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.keycaps = Keycaps(centered=True)
        self.shortcut_targets: list[str] = []
        self.change_keys = button("Change…", self.change_shortcut)
        self.change_keys.setAccessibleName("Change capture shortcut")
        aside.addWidget(self.shortcut)
        aside.addWidget(self.keycaps)
        aside.addWidget(self.change_keys, 0, Qt.AlignmentFlag.AlignHCenter)
        aside.addStretch(1)
        self.active_route = label("", "small")
        aside.addWidget(self.active_route)
        self.dispatch = Dispatch(self)
        self.dispatch.result.connect(self.plan_result)
        self.brief_status = label("", "small")
        self.sync_plan = button("", self.fetch_plan)
        self.sync_plan.setIcon(QIcon(glyph("refresh")))
        self.sync_plan.setAccessibleName("Refresh SimBrief plan")
        self.sync_plan.setToolTip("Refresh latest SimBrief plan")
        self.sync_plan.setFixedWidth(36)
        self.brief_row = row(self.brief_status, self.sync_plan)
        aside.addWidget(self.brief_row)
        self.route = label("", "muted")
        aside.addWidget(self.route)
        self.output = label("", "muted")
        self.output.setWordWrap(False)
        aside.addWidget(label("Output folder", "small"))
        aside.addWidget(self.output)
        self.open_button = button("Open folder", self.open_folder)
        self.open_button.setIcon(QIcon(glyph("folder")))
        self.flights_button = button("Flights", self.review_flights)
        self.flights_button.setIcon(QIcon(glyph("flights")))
        self.flights_button.setToolTip("Review flights and group screenshots")
        aside.addWidget(row(self.open_button, self.flights_button))
        self.info = label("", "muted")
        self.info.setWordWrap(True)
        self.info.hide()
        self.retry = button("Retry", self.retry_failed)
        self.retry.hide()
        stack.addWidget(row(self.info, self.retry))
        self.event_received.connect(self.consume)
        self.photo_ready.connect(self.display)
        self.tray = QSystemTrayIcon(icon_for(False, False), self)
        traymenu = QMenu(self)
        self.traystate = traymenu.addAction("Waiting")
        self.traystate.setEnabled(False)
        for method, title in tray_commands().items():
            action = traymenu.addAction(title, getattr(self, method))
            if method == "toggle":
                self.traypause = action
        self.tray.setContextMenu(traymenu)
        self.tray.activated.connect(self.tray_click)
        self.updater = Updater(self)
        self.updater.notice.connect(self.update_notice)
        if not offline:
            self.updater.configure(cfg.updates)
        if not offline and (self.has_tray() or sys.platform == "darwin"):
            self.tray.show()
        self.restart()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.select(0)

    def tray_click(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.restore()

    def update_notice(self, message):
        self.info.setText("   " + message + "   Settings → Updates")
        if self.tray.isVisible():
            self.tray.showMessage("GeoShottr", message)

    def has_tray(self):
        return self.tray.isSystemTrayAvailable()

    def restore(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def fetch_plan(self):
        self.dispatch.cancel()
        self.engine.flights.plan = None
        self.route.clear()
        self.route.hide()
        self.brief_status.setStyleSheet("")
        self.brief_status.clear()
        self.brief_status.setToolTip("")
        self.sync_plan.setEnabled(False)
        configured = (
            bool(self.cfg.pilot_id or self.cfg.simbrief_username)
            and not self.offline
            and not self.setting_up
        )
        self.brief_row.setVisible(configured)
        if configured:
            self.brief_status.setText("Connecting to SimBrief…")
            self.dispatch.fetch(self.cfg.pilot_id, self.cfg.simbrief_username)

    def plan_result(self, plan):
        self.engine.flights.plan = plan
        self.brief_row.show()
        self.sync_plan.setEnabled(True)
        self.brief_status.setText("SimBrief online" if plan else "SimBrief offline")
        self.brief_status.setStyleSheet("color:#229e7f;" if plan else "")
        self.brief_status.setToolTip(
            "Latest plan received"
            if plan
            else "Check your SimBrief details and latest dispatch, then retry."
        )
        self.route.setVisible(bool(plan))
        self.route.clear()
        if plan:
            self.route.setText(
                f"{plan.origin} → {plan.destination}" + (f"   ·   {plan.flight}" if plan.flight else "")
            )

    def review_flights(self):
        self.engine.flights.viewing = True
        try:
            dialog = Flights(self.cfg, self.engine.flights, self)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.engine.flights.viewing = False
            self.engine.flights.flush()

    def gallery(self):
        from .gallery import Gallery

        active = QApplication.activeModalWidget()
        if active is not None:
            active.raise_()
            active.activateWindow()
            return
        self.engine.flights.viewing = True
        try:
            dialog = Gallery(self.cfg, self)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.engine.flights.viewing = False
            self.engine.flights.flush()
        if not self.exiting:
            self.restore()

    def toggle(self):
        self.engine.pause(not self.engine.paused)

    def retry_failed(self):
        self.engine.retry()

    def open_folder(self):
        folder = (
            self.history[self.index][0].parent
            if self.history
            else Path(
                self.cfg.dest
                or (Path(self.cfg.folders[0][0]) / "Geotagged" if self.cfg.folders else ".")
            )
        )
        if not self.history and not self.cfg.dest and self.cfg.folders and not folder.exists():
            folder = folder.parent
        if self.history or self.cfg.dest or self.cfg.folders:
            if folder.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
                return
        self.preferences()

    def restart(self):
        previous = None
        paused = False
        if hasattr(self, "engine"):
            previous = self.engine.flights
            paused = self.engine.paused
            self.engine.shutdown()
        self.generation += 1
        generation = self.generation
        self.engine = Engine(self.cfg, lambda k, v: self.event_received.emit(generation, k, v))
        if previous and all(
            getattr(previous.cfg, k) == getattr(self.cfg, k)
            for k in ("enabled", "dest", "folders", "grouping", "pilot_id", "simbrief_username", "sim")
        ):
            self.engine.flights.resume(previous)
        self.engine.paused = paused
        self.fetch_plan()
        self.history = deque(self.history, maxlen=self.cfg.history)
        self.index = min(self.index, max(0, len(self.history) - 1))
        self.info.setText(
            "   Gallery only. Run the setup tour in Settings → General to enable a simulator."
            if not self.cfg.enabled
            else ""
            if self.cfg.folders or (self.cfg.direct and self.cfg.active("msfs"))
            else "   Select a screenshot folder in Settings to monitor new images."
        )
        self.ensurePolished()
        margins = self.aside.contentsMargins()
        content_width = max(236, self.sim.widest_width())
        self.capture_panel.setFixedWidth(content_width + margins.left() + margins.right())
        self.output.setText(
            self.output.fontMetrics().elidedText(
                self.cfg.dest or "Geotagged beside each source",
                Qt.TextElideMode.ElideMiddle,
                content_width - 4,
            )
        )
        self.output.setToolTip(self.cfg.dest)
        self.sync_capture_panel()
        self.size_header()
        self.state = ""
        if not self.offline and not self.setting_up and self.cfg.enabled:
            self.engine.start()
        self.refresh()

    def size_header(self):
        # Measure both captions once per font/settings change so toggling never
        # changes the button's left edge or the minimum window width.
        self.pause_button.setIcon(QIcon(glyph("pause")))
        self.pause_button.setText("Pause")
        pause_size = self.pause_button.sizeHint()
        self.pause_button.setText("Resume")
        self.pause_button.setFixedSize(pause_size.expandedTo(self.pause_button.sizeHint()))
        # Recalculate the header with the current font before measuring its
        # fixed controls. Reserve 16 px per side of the longest single line.
        self.header.activate()
        metrics = self.status.fontMetrics()
        longest = max(
            (
                metrics.horizontalAdvance(f"{WAITING_FOR_POSITION} · {TITLES[k]}")
                for k in self.cfg.enabled
            ),
            default=0,
        )
        fixed = self.header.sizeHint().width() - self.status.sizeHint().width()
        self.setMinimumWidth(max(805, fixed + longest + 32))

    def toggle_capture_panel(self, visible):
        previous = self.cfg.show_capture_panel
        self.cfg.show_capture_panel = visible
        try:
            if not self.offline:
                self.cfg.save()
        except (ValueError, OSError) as error:
            self.cfg.show_capture_panel = previous
            self.info.setText(str(error))
            self.info.show()
        self.sync_capture_panel()

    def sync_capture_panel(self):
        visible = self.cfg.show_capture_panel
        self.capture_panel.setVisible(visible)
        self.panel_toggle.setChecked(visible)
        action = "Hide capture settings" if visible else "Show capture settings"
        self.panel_toggle.setAccessibleName(action)
        self.panel_toggle.setToolTip(action)
        QTimer.singleShot(0, self, self.fit)

    def switch_view(self):
        live = self.map_button.isChecked()
        self.views.setCurrentIndex(int(live))
        self.view_title.setText("Live map" if live else "Recent captures")
        self.map_button.setText("Recent captures" if live else "Live map")
        self.map_button.setIcon(QIcon(glyph("camera" if live else "map")))
        for item in (self.prev, self.next, self.number, self.date):
            item.setVisible(not live)
        if live:
            self.refresh()
        else:
            self.select(0)
            self.fit()

    def connection_status(self, fix):
        kind = ""
        if fix:
            kind = fix.edition or self.engine.detected.get(fix.sim) or fix.sim
            state = "Ready"
        elif not self.cfg.enabled:
            state = "Gallery only"
        else:
            running = [kind for kind in self.engine.detected.values() if kind]
            if len(running) == 1:
                kind = running[0]
                state = WAITING_FOR_POSITION
            else:
                state = "Select a simulator" if running else "Waiting for simulator"
        if self.engine.paused:
            state = "Paused"
        name = TITLES.get(kind, FAMILIES.get(kind, kind))
        return (f"{state} · {name}" if name else state), kind

    def update_shortcut(self, kind):
        active = self.cfg.active("msfs")
        self.shortcut_targets = []
        name = ""
        keys = ""
        text = ""
        if sys.platform == "win32" and active and self.cfg.direct and not kind.startswith("xp"):
            self.shortcut_targets = ["msfs"]
            name = TITLES.get(kind, TITLES[active[0]] if len(active) == 1 else FAMILIES["msfs"])
            keys = self.cfg.shortcut
            text = "Capture shortcut"
            if kind == "msfs2024" or (not kind and active == ["msfs2024"]):
                if self.cfg.msfs2024_capture == "devmode":
                    text = "Prepare DevMode PNG"
                elif self.cfg.msfs2024_capture == "simconnect":
                    text = "Native view shortcut"
        elif kind.startswith("xp") or (not kind and not active and self.cfg.active("xp")):
            editions = self.cfg.active("xp")
            edition = kind if kind in TITLES else editions[0] if len(editions) == 1 else ""
            self.shortcut_targets = [edition] if edition else editions
            keys = self.cfg.xp_shortcuts.get(edition, "")
            name = TITLES.get(edition, FAMILIES["xp"])
            text = f"{name} shortcut"
        self.shortcut.setText(text)
        self.shortcut.setVisible(bool(text))
        self.change_keys.setVisible(bool(self.shortcut_targets))
        self.keycaps.set_sequence(QKeySequence.fromString(keys))
        self.keycaps.setVisible(bool(self.keycaps.keys))
        self.shortcut.setToolTip(f"{name} · {self.keycaps.accessibleName()}" if keys else "")

    def change_shortcut(self):
        if not self.shortcut_targets:
            return
        dialog = ShortcutDialog(self, self.shortcut_targets)
        try:
            if not dialog.exec() or dialog.cfg == self.cfg:
                return
            rebind = dialog.cfg.shortcut != self.cfg.shortcut
            self.cfg = dialog.cfg
            if rebind:
                # SimConnect registers the chord when opening the connection.
                self.restart()
            else:
                self.engine.config = self.cfg
                self.state = ""
                self.refresh()
        finally:
            dialog.deleteLater()

    def refresh(self):
        fix = self.engine.positions.nearest(self.cfg.sim)
        first = not self.map.track.points
        session = (self.generation, self.engine.positions.sessions.get(fix.sim, 0)) if fix else None
        if self.map.track.update(fix, session):
            self.map.update()
        if first and fix and not self.map_button.isChecked():
            self.map_button.setChecked(True)
            self.switch_view()
        text, kind = self.connection_status(fix)
        if text != self.state:
            self.state = text
            self.status.setText(text)
            self.update_shortcut(kind)
            color = "#f2a544" if self.engine.paused else "#41b68c" if fix else "#8597aa"
            self.dot.setStyleSheet(f"background:{color};border-radius:4px;")
            self.traystate.setText(text)
            self.tray.setToolTip("GeoShottr · " + text)
            self.tray.setIcon(icon_for(self.engine.paused, bool(fix)))
            self.pause_button.setIcon(QIcon(glyph("resume" if self.engine.paused else "pause")))
            action = "Resume" if self.engine.paused else "Pause"
            self.pause_button.setText(action)
            self.pause_button.setAccessibleName(action)
            self.pause_button.setToolTip(action)
            self.traypause.setText(tray_commands(self.engine.paused)["toggle"])
        self.info.setVisible(bool(self.info.text()))
        self.retry.setVisible(bool(self.engine.retry_job))
        shown = fix if self.map_button.isChecked() or not self.history else self.history[self.index][1]
        self.flight_label.setText(aircraft(shown.tail, shown.flight) if shown else "")
        self.flight_label.setVisible(bool(shown))
        with self.engine.flights.lock:
            leg = self.engine.flights.legs.get(fix.leg) if fix else None
            route = ""
            if leg and leg.origin and leg.destination:
                route = f"{leg.origin} → {leg.destination}"
            elif leg and leg.origin:
                route = f"From {leg.origin}"
            elif leg and leg.destination:
                route = f"To {leg.destination}"
        self.active_route.setText(route)
        self.active_route.setToolTip("Current flight")
        self.active_route.setVisible(bool(route) and not self.route.text().startswith(route))
        if self.map_button.isChecked():
            place = lookup(round(fix.lat, 3), round(fix.lon, 3)) if fix and self.cfg.places else ""
            self.location.setVisible(bool(place))
            self.place.setText(place)
            self.geo.setText(
                fix.display(self.cfg.feet) if fix else "Connect a simulator to start tracking."
            )
        elif not self.history:
            self.geo.setText(fix.display(self.cfg.feet) if fix else "")
        self.geo.setVisible(bool(self.geo.text()))
        if (
            not self.has_tray()
            and not self.isVisible()
            and not self.exiting
            and not self.offline
            and not self.setting_up
            and not QApplication.activeModalWidget()
        ):
            self.show()

    def consume(self, generation, kind, value):
        if generation != self.generation or self.exiting:
            return
        if kind == "relocated":
            old, new = value
            self.history = deque(
                (
                    (new / path.name if path.parent == old else path, fix, size)
                    for path, fix, size in self.history
                ),
                maxlen=self.cfg.history,
            )
            self.select(0)
        if kind in ("error", "native"):
            self.info.setText("   " + value)
        if kind == "saved":
            self.info.clear()
            self.history.appendleft(value)
            self.index = 0
            self.select(0)
            if self.cfg.notify and self.tray.isVisible():
                self.tray.showMessage("GeoShottr", "Saved with GPS")
            if self.cfg.sound:
                QApplication.beep()
        self.refresh()

    def clear(self):
        self.history.clear()
        self.index = 0
        self.select(0)

    def select(self, delta):
        self.hint.setText(
            {
                "png": "Lossless PNG · full resolution",
                "both": "Lossless PNG + Apple Photos JPEG",
                "jpeg": "Apple Photos · lossy SDR",
            }[self.cfg.mode]
        )
        count = len(self.history)
        for arrow in (self.prev, self.next):
            arrow.setVisible(count > 1 and not self.map_button.isChecked())
        self.prev.setEnabled(self.index + delta < count - 1)
        self.next.setEnabled(self.index + delta > 0)
        self.number.setText("0 shots")
        if not count:
            self.location.hide()
            self.photo.clear()
            self.onboarding.show()
            self.help_text.setText(
                "Open Gallery to browse your saved photos."
                if not self.cfg.enabled
                else "Take a screenshot in the simulator to get started."
                if self.cfg.folders or (self.cfg.direct and self.cfg.active("msfs"))
                else "Choose a screenshot folder in Settings."
            )
            self.date.setText("This session")
            self.pixmap = QPixmap()
            self.refresh()
            return
        self.onboarding.hide()
        self.index = max(0, min(count - 1, self.index + delta))
        path, fix, (w, h) = self.history[self.index]
        self.number.setText(f"{self.index + 1} / {count}")
        place = lookup(fix.lat, fix.lon) if self.cfg.places else ""
        self.place.setText(place)
        self.location.setVisible(bool(place))
        self.flight_label.setText(aircraft(fix.tail, fix.flight))
        self.flight_label.show()
        self.geo.setText(fix.display(self.cfg.feet).replace("    ", "   ·   "))
        self.geo.show()
        self.date.setText(
            f"{w} × {h}   {path.suffix[1:].upper()}     /     "
            + fix.utc.astimezone().strftime("%b %d   %H:%M:%S")
        )
        future = self.pool.submit(thumbnail, path)
        future.add_done_callback(
            lambda f: (
                self.photo_ready.emit(path, f.result())
                if not f.cancelled() and not self.exiting
                else None
            )
        )
        if self.map_button.isChecked():
            self.refresh()

    def display(self, path, image):
        if self.history and self.history[self.index][0] == path:
            self.pixmap = QPixmap.fromImage(image)
            if self.pixmap.isNull():
                self.photo.setText("Preview unavailable")
            else:
                self.fit()

    def fit(self):
        if not self.pixmap.isNull():
            self.photo.setPixmap(
                self.pixmap.scaled(
                    self.photo.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "photo"):
            self.fit()

    def quick_change(self):
        cfg = deepcopy(self.cfg)
        cfg.mode = self.mode.currentData()
        cfg.feet = self.unit.currentData()
        cfg.sim = self.sim.currentData()
        try:
            if not self.offline:
                cfg.save()
        except (ValueError, OSError) as error:
            self.info.setText(str(error))
            self.sync()
            return
        changed = cfg.sim != self.cfg.sim
        self.cfg = cfg
        if changed:
            self.restart()
        else:
            self.engine.config = cfg
        self.select(0)

    def sync(self):
        self.sim.blockSignals(True)
        self.sim.clear()
        for code, title in sim_options(self.cfg).items():
            self.sim.addItem(title, code)
        self.sim.setEnabled(len(self.cfg.enabled) > 1)
        for field, value in (
            (self.sim, self.cfg.sim),
            (self.mode, self.cfg.mode),
            (self.unit, self.cfg.feet),
        ):
            field.blockSignals(True)
            field.setCurrentIndex(field.findData(value))
            field.blockSignals(False)
        self.sim.updateGeometry()  # The blocked selection signal normally resizes the dropdown.

    def preferences(self):
        dialog = Preferences(self.cfg, self)
        if dialog.exec() or dialog.toolbar_changed:
            self.cfg = dialog.cfg
            theme(self.cfg)
            if not self.offline:
                self.updater.configure(self.cfg.updates)
            self.sync()
            self.restart()
            self.select(0)
        dialog.deleteLater()

    def first_run(self):
        dialog = Tour(self.cfg)
        completed = dialog.exec()
        self.setting_up = False
        if self.exiting:
            return
        if completed:
            self.cfg = dialog.cfg
        if completed or not self.cfg.tour_done:
            self.cfg.tour_done = True
            try:
                self.cfg.save()
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Could not save setup", str(exc))
        self.sync()
        self.restart()
        self.select(0)
        self.restore()

    def diagnostic(self):
        d = QDialog(self)
        d.setWindowTitle("Diagnostics · review before saving")
        d.resize(620, 440)
        content = QVBoxLayout(d)
        report = QPlainTextEdit()
        report.setReadOnly(True)

        def run():
            try:
                data = diagnostics.self_test(self.cfg)
            except Exception as exc:
                data = "Self-test failed · " + type(exc).__name__
            report.setPlainText(data + "\n\n" + "\n".join(diagnostics.recent))

        def save():
            dest = QFileDialog.getSaveFileName(d, "Export diagnostics", "GeoShottr-report.txt")[0]
            if dest:
                Path(dest).write_text(report.toPlainText(), "utf8")

        content.addWidget(report)
        content.addWidget(
            row(
                button("Run self-test", run),
                button(
                    "Open logs", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.LOGS)))
                ),
                button("Export diagnostics", save),
            )
        )
        run()
        d.exec()

    def closeEvent(self, event):
        if self.cfg.tray and self.has_tray() and self.tray.isVisible() and not self.exiting:
            event.ignore()
            self.hide()
        else:
            self.quit()

    def quit(self):
        self.exiting = True
        QApplication.quit()

    def finish(self):
        self.exiting = True
        self.timer.stop()
        self.engine.shutdown()
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.tray.hide()
        error = self.updater.finish()
        if error:
            QMessageBox.warning(None, "Update failed", error)


def main():
    if "--self-test" in sys.argv:
        result = diagnostics.self_test()
        if sys.stdout:
            print(result)
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("GeoShottr")
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(artwork())
    app.setStyle("Fusion")
    cfg = config.load(at_launch="--setup" not in sys.argv and "--remove-addons" not in sys.argv)
    theme(cfg)
    if "--remove-addons" in sys.argv:
        from . import addons, startup

        # The Windows uninstaller removes only its own login entry, even in silent mode.
        if cfg.startup and sys.platform != "win32":
            startup.configure(False)
        if addons.registered():
            Setup(uninstall=True).exec()
        return 0
    if "--ui-test" in sys.argv:
        w = Window(config.Settings(), offline=True)
        w.show()
        QTimer.singleShot(400, app.quit)
        app.exec()
        w.finish()
        return 0
    import hashlib

    name = "geoshottr-" + hashlib.sha256(str(config.DATA).encode()).hexdigest()[:16]
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(500):
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(name)
    if not server.listen(name):
        return 1
    listener = diagnostics.start()
    app.setQuitOnLastWindowClosed(False)
    window = Window(cfg, setting_up="--setup" in sys.argv)

    def restore():
        incoming = server.nextPendingConnection()
        if incoming:
            incoming.close()
        window.restore()

    server.newConnection.connect(restore)
    app.aboutToQuit.connect(window.finish)
    if not window.setting_up and (not cfg.minimized or not window.has_tray()):
        window.show()

    def welcome():
        if window.setting_up and not window.exiting:
            window.first_run()
        if "--gallery" in sys.argv and not window.exiting:
            window.gallery()

    QTimer.singleShot(100, window, welcome)
    try:
        return app.exec()
    finally:
        listener.stop()


if __name__ == "__main__":
    raise SystemExit(main())
