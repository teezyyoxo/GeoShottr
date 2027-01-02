"""Flight inference from sparse simulator observations. Never store a GPS track."""

import json
import math
import re
import time
import uuid
import zipfile
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from threading import RLock

from . import ROOT, config
from .diagnostics import log
from .domain import Fix, aircraft_name, identifier
from .export import flight_copy


def distance(lat, lon, y, x):
    return 111.2 * math.hypot(lat - y, ((lon - x + 180) % 360 - 180) * math.cos(math.radians(lat)))


@lru_cache(maxsize=10)
def airfields(band):
    with zipfile.ZipFile(ROOT / "data/airports.zip") as db:
        try:
            return json.loads(db.read(str(band)))
        except KeyError:
            return []


@lru_cache(maxsize=256)
def airport(lat, lon, metres, ground):
    if ground is False:
        return ""
    best, code = math.inf, ""
    try:
        for band in range(math.floor(lat - 0.05), math.floor(lat + 0.05) + 1):
            for y, x, elev, radius, name in airfields(band):
                if abs(y - lat) > 0.05:
                    continue
                if elev is None and ground is None:
                    continue
                if elev is not None and abs(elev - metres) > (95 if ground else 12):
                    continue
                km = distance(lat, lon, y, x)
                if km < best and km <= (radius if ground else min(radius, 1.5)):
                    best, code = km, name
    except (OSError, ValueError, zipfile.BadZipFile):
        log.warning("stage=flight airport index unavailable")
    return code


def code(value):
    value = value.strip().upper()
    return value if re.fullmatch("[A-Z0-9][A-Z0-9-]{1,11}", value) else ""


@dataclass(frozen=True)
class Plan:
    origin: str
    destination: str
    flight: str = ""
    tail: str = ""
    generated: int = 0
    aircraft: str = ""

    def matches(self, leg):
        # A stale dispatch, or a different aircraft at the same airport, is not a flight match.
        if not -900 <= time.time() - self.generated <= 86400:
            return False
        if (
            leg.origin
            and leg.origin != self.origin
            or leg.destination
            and leg.destination != self.destination
        ):
            return False
        if self.tail and leg.tail and self.tail != leg.tail:
            return False
        number = re.sub("^[A-Z]+", "", self.flight)
        if leg.flight and self.flight and leg.flight not in (number, self.flight):
            return False
        return bool(
            leg.origin == self.origin
            or (leg.flight and leg.flight in (number, self.flight))
            or (leg.tail and leg.tail == self.tail)
        )


def parse_plan(payload):
    data = json.loads(payload)

    def text(section, key):
        values = data.get(section) if isinstance(data, dict) else None
        val = values.get(key) if isinstance(values, dict) else None
        return str(val).strip() if isinstance(val, (str, int)) else ""

    start, end = code(text("origin", "icao_code")), code(text("destination", "icao_code"))
    if not start or not end:
        raise ValueError("No route in dispatch")
    flight = identifier(text("general", "flight_number"), 12)
    airline = identifier(text("general", "icao_airline"), 3)
    if flight and flight[0].isdigit():
        flight = identifier(airline + flight, 12)
    generated = text("times", "generated")
    return Plan(
        start,
        end,
        flight,
        identifier(text("aircraft", "reg")),
        int(generated) if generated.isdecimal() and len(generated) <= 12 else 0,
        next(
            (
                value
                for key in ("name", "icao_code", "icaocode", "icao")
                if (value := aircraft_name(text("aircraft", key)))
            ),
            "",
        ),
    )


@dataclass
class Leg:
    key: str
    started: float
    sim: str
    origin: str = ""
    destination: str = ""
    tail: str = ""
    flight: str = ""
    files: list[str] = field(default_factory=list)
    folder: str = ""
    prior: list[str] = field(default_factory=list)
    aircraft: str = ""

    @property
    def route(self):
        return f"{code(self.origin) or 'Unknown departure'} → {code(self.destination) or 'Unknown arrival'}"

    @property
    def name(self):
        return f"{self.route} · {datetime.fromtimestamp(self.started):%Y-%m-%d %H%M}"


@dataclass
class Track:
    leg: Leg
    last: Fix
    airborne: bool = False
    air_since: float | None = None
    ground_since: float | None = None
    last_field: str = ""
    landed: bool = False
    plan: Plan | None = None
    manual: bool = False
    reported_tail: str = ""
    reported_flight: str = ""

    def changed(self, fix):
        elapsed = fix.at - self.last.at
        return (
            self.last.edition != fix.edition
            or elapsed < 0
            or elapsed > 1800
            or distance(fix.lat, fix.lon, self.last.lat, self.last.lon) > max(8, elapsed * 0.5)
            or (fix.tail and self.reported_tail and fix.tail != self.reported_tail)
            or (fix.flight and self.reported_flight and fix.flight != self.reported_flight)
        )

    def update(self, fix, available):
        leg = self.leg
        self.last = fix
        self.reported_tail = fix.tail or self.reported_tail
        self.reported_flight = fix.flight or self.reported_flight
        nearby = airport(round(fix.lat, 4), round(fix.lon, 4), round(fix.metres), fix.on_ground)
        grounded = fix.on_ground if fix.on_ground is not None else bool(nearby)
        if grounded:
            self.air_since = None
            if self.ground_since is None or nearby != self.last_field:
                self.ground_since = fix.at
                self.last_field = nearby
            if self.airborne:
                # Ignore a touch-and-go. Keep a single leg through a circuit.
                if fix.at - self.ground_since >= 20:
                    self.landed = True
                    if nearby and not self.manual:
                        leg.destination = nearby
            elif nearby and not self.manual:
                leg.origin = nearby
        else:
            self.ground_since = None
            if self.air_since is None:
                self.air_since = fix.at
            if fix.at - self.air_since >= 5:
                self.airborne = True
        if not self.manual:
            observed = replace(leg, tail=self.reported_tail, flight=self.reported_flight)
            if self.plan and (
                (leg.origin and leg.origin != self.plan.origin)
                or (self.reported_tail and self.plan.tail and self.plan.tail != self.reported_tail)
                or (
                    self.reported_flight
                    and self.plan.flight
                    and self.reported_flight
                    not in (self.plan.flight, re.sub("^[A-Z]+", "", self.plan.flight))
                )
            ):
                if not self.landed:
                    leg.destination = ""
                self.plan = None
            if available and available.matches(observed):
                self.plan = available
            if self.plan:
                leg.origin = leg.origin or self.plan.origin
                leg.destination = leg.destination or self.plan.destination
            leg.tail = self.reported_tail or (self.plan.tail if self.plan else "")
            leg.flight = (self.plan.flight if self.plan else "") or self.reported_flight
            leg.aircraft = (self.plan.aircraft if self.plan else "") or fix.aircraft
        else:
            leg.tail = leg.tail or self.reported_tail
            leg.aircraft = leg.aircraft or fix.aircraft
            if self.landed and not leg.destination:
                leg.destination = nearby
            if not self.airborne and not leg.origin:
                leg.origin = nearby


def new_folder(root, leg):
    root.mkdir(parents=True, exist_ok=True)
    for i in range(10000):
        folder = root / (leg.name + (f" ({i})" if i else ""))
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise ValueError("Too many matching flight folders")


def recent():
    entries = []
    for path in (config.DATA / "flights").glob("*.json"):
        try:
            leg = Leg(**json.loads(path.read_text("utf8")))
            if (
                leg.key == path.stem
                and isinstance(leg.files, list)
                and all(isinstance(f, str) for f in leg.files)
            ):
                _ = leg.name
                entries.append(leg)
        except (OSError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    return sorted(entries, key=lambda entry: entry.started, reverse=True)


def save(leg):
    config.atomic(config.DATA / "flights" / (leg.key + ".json"), asdict(leg))


class FlightBook:
    def __init__(self, cfg, emit):
        self.cfg = cfg
        self.emit = emit
        self.lock = RLock()
        self.active: dict[str, Track] = {}
        self.legs: dict[str, Leg] = {}
        self.pending: set[str] = set()
        self.deferred: set[str] = set()
        self.plan: Plan | None = None
        self.busy = 0
        self.viewing = False
        self.owned: dict[str, tuple[int, int]] = {}

    def resume(self, previous):
        # Settings restarts the capture workers. Keep the same flight through cosmetic changes.
        self.active = previous.active
        self.legs = previous.legs
        self.owned = previous.owned
        self.pending = previous.pending
        self.deferred = previous.deferred

    def new(self, fix, origin=""):
        leg = Leg(uuid.uuid4().hex, fix.utc.timestamp(), fix.edition or fix.sim, origin=origin)
        self.legs[leg.key] = leg
        self.active[fix.sim] = track = Track(leg, fix)
        return track

    def split(self, sim):
        with self.lock:
            self.active.pop(sim, None)

    def observe(self, fix):
        if self.cfg.grouping == "off":
            # A matched dispatch can supply metadata without keeping a flight history.
            plan = self.plan
            if plan and plan.matches(Leg("", 0, fix.sim, tail=fix.tail, flight=fix.flight)):
                return replace(
                    fix,
                    origin=plan.origin,
                    destination=plan.destination,
                    tail=fix.tail or plan.tail or self.cfg.fallback_tail,
                    flight=plan.flight or fix.flight,
                    aircraft=plan.aircraft or fix.aircraft,
                )
            return replace(fix, tail=fix.tail or self.cfg.fallback_tail)
        with self.lock:
            track = self.active.get(fix.sim)
            if not track or track.changed(fix):
                track = self.new(fix)
            elif track.landed and (
                fix.on_ground is False
                or (
                    fix.on_ground is None
                    and not airport(round(fix.lat, 4), round(fix.lon, 4), round(fix.metres), None)
                )
            ):
                track = self.new(fix, track.leg.destination)
            leg = track.leg
            before = (leg.origin, leg.destination, leg.tail, leg.flight, leg.aircraft)
            track.update(fix, self.plan)
            if not leg.tail:
                leg.tail = self.cfg.fallback_tail
            if leg.files and before != (
                leg.origin,
                leg.destination,
                leg.tail,
                leg.flight,
                leg.aircraft,
            ):
                self.pending.add(leg.key)
            return replace(
                fix,
                tail=leg.tail,
                flight=leg.flight,
                leg=leg.key,
                aircraft=leg.aircraft,
                origin=leg.origin,
                destination=leg.destination,
            )

    def begin(self, fix, root):
        with self.lock:
            leg = self.legs.get(fix.leg)
            if leg and self.cfg.grouping == "auto":
                try:
                    if not leg.folder:
                        folder = new_folder(root, leg)
                        stat = folder.stat()
                        self.owned[leg.key] = (stat.st_dev, stat.st_ino)
                        leg.folder = str(folder)
                    folder = Path(leg.folder)
                    stat = folder.stat()
                    if folder.is_symlink() or self.owned.get(leg.key) != (stat.st_dev, stat.st_ino):
                        raise OSError("Folder changed")
                    root = folder
                except (OSError, ValueError):
                    self.emit("error", "Flight folder unavailable. Saving in the output folder.")
            self.busy += 1
            return root

    def record(self, fix, path):
        with self.lock:
            leg = self.legs.get(fix.leg)
            if leg:
                leg.files.append(str(path))
                self.pending.add(leg.key)

    def finish(self):
        with self.lock:
            self.busy -= 1
        self.flush()

    def flush(self):
        with self.lock:
            if self.busy:
                return
            if not self.viewing:
                self.pending.update(self.deferred)
                self.deferred.clear()
            for key in list(self.pending):
                leg = self.legs[key]
                try:
                    if leg.folder and not Path(leg.folder).name.startswith(leg.name):
                        if self.viewing:
                            self.deferred.add(key)
                        else:
                            try:
                                self.rename(leg)
                            except OSError:
                                self.emit(
                                    "error",
                                    "Couldn’t rename the flight folder. Captures remain in place.",
                                )
                    save(leg)
                    self.pending.discard(key)
                except OSError:
                    log.warning("stage=flight save or folder rename failed")
                    self.emit(
                        "error", "Flight details couldn’t be saved. Your captures are still available."
                    )
                    self.pending.discard(key)

    def rename(self, leg):
        # Only a folder created in this process, with precisely our files, can change names.
        old = Path(leg.folder)
        st = old.stat()
        if old.is_symlink() or (st.st_dev, st.st_ino) != self.owned.get(leg.key) or not st.st_ino:
            raise OSError("Unrecognized flight folder")
        if set(old.iterdir()) != set(map(Path, leg.files)):
            raise OSError("Flight folder contents changed")
        for i in range(10000):
            target = old.with_name(leg.name + (f" ({i})" if i else ""))
            if not target.exists():
                old.rename(target)
                leg.prior.append(str(old))
                leg.folder = str(target)
                leg.files = [str(target / Path(p).name) for p in leg.files]
                self.emit("relocated", (old, target))
                return


def copy_group(leg, files, root):
    if not files:
        raise ValueError("Choose one or more photos.")
    group = replace(leg, key=uuid.uuid4().hex, files=[], prior=[])
    folder = new_folder(root, leg)
    group.folder = str(folder)
    try:
        for file in files:
            result = flight_copy(
                file,
                folder,
                leg.tail,
                leg.flight,
                origin=leg.origin,
                destination=leg.destination,
                aircraft=leg.aircraft,
                simulator=leg.sim,
            )
            group.files.append(str(result))
        save(group)
    except Exception:
        for output in group.files:
            Path(output).unlink(missing_ok=True)
        folder.rmdir()
        raise
    return folder
