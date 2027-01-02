"""Metadata-only PNG and JPEG writing. The source is always opened read-only."""

import os
import re
import shutil
import struct
import tempfile
import zlib
from datetime import UTC
from pathlib import Path

import piexif
from PIL import Image

from . import VERSION, hdr
from .captions import DEFAULT_CAPTION
from .domain import Fix, identifier
from .photo_metadata import (
    PHOTOSHOP,
    SIMULATORS,
    XMP,
    flight_fields,
    gps_altitude,
    jpeg_captions,
    normalize_legacy_altitude,
    pack_metadata,
    position,
    saved_caption_template,
    set_camera,
    tag_aircraft,
    verify_captions,
)
from .photo_metadata import read_aircraft as read_aircraft
from .places import lookup

SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXIF = b"Exif\0\0"


class ExportError(ValueError):
    pass


class Incomplete(ExportError):
    pass


def dms(value):
    degrees, rest = divmod(round(abs(value) * 3600 * 1_000_000), 3600_000_000)
    minutes, seconds = divmod(rest, 60_000_000)
    return ((degrees, 1), (minutes, 1), (seconds, 1_000_000))


def checked_tags(old):
    tags = piexif.load(old) if old else {"0th": {}, "GPS": {}}
    if old:
        # Offset-dependent maker notes, previews and private tags must never be silently discarded.
        if tags.get("thumbnail") or tags.get("1st") or 37500 in tags.get("Exif", {}):
            raise ExportError("Embedded preview or camera notes need manual review")
        probe = Image.Exif()
        probe.load(old)
        for name, values in (
            ("0th", probe),
            ("Exif", probe.get_ifd(34665)),
            ("GPS", probe.get_ifd(34853)),
        ):
            if set(values) - set(tags[name]) - ({34665, 34853} if name == "0th" else set()):
                raise ExportError("Unsupported EXIF fields")
    return tags


def make_exif(
    old,
    fix: Fix,
    replace=False,
    model="",
    place="",
    make=None,
    captions=True,
    caption_template=DEFAULT_CAPTION,
):
    tags = checked_tags(old)
    tag_aircraft(
        tags,
        fix.tail,
        fix.flight,
        simulator=fix.edition or fix.sim,
        aircraft=fix.aircraft,
        origin=fix.origin,
        destination=fix.destination,
        captions=captions,
        caption_template=caption_template,
    )
    if tags["GPS"] and not replace:
        raise ExportError("Already tagged. Enable replacement on the copy to continue")
    if replace and old and tags["0th"].get(305, b"").startswith(b"GeoShottr "):
        # Remove only labels that still match the previous GeoShottr location.
        original = Image.Exif()
        original.load(old)
        point = position(original.get_ifd(34853))
        previous = lookup(*point) if point else ""
        if previous and original.get(270) == previous:
            tags["0th"].pop(270, None)
        if previous and original.get(40091) == (previous + "\0").encode("utf-16le"):
            tags["0th"].pop(40091, None)
    tags["0th"].setdefault(305, f"GeoShottr {VERSION}".encode())
    if place:
        tags["0th"].setdefault(40091, (place + "\0").encode("utf-16le"))
    set_camera(tags, make, model, fix.sim)
    utc = fix.utc.astimezone(UTC)
    # Photo libraries use DateTimeOriginal for chronology, independently of GPS UTC.
    local = utc.astimezone()
    if piexif.ExifIFD.DateTimeOriginal not in tags["Exif"]:
        offset = local.strftime("%z")
        tags["Exif"][piexif.ExifIFD.DateTimeOriginal] = local.strftime("%Y:%m:%d %H:%M:%S").encode()
        tags["Exif"][piexif.ExifIFD.OffsetTimeOriginal] = (offset[:3] + ":" + offset[3:]).encode()
    tags["GPS"] = {
        0: (2, 3, 0, 0),
        1: b"N" if fix.lat >= 0 else b"S",
        2: dms(fix.lat),
        3: b"E" if fix.lon >= 0 else b"W",
        4: dms(fix.lon),
        5: int(fix.metres < 0),
        6: (round(abs(fix.metres) * 100), 100),
        7: ((utc.hour, 1), (utc.minute, 1), (utc.second, 1)),
        18: b"WGS-84",
        29: utc.strftime("%Y:%m:%d").encode(),
    }
    return pack_metadata(tags, old)


def read(f, n):
    data = f.read(n)
    if len(data) != n:
        raise Incomplete("Incomplete screenshot")
    return data


def chunks(f):
    if read(f, 8) != SIGNATURE:
        raise ExportError("Bad PNG signature")
    data_seen = ended = header = palette = False
    while True:
        start = f.tell()
        size, kind = struct.unpack(">I4s", read(f, 8))
        if size > 0x7FFFFFFF:
            raise ExportError("Invalid PNG chunk size")
        if not header and kind != b"IHDR":
            raise ExportError("Missing PNG header")
        if kind == b"IHDR":
            if header or size != 13:
                raise ExportError("Invalid PNG header")
            header = True
        if kind == b"PLTE":
            if data_seen or palette:
                raise ExportError("Invalid palette order")
            palette = True
        if kind == b"IDAT":
            if ended:
                raise ExportError("Nonconsecutive image data")
            data_seen = True
        elif data_seen:
            ended = True
        if kind == b"IEND" and (size or not data_seen):
            raise ExportError("Invalid PNG end")
        yield start, kind, size
        if kind == b"IEND":
            if f.read(1):
                raise ExportError("Unexpected trailing PNG data")
            return


def inspect_png(f, private=False, out=None, tiff=None):
    old = None
    if out:
        out.write(SIGNATURE)
    inserted = False
    for _, kind, size in chunks(f):
        if kind == b"eXIf" and (old is not None or not size or size > 1_048_576):
            raise ExportError("Invalid or duplicated EXIF")
        if kind == b"IDAT" and out and not inserted:
            out.write(
                struct.pack(">I", len(tiff))
                + b"eXIf"
                + tiff
                + struct.pack(">I", zlib.crc32(b"eXIf" + tiff))
            )
            inserted = True
        text = kind in {b"tEXt", b"zTXt", b"iTXt"}
        prefix = read(f, min(80, size)) if text else b""
        skip = kind == b"eXIf" or (private and prefix.startswith(b"Microsoft.GameDVR."))
        write = out is not None and not skip
        if write:
            out.write(struct.pack(">I4s", size, kind) + prefix)
        crc = zlib.crc32(prefix, zlib.crc32(kind))
        left = size - len(prefix)
        if not out and kind != b"eXIf":
            # Second pass validates CRCs while streaming and never decodes the image.
            f.seek(left + 4, 1)
            continue
        while left:
            block = read(f, min(left, 1048576))
            if kind == b"eXIf":
                old = EXIF + block
            if write:
                out.write(block)
            crc = zlib.crc32(block, crc)
            left -= len(block)
        check = read(f, 4)
        if struct.unpack(">I", check)[0] != crc:
            raise Incomplete("PNG checksum failed")
        if write:
            out.write(check)
    return old


def jpeg_segments(f):
    if read(f, 2) != b"\xff\xd8":
        raise ExportError("Invalid JPEG header")
    while True:
        offset = f.tell()
        if read(f, 1) != b"\xff":
            raise ExportError("Invalid JPEG segment")
        marker = read(f, 1)
        while marker == b"\xff":
            marker = read(f, 1)
        if marker == b"\xda":
            f.seek(offset)
            return
        size = struct.unpack(">H", read(f, 2))[0]
        if size < 2:
            raise ExportError("Invalid JPEG segment")
        body = read(f, size - 2)
        yield marker, body


def copy_jpeg(f, out, exif, old=None):
    if len(exif) > 65533:
        raise ExportError("JPEG EXIF is too large")
    out.write(b"\xff\xd8\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif)
    previous = jpeg_captions(old)
    legacy = None
    preserve_caption = False
    for marker, data in jpeg_segments(f):
        if marker == b"\xe1" and data.startswith(EXIF):
            continue
        segment = b"\xff" + marker + struct.pack(">H", len(data) + 2) + data
        if (marker == b"\xe1" and data.startswith(XMP)) or (
            marker == b"\xed" and data.startswith(PHOTOSHOP)
        ):
            # Regenerate our own caption after a GPS change. Never replace
            # another tool's XMP packet or Photoshop resources.
            if segment in previous:
                continue
            if legacy is None:
                legacy = jpeg_captions(old, legacy=True)
            if segment in legacy:
                continue
            preserve_caption = True
        out.write(segment)
    if not preserve_caption:
        out.write(jpeg_captions(exif))
    shutil.copyfileobj(f, out)
    return not preserve_caption


def verify(path: Path, fix: Fix, *, caption_exif=None):
    with Image.open(path) as img:
        exif = img.getexif()
        gps = exif.get_ifd(34853)
        point = position(gps)
        alt = gps_altitude(exif, gps)
        if point is None or alt is None or 5 not in gps or gps.get(18) != "WGS-84":
            raise ExportError("Incomplete GPS reference fields")
        lat, lon = point
        if abs(lat - fix.lat) > 1e-6 or abs(lon - fix.lon) > 1e-6 or abs(alt - fix.metres) > 0.01:
            raise ExportError("GPS verification failed")
        if caption_exif:
            verify_captions(img, caption_exif)
        return img.size


def filename(stem, template, fix):
    tokens = {
        "name": stem,
        "sim": fix.edition or fix.sim,
        "date": fix.utc.strftime("%Y-%m-%d"),
        "time": fix.utc.strftime("%H-%M-%S"),
    }
    result = re.sub(r"\{(name|sim|date|time)\}", lambda match: tokens[match[1]], template)
    if not result.strip(" .") or re.search(r'[<>:"/\\|?*\x00-\x1f]', result):
        raise ExportError("Invalid filename template")
    return result.strip(" .")


def publish(temp: Path, target: Path):
    # Rename on Windows refuses an existing destination. Hard links do the same on Unix.
    for i in range(10000):
        name = target if not i else target.with_name(f"{target.stem} ({i}){target.suffix}")
        try:
            if os.name == "nt":
                temp.rename(name)
            else:
                os.link(temp, name)
            return name
        except FileExistsError:
            continue
    raise ExportError("Too many files with the same name")


def flight_copy(
    source, folder, tail, flight, *, origin=None, destination=None, aircraft="", simulator=""
):
    """Retag a separate flight copy, retaining the original GPS time and compressed pixels."""
    with (
        source.open("rb") as f,
        tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as out,
    ):
        temp = Path(out.name)
        try:
            png = f.read(8) == SIGNATURE
            f.seek(0)
            if png:
                old = inspect_png(f)
            else:
                entries = [
                    data
                    for marker, data in jpeg_segments(f)
                    if marker == b"\xe1" and data.startswith(EXIF)
                ]
                if len(entries) > 1:
                    raise ExportError("Multiple JPEG EXIF segments")
                old = entries[0] if entries else None
                f.seek(-2, 2)
                if f.read() != b"\xff\xd9":
                    raise Incomplete("Missing JPEG end")
            tags = checked_tags(old)
            normalize_legacy_altitude(tags)
            original = Image.Exif()
            if old:
                original.load(old)
            fields = flight_fields(original)
            tag_aircraft(
                tags,
                tail,
                flight,
                simulator=simulator if simulator in SIMULATORS else fields.get("Simulator", ""),
                aircraft=aircraft or fields.get("Aircraft", ""),
                origin=fields.get("Departure", "") if origin is None else origin,
                destination=fields.get("Arrival", "") if destination is None else destination,
                captions=fields.get("Caption") != "Off",
                caption_template=saved_caption_template(fields),
            )
            exif = pack_metadata(tags, old)
            f.seek(0)
            captioned = False
            if png:
                inspect_png(f, False, out, exif[len(EXIF) :])
            else:
                captioned = copy_jpeg(f, out, exif, old)
            out.close()
            with Image.open(temp) as copy:
                if captioned:
                    verify_captions(copy, exif)
                if read_aircraft(copy.getexif()) != (identifier(tail), identifier(flight, 12)):
                    raise ExportError("Aircraft verification failed")
            shutil.copystat(source, temp)
            return publish(temp, folder / source.name)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def export(
    source: Path,
    fix: Fix,
    destination=None,
    *,
    mode="png",
    template="{name}",
    model="",
    make=None,
    captions=True,
    caption_template=DEFAULT_CAPTION,
    private=False,
    replace=False,
    places=True,
    on_saved=None,
):
    folder = Path(destination) if destination else source.parent / "Geotagged"
    if folder.resolve() == source.parent.resolve():
        raise ExportError("Choose a separate output folder")
    folder.mkdir(parents=True, exist_ok=True)
    name = filename(source.stem, template, fix)
    stat = source.stat()
    saved = []
    with source.open("rb") as f:
        png = f.read(8) == SIGNATURE
        f.seek(0)
        if png:
            old = inspect_png(f)
        else:
            entries = [
                data for kind, data in jpeg_segments(f) if kind == b"\xe1" and data.startswith(EXIF)
            ]
            if len(entries) > 1:
                raise ExportError("Multiple JPEG EXIF segments")
            old = entries[0] if entries else None
            f.seek(-2, 2)
            if f.read() != b"\xff\xd9":
                raise Incomplete("Missing JPEG end")
        exif = make_exif(
            old,
            fix,
            replace,
            model,
            lookup(fix.lat, fix.lon) if places else "",
            make,
            captions,
            caption_template,
        )
        extensions = (
            {"both": [".png", ".jpg"], "png": [".png"], "jpeg": [".jpg"]}[mode] if png else [".jpg"]
        )
        for ext in extensions:
            f.seek(0)
            captioned = ext == ".jpg"
            temp = None
            try:
                with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as out:
                    temp = Path(out.name)
                    if ext == ".png":
                        inspect_png(f, private, out, exif[len(EXIF) :])
                    elif png:
                        with hdr.jpeg_image(source) if hdr.is_pq(source) else Image.open(f) as im:
                            rgb = im if im.mode == "RGB" else im.convert("RGB")
                            rgb.save(
                                out,
                                "JPEG",
                                quality=100,
                                subsampling=0,
                                progressive=True,
                                exif=exif,
                                extra=jpeg_captions(exif),
                                icc_profile=im.info.get("icc_profile"),
                            )
                    else:
                        captioned = copy_jpeg(f, out, exif, old)
                    out.flush()
                    os.fsync(out.fileno())
                size = verify(temp, fix, caption_exif=exif if captioned else None)
                now = source.stat()
                if (now.st_size, now.st_mtime_ns, now.st_ino) != (
                    stat.st_size,
                    stat.st_mtime_ns,
                    stat.st_ino,
                ):
                    raise Incomplete("Source changed during export")
                final = publish(temp, folder / (name + ext))
                saved.append(final)
                if on_saved:
                    on_saved(final, size)
            finally:
                if temp:
                    temp.unlink(missing_ok=True)
    return saved
