"""Shared EXIF GPS interpretation and embedded JPEG captions for photo libraries."""

import base64
import math
import struct
import unicodedata
from html import escape

import piexif
from PIL import Image

from .captions import DEFAULT_CAPTION, render_caption, validate_caption
from .domain import aircraft_name, altitude, coordinates, identifier
from .simulators import FAMILIES, TITLES

XMP = b"http://ns.adobe.com/xap/1.0/\0"
PHOTOSHOP = b"Photoshop 3.0\0"
AIRCRAFT_PREFIX = "GeoShottr | Tail number: "
ASCII = b"ASCII\0\0\0"
SIMULATORS = {**FAMILIES, **TITLES}


def flight_fields(exif):
    """Recover capture-time information, including the shorter 2.1 preview format."""
    comment = exif.get_ifd(34665).get(37510, b"")
    labels = []
    if isinstance(comment, bytes) and comment.startswith(ASCII):
        labels.append(comment[len(ASCII) :].decode("ascii", "replace").rstrip("\0"))
    keywords = exif.get(40094)
    if isinstance(keywords, bytes):
        labels.extend(keywords.decode("utf-16le", "replace").rstrip("\0").split(";"))
    for label in labels:
        if label.startswith(AIRCRAFT_PREFIX):
            return dict(field.split(": ", 1) for field in label.split(" | ") if ": " in field)
    return {}


def read_aircraft(exif):
    fields = flight_fields(exif)
    return identifier(fields.get("Tail number", "")), identifier(fields.get("Flight number", ""), 12)


def saved_caption_template(fields):
    """Regrouping a photo should reuse its original layout, even after settings change."""
    if "Layout" in fields:
        try:
            template = base64.b64decode(fields["Layout"], validate=True).decode()
            validate_caption(template)
            return template
        except ValueError:
            pass
    return DEFAULT_CAPTION


def tag_aircraft(
    tags,
    tail,
    flight,
    *,
    simulator="",
    aircraft="",
    origin="",
    destination="",
    captions=True,
    caption_template=DEFAULT_CAPTION,
):
    layout = ""
    if captions and caption_template != DEFAULT_CAPTION:
        validate_caption(caption_template)
        # EXIF UserComment is ASCII and the XPKeywords fallback uses semicolons.
        layout = base64.b64encode(caption_template.encode()).decode()
    label = AIRCRAFT_PREFIX + (identifier(tail) or "Unknown")
    for key, value in (
        ("Flight number", identifier(flight, 12)),
        ("Aircraft", aircraft_name(aircraft)),
        ("Departure", identifier(origin, 12)),
        ("Arrival", identifier(destination, 12)),
        ("Simulator", simulator if simulator in SIMULATORS else ""),
        ("Caption", "" if captions else "Off"),
        ("Layout", layout),
    ):
        if value:
            label += f" | {key}: {value}"
    group = tags.setdefault("Exif", {})
    previous = group.get(37510, b"")
    if not previous or previous.startswith(ASCII + AIRCRAFT_PREFIX.encode()):
        group[37510] = ASCII + label.encode("ascii")
    else:
        # Keep an existing photographer's UserComment intact.
        old = bytes(tags["0th"].get(40094, b"")).decode("utf-16le").rstrip("\0")
        prior = [v for v in old.split(";") if v and not v.startswith(AIRCRAFT_PREFIX)]
        tags["0th"][40094] = (";".join([*prior, label]) + "\0").encode("utf-16le")


def set_camera(tags, make, model, sim=""):
    if make == "":
        make = next((name for family, name in FAMILIES.items() if sim.startswith(family)), "")
    if make:
        tags["0th"][piexif.ImageIFD.Make] = make.encode("ascii")
    if model:
        tags["0th"][piexif.ImageIFD.Model] = model.encode("ascii")


def position(gps):
    def degrees(tag, refs):
        v, m, s = map(float, gps[tag])
        ref = gps[tag - 1]
        if ref not in refs or v < 0 or not (0 <= m < 60 and 0 <= s <= 60):
            raise ValueError
        return (v + m / 60 + s / 3600) * (-1 if ref == refs[1] else 1)

    try:
        lat, lon = degrees(2, ("N", "S")), degrees(4, ("E", "W"))
        if abs(lat) <= 90 and abs(lon) <= 180:
            return lat, lon
    except (ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError):
        pass
    return None


def legacy_feet(image, gps):
    # Only this exact 1.x signature identifies SimConnect feet in GPSAltitude.
    # Pillow decodes ASCII, while piexif exposes the same fields as bytes.
    return (
        set(gps) == {1, 2, 3, 4, 6}
        and image.get(271) in ("Microsoft Flight Simulator", b"Microsoft Flight Simulator")
        and image.get(272) in ("iPhone 19 Pro Max", b"iPhone 19 Pro Max")
    )


def gps_altitude(exif, gps):
    try:
        value = float(gps[6])
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    if legacy_feet(exif, gps):
        return value * 0.3048
    ref = gps.get(5, 0)
    if ref in (1, b"\x01"):
        return -value
    return value if ref in (0, b"\x00") else None


def normalize_legacy_altitude(tags):
    """Correct the units on an exported copy, never on the source."""
    gps = tags["GPS"]
    if legacy_feet(tags["0th"], gps):
        numerator, denominator = gps[6]
        if denominator:
            gps[6] = (round(numerator / denominator * 0.3048 * 100), 100)
            gps[5] = 0
            gps[0] = (2, 3, 0, 0)
            gps[18] = b"WGS-84"


def caption(exif, *, legacy=False):
    gps = exif.get_ifd(34853)
    point = position(gps)
    if point is None:
        return ""
    info = flight_fields(exif)
    if not legacy and info.get("Caption") == "Off":
        return ""
    # Only use an embedded label. Never reverse-geocode when place names are off.
    title = exif.get(40091)
    place = ""
    if isinstance(title, bytes):
        place = title.decode("utf-16le", "replace").rstrip("\0")
    elif (legacy or not info) and isinstance(exif.get(270), str):
        place = exif[270]
    if not place.isprintable() or len(place) > 180:
        place = ""
    coords = coordinates(*point).replace("   ", "  ")
    metres = gps_altitude(exif, gps)
    feet = altitude(metres, True) if metres is not None else ""
    meters = altitude(metres, False) if metres is not None else ""
    height = f"{feet} ({meters}) MSL" if feet else ""
    if legacy:
        return " · ".join(filter(None, (place, coords, height)))
    origin = identifier(info.get("Departure", ""), 12)
    destination = identifier(info.get("Arrival", ""), 12)
    return render_caption(
        saved_caption_template(info),
        {
            "flight": identifier(info.get("Flight number", ""), 12),
            "route": f"{origin} → {destination}" if origin and destination else "",
            "origin": origin,
            "destination": destination,
            "aircraft": aircraft_name(info.get("Aircraft", "")),
            "tail": identifier(info.get("Tail number", "")),
            "place": place,
            "coordinates": coords,
            "altitude": height,
            "feet": feet,
            "meters": meters,
            "simulator": SIMULATORS.get(info.get("Simulator", ""), ""),
        },
    )


def location_caption(data, *, legacy=False):
    if not data:
        return ""
    exif = Image.Exif()
    exif.load(data)
    return caption(exif, legacy=legacy)


def ascii_description(text):
    # EXIF ImageDescription is ASCII. Keep Unicode in XPTitle and both JPEG captions.
    text = text.replace("→", "->").replace("°", "").replace("’", "'")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore")


def pack_metadata(tags, old):
    """Keep the full caption in the field used by Photos on import, including on edits."""
    data = piexif.dump(tags)
    description = tags["0th"].get(270)
    if description:
        # Only replace our previous generated caption or the old place-only description.
        previous = Image.Exif()
        previous.load(old)
        title = previous.get(40091)
        label = title.decode("utf-16le", "replace").rstrip("\0") if isinstance(title, bytes) else ""
        if not flight_fields(previous) or description not in (
            label.encode("utf8"),
            ascii_description(caption(previous)),
        ):
            return data
    text = location_caption(data)
    if not text:
        if description:
            del tags["0th"][270]
            return piexif.dump(tags)
        return data
    tags["0th"][270] = ascii_description(text)
    return piexif.dump(tags)


def jpeg_captions(exif, *, legacy=False):
    """Embed the same readable caption in XMP dc:description and IPTC IIM 2:120.

    Photos controls which numeric GPS fields it displays. The native EXIF GPS
    directory remains authoritative for mapping, independent of caption import.
    """
    text = location_caption(exif, legacy=legacy)
    if not text:
        return b""
    xmp = XMP + (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="GeoShottr">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:description><rdf:Alt><rdf:li xml:lang="x-default">'
        + escape(text, quote=False)
        + "</rdf:li></rdf:Alt></dc:description></rdf:Description></rdf:RDF></x:xmpmeta>"
    ).encode("utf-8")
    caption = text.encode("utf-8")
    # UTF-8 character set, record version 4 and Caption/Abstract.
    iim = (
        b"\x1c\x01\x5a\x00\x03\x1b%G\x1c\x02\x00\x00\x02\x00\x04"
        b"\x1c\x02\x78" + struct.pack(">H", len(caption)) + caption
    )
    resource = PHOTOSHOP + b"8BIM\x04\x04\0\0" + struct.pack(">I", len(iim)) + iim
    if len(iim) % 2:
        resource += b"\0"
    return (
        b"\xff\xe1"
        + struct.pack(">H", len(xmp) + 2)
        + xmp
        + b"\xff\xed"
        + struct.pack(">H", len(resource) + 2)
        + resource
    )


def verify_captions(image, exif):
    """Read the JPEG's decoded APP1 and APP13 blocks before publishing the copy."""
    text = location_caption(exif)
    if not text:
        return
    iptc = image.info.get("photoshop", {}).get(0x0404, b"")
    xmp = image.info.get("xmp", b"")
    if not iptc.endswith(text.encode()) or escape(text, quote=False).encode() not in xmp:
        raise ValueError("Could not verify the JPEG location caption.")
