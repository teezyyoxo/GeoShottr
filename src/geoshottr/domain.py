import math
import re
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock


def coordinates(lat: float, lon: float, *, compact: bool = False) -> str:
    precision, gap = (3, "  ") if compact else (5, "   ")
    return (
        f"{abs(lat):.{precision}f}° {'S' if lat < 0 else 'N'}{gap}"
        f"{abs(lon):.{precision}f}° {'W' if lon < 0 else 'E'}"
    )


def altitude(metres: float, feet: bool) -> str:
    value = metres / 0.3048 if feet else metres
    return f"{value:,.0f} {'ft' if feet else 'm'}"


def identifier(value: str, maximum: int = 20) -> str:
    value = " ".join(value.partition("\0")[0].upper().split())
    if value in ("NONE", "UNKNOWN", "N/A", "0", "NULL", "NIL") or len(value) > maximum:
        return ""
    return value if re.fullmatch("[A-Z0-9][A-Z0-9 -]*", value) else ""


def aircraft(tail, flight):
    if flight and not tail:
        return flight
    return f"Tail {tail or 'unknown'}" + (f"   ·   {flight}" if flight else "")


def aircraft_name(value: str) -> str:
    """Accept display names and ICAO codes, excluding simulator localization tokens."""
    name = " ".join(value.partition("\0")[0].split())
    token = re.fullmatch(r"(?:TT:)?ATCCOM\.AC_MODEL_([A-Z0-9]{2,6})\.0\.text", name)
    if token:
        return token[1]
    if name.upper() in {"NONE", "UNKNOWN", "N/A", "NULL", "0"} or name.startswith(("TT:", "ATCCOM.")):
        return ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .+()&/'-]{0,79}", name) else ""


@dataclass(frozen=True)
class Fix:
    sim: str
    lat: float
    lon: float
    metres: float
    at: float = field(default_factory=time.monotonic)
    utc: datetime = field(default_factory=lambda: datetime.now(UTC))
    edition: str = ""
    tail: str = ""
    flight: str = ""
    on_ground: bool | None = None
    leg: str = field(default="", compare=False)
    aircraft: str = ""
    origin: str = ""
    destination: str = ""

    def __post_init__(self):
        object.__setattr__(self, "tail", identifier(self.tail))
        object.__setattr__(self, "flight", identifier(self.flight, 12))
        object.__setattr__(self, "aircraft", aircraft_name(self.aircraft))
        if not (-90 <= self.lat <= 90 and -180 <= self.lon <= 180 and abs(self.metres) < 1_000_000):
            raise ValueError("Invalid aircraft position")

    def display(self, feet=True):
        return f"{coordinates(self.lat, self.lon)}    {altitude(self.metres, feet)}"


class Positions:
    """One short history per connection. A queued job owns its immutable fix."""

    def __init__(self, observe=None):
        self.observe = observe
        self.lock = Lock()
        self.history: dict[str, deque[Fix]] = {}
        self.sessions: dict[str, int] = {}

    def clear(self, sim):
        with self.lock:
            self.history.pop(sim, None)
            self.sessions[sim] = self.sessions.get(sim, 0) + 1

    def put(self, fix: Fix):
        with self.lock:
            history = self.history.setdefault(fix.sim, deque(maxlen=160))
            if history:
                prev = history[-1]
                dx = ((prev.lon - fix.lon + 180) % 360 - 180) * math.cos(math.radians(fix.lat))
                if (
                    fix.edition != prev.edition
                    or not 0 <= fix.at - prev.at <= 2
                    or math.hypot(prev.lat - fix.lat, dx) > 0.06
                ):
                    history.clear()
                    self.sessions[fix.sim] = self.sessions.get(fix.sim, 0) + 1
            if self.observe:
                fix = self.observe(fix)
            history.append(fix)
            while history and history[0].at < fix.at - 30:
                history.popleft()
            return fix

    def nearest(self, sim, at=None):
        if at is None:
            at = time.monotonic()
        with self.lock:
            choices = []
            for key, h in self.history.items():
                if h and sim in ("auto", key, h[-1].edition):
                    fix = min(h, key=lambda f: abs(f.at - at))
                    if abs(fix.at - at) <= 1:
                        choices.append(fix)
            return choices[0] if len(choices) == 1 else None
