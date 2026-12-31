import math
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock


@dataclass(frozen=True)
class Fix:
    sim: str
    lat: float
    lon: float
    metres: float
    at: float = field(default_factory=time.monotonic)
    utc: datetime = field(default_factory=lambda: datetime.now(UTC))
    edition: str = ""

    def __post_init__(self):
        if not (-90 <= self.lat <= 90 and -180 <= self.lon <= 180 and abs(self.metres) < 1_000_000):
            raise ValueError("Invalid aircraft position")

    def display(self, feet=True):
        alt = self.metres / 0.3048 if feet else self.metres
        return (
            f"{abs(self.lat):.5f}° {'S' if self.lat < 0 else 'N'}   {abs(self.lon):.5f}° {'W' if self.lon < 0 else 'E'}"
            f"    {alt:,.0f} {'ft' if feet else 'm'}"
        )


class Positions:
    """One short history per connection. A queued job owns its immutable fix."""

    def __init__(self):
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
            history.append(fix)
            while history and history[0].at < fix.at - 30:
                history.popleft()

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
