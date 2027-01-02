"""Optional, read-only SimBrief connection and local flight review."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import simbrief_account
from .controls import Dropdown, text_style
from .dialogs import button, combo, row
from .domain import identifier
from .flights import Leg, airport, code, copy_group, parse_plan, recent

MODES = {"manual": "Review manually", "auto": "Automatic folders", "off": "Off"}


class Dispatch(QObject):
    result = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None

    def cancel(self):
        if self.reply:
            reply, self.reply = self.reply, None
            reply.abort()
            reply.deleteLater()

    def fetch(self, pilot, username=""):
        self.cancel()
        try:
            account = simbrief_account(pilot, username)
        except ValueError:
            account = None
        if not account:
            self.result.emit(None)
            return
        query = urlencode([account, ("client", "GeoShottr"), ("json", "v2")], quote_via=quote)
        url = QUrl.fromEncoded(("https://www.simbrief.com/api/xml.fetcher.php?" + query).encode())
        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        reply = self.network.get(request)
        self.reply = reply
        reply.downloadProgress.connect(
            lambda n, total: reply.abort() if max(n, total) > 12000000 else None
        )
        reply.finished.connect(lambda: self.complete(reply))

    def complete(self, reply: QNetworkReply):
        if reply is not self.reply:
            return
        self.reply = None
        plan = None
        if (
            reply.error() == QNetworkReply.NetworkError.NoError
            and reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 200
        ):
            try:
                plan = parse_plan(reply.readAll().data())
            except (ValueError, RecursionError):
                pass
        reply.deleteLater()
        self.result.emit(plan)


class FlightOptions(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.client = Dispatch(self)
        self.client.result.connect(self.tested)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        title = QLabel("Flight Folders")
        text_style(title, "section")
        layout.addWidget(title)
        summary = QLabel(
            "Group screenshots from one flight in a folder named for its departure and arrival "
            "airports, like KATL → KJFK."
        )
        summary.setWordWrap(True)
        text_style(summary, "muted")
        layout.addWidget(summary)
        self.mode = combo(MODES, cfg.grouping)
        layout.addWidget(self.mode)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        text_style(self.hint, "muted")
        layout.addWidget(self.hint)
        form = QFormLayout()
        self.tail = QLineEdit()
        self.tail.setPlaceholderText("Optional · used only when registration is unavailable")
        self.tail.setMaxLength(20)
        form.addRow("Fallback tail number", self.tail)
        layout.addLayout(form)
        layout.addSpacing(4)
        title = QLabel("SimBrief")
        text_style(title, "section")
        layout.addWidget(title)
        account = QFormLayout()
        self.username = QLineEdit()
        self.username.setMaxLength(100)
        self.username.setPlaceholderText("Navigraph alias")
        account.addRow("Username", self.username)
        self.pilot = QLineEdit()
        self.pilot.setMaxLength(12)
        self.pilot.setPlaceholderText("1–7 digits")
        account.addRow("Pilot ID", self.pilot)
        layout.addLayout(account)
        note = QLabel(
            "Enter either or both. GeoShottr uses your Pilot ID first and requests your latest "
            "plan on save, launch and refresh."
        )
        note.setWordWrap(True)
        text_style(note, "muted")
        layout.addWidget(note)
        self.test = button("Test connection", self.connect_plan)
        self.disconnect_button = button("Disconnect", self.disconnect_account)
        self.status = QLabel()
        text_style(self.status, "muted")
        self.status.setWordWrap(True)
        actions = QHBoxLayout()
        actions.addWidget(self.test)
        actions.addWidget(self.disconnect_button)
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)
        layout.addStretch()
        self.mode.currentIndexChanged.connect(self.explain)
        self.pilot.textChanged.connect(self.reset)
        self.username.textChanged.connect(self.reset)
        self.fill(cfg)

    def fill(self, cfg):
        self.mode.setCurrentIndex(self.mode.findData(cfg.grouping))
        self.tail.setText(cfg.fallback_tail)
        self.pilot.setText(cfg.pilot_id)
        self.username.setText(cfg.simbrief_username)
        self.explain()
        self.reset()

    def explain(self):
        self.hint.setText(
            {
                "manual": "Save to your usual output folder. Select recent shots in Flights to make a separate route folder.",
                "auto": "Save straight into one folder per flight. The folder name updates after landing. Unidentified airports stay marked unknown.",
                "off": "Save in the usual output folder without recording sessions. Aircraft details still go into EXIF.",
            }[self.mode.currentData()]
        )

    def apply(self, cfg):
        cfg.grouping = self.mode.currentData()
        cfg.fallback_tail = self.tail.text().strip().upper()
        cfg.pilot_id = self.pilot.text().strip()
        cfg.simbrief_username = self.username.text().strip()

    def disconnect_account(self):
        self.pilot.clear()
        self.username.clear()

    def reset(self):
        self.client.cancel()
        self.disconnect_button.setEnabled(bool(self.pilot.text() or self.username.text()))
        try:
            account = simbrief_account(self.pilot.text(), self.username.text())
        except ValueError as error:
            self.test.setEnabled(False)
            self.status.setText(str(error))
            return
        self.test.setEnabled(bool(account))
        self.status.setText(
            "Using Pilot ID"
            if account and self.username.text().strip() and self.pilot.text().strip()
            else ""
        )

    def connect_plan(self):
        self.test.setEnabled(False)
        self.status.setText("Connecting…")
        self.client.fetch(self.pilot.text(), self.username.text())

    def tested(self, plan):
        self.test.setEnabled(True)
        self.status.setText(
            f"Connected   ·   {plan.origin} → {plan.destination}"
            if plan
            else "Check your SimBrief details and latest dispatch."
        )


def library_sessions(items):
    """Offer editable time groups for older exports which predate flight tracking."""
    groups: list[Leg] = []
    last = 0
    for path, stamp in sorted(items, key=lambda p: p[1], reverse=True):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        if not groups or last - stamp > 5400:
            groups.append(Leg("", stamp, "Gallery"))
        groups[-1].files.append(str(path))
        groups[-1].started = last = stamp
    for leg in groups:
        leg.files.reverse()
    return groups


def suggest(leg):
    from .gallery import description

    for i, key in ((0, "origin"), (-1, "destination")):
        if i == -1 and len(leg.files) < 2:
            break
        try:
            _, photo = description(Path(leg.files[i]))
        except (OSError, ValueError):
            continue
        if photo.position and photo.metres is not None:
            setattr(leg, key, airport(*photo.position, photo.metres, None))
        if i == 0:
            leg.tail, leg.flight = photo.tail, photo.flight


class Flights(QDialog):
    def __init__(self, cfg, book, parent=None, items=None):
        super().__init__(parent)
        self.setWindowTitle("Flights · GeoShottr")
        self.resize(676, 552)
        self.cfg = cfg
        self.book = book
        self.pool = ThreadPoolExecutor(1)
        self.job = None
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.check_copy)
        self.finished.connect(lambda: self.pool.shutdown(wait=False))
        self.output = None
        self.live = {}
        self.plan = book.plan if book else None
        if items is not None:
            self.legs = library_sessions(items)
            if len(self.legs) > 1:
                self.legs.append(
                    Leg(
                        "",
                        self.legs[-1].started,
                        "All visible",
                        files=[f for leg in reversed(self.legs) for f in leg.files],
                    )
                )
        else:
            self.legs = []
            if book:
                with book.lock:
                    for sim, track in book.active.items():
                        self.live[track.leg.key] = sim
                        self.legs.append(replace(track.leg, files=track.leg.files.copy()))
            self.legs.extend(leg for leg in recent() if leg.key not in self.live)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        heading = QLabel("Flights")
        text_style(heading, "title")
        self.split = button("Start new flight", self.new_flight)
        top = QHBoxLayout()
        top.addWidget(heading)
        top.addStretch()
        top.addWidget(self.split)
        layout.addLayout(top)
        self.session = Dropdown()
        for leg in self.legs:
            prefix = "Current   ·   " if leg.key in self.live else ""
            self.session.addItem(
                f"{prefix}{datetime.fromtimestamp(leg.started):%b %d, %Y   %H:%M}   ·   {leg.sim}   ·   {len(leg.files)} photos"
                + (f"   ·   {leg.route}" if leg.key else "")
            )
        layout.addWidget(self.session)
        form = QFormLayout()
        self.start, self.end, self.reg, self.number = [QLineEdit() for _ in range(4)]
        for widget, placeholder, limit in (
            (self.start, "Departure", 12),
            (self.end, "Arrival", 12),
            (self.reg, "Tail number", 20),
            (self.number, "e.g. DAL185", 12),
        ):
            widget.setMaxLength(limit)
            widget.setPlaceholderText(placeholder)
            widget.setAccessibleName(placeholder)
            widget.textChanged.connect(self.preview)
        self.number.setAccessibleName("Flight number, optional")
        form.addRow("Route", row(self.start, QLabel("→"), self.end))
        form.addRow("Aircraft", row(self.reg, self.number))
        layout.addLayout(form)
        self.apply_live = button("Use for current flight", self.use_current)
        self.use_plan = button(
            f"Use SimBrief   {self.plan.origin} → {self.plan.destination}"
            if self.plan
            else "No SimBrief plan",
            self.from_plan,
        )
        self.use_plan.setEnabled(bool(self.plan))
        self.use_plan.setVisible(bool(self.plan))
        self.buttons = row(self.use_plan, self.apply_live)
        layout.addWidget(self.buttons)
        self.list = QListWidget()
        self.list.setObjectName("flightShots")
        self.list.setAlternatingRowColors(False)
        self.list.setSpacing(2)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        layout.addWidget(self.list, 1)
        self.list.itemChanged.connect(self.preview)
        self.name = QLabel()
        text_style(self.name, "section")
        layout.addWidget(self.name)
        self.note = QLabel(
            "Only checked photos are copied. The source files and their edits stay in place."
        )
        self.note.setWordWrap(True)
        text_style(self.note, "muted")
        layout.addWidget(self.note)
        self.cancel = button("Close", self.reject)
        self.copy = button("Create flight folder", self.create_group, True)
        self.all = button("Select all", lambda: self.select(True))
        self.none = button("Clear", lambda: self.select(False))
        actions = QHBoxLayout()
        actions.addWidget(self.all)
        actions.addWidget(self.none)
        actions.addStretch()
        actions.addWidget(self.cancel)
        actions.addWidget(self.copy)
        layout.addLayout(actions)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.session.currentIndexChanged.connect(self.load)
        self.load()

    def load(self):
        if not self.legs:
            self.session.blockSignals(True)
            self.session.addItem("No recent flights")
            self.session.blockSignals(False)
            self.session.setEnabled(False)
            for widget in (self.start, self.end, self.reg, self.number, self.all, self.none):
                widget.setEnabled(False)
            self.split.hide()
            self.buttons.hide()
            self.name.setText("Capture a flight or select Group Flight in Gallery.")
            self.note.setText("Older PNG and JPEG screenshots can be grouped from Gallery.")
            self.copy.setEnabled(False)
            return
        self.leg = self.legs[self.session.currentIndex()]
        self.selected_aircraft = self.leg.aircraft
        self.note.setText(
            "Only checked photos are copied. The source files and their edits stay in place."
            if self.leg.key
            else "Suggested by capture time. Confirm the route and registration before copying. Originals stay in place."
        )
        if not self.leg.key and self.leg.sim != "All visible":
            suggest(self.leg)
        current = self.leg.key in self.live
        self.split.setVisible(current)
        self.apply_live.setVisible(current)
        self.buttons.setVisible(current or bool(self.plan))
        self.start.setText(self.leg.origin)
        self.end.setText(self.leg.destination)
        self.reg.setText(self.leg.tail or self.cfg.fallback_tail)
        self.number.setText(self.leg.flight)
        self.list.blockSignals(True)
        self.list.clear()
        for file in self.leg.files:
            path = Path(file)
            available = path.is_file() and not path.is_symlink()
            item = QListWidgetItem(path.name if available else "Missing   ·   " + path.name)
            item.setToolTip(file)
            item.setData(Qt.ItemDataRole.UserRole, path)
            if available:
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.preview()

    def select(self, yes):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsEnabled:
                item.setCheckState(Qt.CheckState.Checked if yes else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        self.preview()

    def selected(self):
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for i in range(self.list.count())
            if (item := self.list.item(i)).checkState() == Qt.CheckState.Checked
        ]

    def fields(self):
        leg = replace(self.leg, aircraft=self.selected_aircraft)
        for widget, name, clean in (
            (self.start, "origin", code),
            (self.end, "destination", code),
            (self.reg, "tail", identifier),
            (self.number, "flight", identifier),
        ):
            value = widget.text().strip()
            if value and not clean(value):
                raise ValueError(
                    "Check "
                    + widget.placeholderText().lower()
                    + ". Use airport codes and aircraft identifiers."
                )
            setattr(leg, name, clean(value))
        return leg

    def preview(self):
        if not self.legs:
            return
        try:
            leg = self.fields()
        except ValueError as exc:
            self.name.setText(str(exc))
            self.copy.setEnabled(False)
            self.apply_live.setEnabled(False)
            return
        self.apply_live.setEnabled(True)
        count = len(self.selected())
        self.name.setText(leg.name)
        self.copy.setText(f"Copy {count} to flight folder")
        self.copy.setToolTip(self.cfg.dest or "Next to the selected screenshots")
        self.copy.setEnabled(count > 0)

    def from_plan(self):
        if not self.plan:
            return
        self.selected_aircraft = self.plan.aircraft or self.leg.aircraft
        self.start.setText(self.plan.origin)
        self.end.setText(self.plan.destination)
        if self.plan.tail:
            self.reg.setText(self.plan.tail)
        self.number.setText(self.plan.flight)

    def use_current(self):
        new = self.fields()
        with self.book.lock:
            track = self.book.active.get(self.live[new.key])
            if not track or track.leg.key != new.key:
                self.note.setText("The flight changed. Reopen Flights to review it.")
                return
            track.manual = True
            track.plan = None
            track.leg.origin, track.leg.destination = new.origin, new.destination
            track.leg.tail, track.leg.flight = new.tail, new.flight
            track.leg.aircraft = new.aircraft
            if track.leg.files:
                self.book.pending.add(new.key)
        self.accept()

    def new_flight(self):
        self.book.split(self.live[self.leg.key])
        self.accept()

    def create_group(self):
        files = self.selected()
        root = Path(self.cfg.dest) if self.cfg.dest else files[0].parent
        self.job = self.pool.submit(copy_group, self.fields(), files, root)
        self.setEnabled(False)
        self.poll.start(60)

    def reject(self):
        if not self.job:
            super().reject()

    def check_copy(self):
        if not self.job or not self.job.done():
            return
        self.poll.stop()
        self.setEnabled(True)
        job, self.job = self.job, None
        try:
            self.output = job.result()
        except Exception:
            QMessageBox.warning(
                self,
                "Flight folder",
                "Couldn’t copy these photos. Check disk space, permissions and image metadata. The originals are unchanged.",
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output)))
        self.accept()
