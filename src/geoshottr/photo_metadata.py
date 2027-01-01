"""Shared EXIF GPS interpretation and embedded JPEG captions for photo libraries."""

import math
import struct
from html import escape

from PIL import Image

from .domain import altitude, coordinates

XMP = b"http://ns.adobe.com/xap/1.0/\0"
PHOTOSHOP = b"Photoshop 3.0\0"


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


def location_caption(data):
    if not data:
        return ""
    exif = Image.Exif()
    exif.load(data)
    gps = exif.get_ifd(34853)
    point = position(gps)
    if point is None:
        return ""
    # Only use an embedded label. Never reverse-geocode when place names are off.
    title = exif.get(40091)
    place = ""
    if isinstance(title, bytes):
        place = title.decode("utf-16le", "replace").rstrip("\0")
    elif isinstance(exif.get(270), str):
        place = exif[270]
    fields = [place] if place.isprintable() and 0 < len(place) <= 180 else []
    fields.append(coordinates(*point).replace("   ", "  "))
    metres = gps_altitude(exif, gps)
    if metres is not None:
        fields.append(f"{altitude(metres, True)} ({altitude(metres, False)}) MSL")
    return " · ".join(fields)


def jpeg_captions(exif):
    """Embed the same readable caption in XMP dc:description and IPTC IIM 2:120.

    Photos controls which numeric GPS fields it displays. The native EXIF GPS
    directory remains authoritative for mapping, independent of caption import.
    """
    text = location_caption(exif)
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
