"""Offline place labels. Prefer cities within the matched country or near a coastline."""

import json
import logging
import math
import zipfile
from functools import lru_cache

from . import ROOT


@lru_cache(maxsize=14)
def band(lat):
    with zipfile.ZipFile(ROOT / "data/places.zip") as db:
        return json.loads(db.read(str(lat)))


def inside(lat, lon, edges):
    y, x = lat * 100000, lon * 100000
    odd = False
    for i in range(0, len(edges), 4):
        x1, y1, x2, y2 = edges[i : i + 4]
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            odd = not odd
    return odd


@lru_cache(maxsize=100)
def lookup(lat, lon):
    try:
        stripe = min(89, math.floor(lat))
        for west, east, code, label, edges in band(stripe)[0]:
            if west <= lon <= east and inside(lat, lon, edges):
                coastal = not code and (label or "").endswith("Ocean")
                if not code and not coastal:
                    return label or ""
                best = math.inf
                result = label
                scale = math.cos(math.radians(lat))
                for index in range(max(-90, stripe - 1), min(90, stripe + 2)):
                    for y, x, country, state, name, population in band(index)[1]:
                        if not coastal and code != country:
                            continue
                        distance = 111.2 * math.hypot(y - lat, ((x - lon + 180) % 360 - 180) * scale)
                        score = distance / (1 + min(3, math.sqrt(population / 150000)))
                        if distance <= (8 if coastal else 25) and score < best:
                            best = score
                            suffix = (
                                state if country == "US" and state else (country if coastal else label)
                            )
                            result = name if name == suffix else f"{name}, {suffix}"
                return result
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        logging.getLogger("geoshottr").warning("Place index unavailable. Keeping GPS only.")
    return ""
