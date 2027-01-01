"""Build the offline airport index from an OurAirports airports.csv download."""

import csv
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path


def build(source, output):
    stripes = defaultdict(list)
    radius = {
        "large_airport": 5,
        "medium_airport": 3,
        "small_airport": 1.8,
        "seaplane_base": 1,
        "heliport": 0.3,
    }
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            kind = row["type"]
            code = row["icao_code"] or row["gps_code"] or row["ident"]
            if kind not in radius or not re.fullmatch("[A-Z0-9-]{2,12}", code):
                continue
            lat, lon = float(row["latitude_deg"]), float(row["longitude_deg"])
            height = round(int(row["elevation_ft"]) * 0.3048) if row["elevation_ft"] else None
            stripes[math.floor(lat)].append((round(lat, 5), round(lon, 5), height, radius[kind], code))
    with zipfile.ZipFile(output, "w") as db:
        for key, values in sorted(stripes.items()):
            db.writestr(
                zipfile.ZipInfo(str(key)),
                json.dumps(sorted(values, key=lambda v: (v[0], v[1], v[-1])), separators=(",", ":")),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    print(sum(map(len, stripes.values())), "airports")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "data" / "airports.zip")
