"""Build the offline latitude bands from Natural Earth and GeoNames. No runtime downloads."""

import json
import math
import zipfile
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.request import urlretrieve

src = Path(".tools/geodata")
natural = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
sources = {
    "ne_10m_admin_0_countries.geojson": "239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255",
    "ne_10m_geography_marine_polys.geojson": "53f865e8ffa966cdd402145c82c5cd14ee7ce974cd0eb9a3f59f03a4cfd2d66c",
}
cities = "https://download.geonames.org/export/dump/cities5000.zip"


def build():
    src.mkdir(exist_ok=True, parents=True)
    bands = defaultdict(list)
    towns = defaultdict(list)
    for file, checksum in sources.items():
        path = src / file
        if not path.exists():
            urlretrieve(natural + file, path)
        if sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError("Unrecognized Natural Earth file")
        for feature in json.loads(path.read_bytes())["features"]:
            props = feature["properties"]
            country = props.get("ISO_A2_EH", "")
            label = props.get("NAME_EN") or props.get("name_en") or props.get("name")
            if props["featurecla"] == "ocean":
                label = props["name"].title()
            geom = feature["geometry"]
            parts = geom["coordinates"]
            for part in parts if geom["type"] == "MultiPolygon" else [parts]:
                x, y = zip(*part[0], strict=True)
                west, east = min(x), max(x)
                area = (east - west) * (max(y) - min(y))
                stripes = defaultdict(list)
                for ring in part:
                    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
                        if y1 == y2:
                            continue
                        for lat in range(math.floor(min(y1, y2)), math.ceil(max(y1, y2))):
                            stripes[lat].extend([round(c * 100000) for c in (x1, y1, x2, y2)])
                for lat, edges in stripes.items():
                    bands[lat].append(
                        (
                            0 if country else 2 if props["featurecla"] == "ocean" else 1,
                            area,
                            west,
                            east,
                            country,
                            label,
                            edges,
                        )
                    )
    path = src / "cities5000.zip"
    if not path.exists():
        urlretrieve(cities, path)
    print("GeoNames input SHA-256", sha256(path.read_bytes()).hexdigest())
    with zipfile.ZipFile(path) as archive:
        for line in archive.read("cities5000.txt").decode().splitlines():
            row = line.split("\t")
            if row[7] in ("PPLX", "PPLH", "PPLQ"):
                continue
            lat, lon = map(float, row[4:6])
            towns[math.floor(lat)].append((lat, lon, row[8], row[10], row[1], int(row[14])))
    Path("data").mkdir(exist_ok=True)
    with zipfile.ZipFile("data/places.zip", "w") as db:
        for lat in range(-90, 90):
            records = [row[2:] for row in sorted(bands[lat])]
            db.writestr(
                zipfile.ZipInfo(str(lat)),
                json.dumps([records, towns[lat]], separators=(",", ":"), ensure_ascii=False).encode(),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )


if __name__ == "__main__":
    build()
