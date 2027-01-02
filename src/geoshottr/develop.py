"""Non-destructive development. Originals are only ever opened for reading."""

import hashlib
import json
import math
import os
import shutil
import tempfile
from array import array
from dataclasses import asdict, dataclass, fields
from functools import lru_cache
from pathlib import Path

import piexif
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

from . import config, hdr
from .export import publish
from .film import STOCKS, emulsion, finish_film
from .photo_metadata import (
    flight_fields,
    jpeg_captions,
    normalize_legacy_altitude,
    pack_metadata,
    set_camera,
    verify_captions,
)
from .retouch import Stroke, retouch


@dataclass(frozen=True)
class Edit:
    crop: tuple[float, float, float, float] = (0, 0, 1, 1)
    look: str = "Original"
    lut: str = ""
    amount: int = 100
    exposure: int = 0
    contrast: int = 0
    highlights: int = 0
    shadows: int = 0
    whites: int = 0
    blacks: int = 0
    warmth: int = 0
    tint: int = 0
    saturation: int = 0
    vibrance: int = 0
    clarity: int = 0
    sharpen: int = 0
    fade: int = 0
    vignette: int = 0
    grain: int = 0
    halation: int = 0
    strokes: tuple[Stroke, ...] = ()


LOOKS = {
    "Original": Edit(),
    **{name: Edit(look=name) for name in STOCKS},
    "Golden hour": Edit(warmth=27, highlights=-24, shadows=14, vibrance=27, contrast=9),
    "Blue hour": Edit(warmth=-22, tint=11, blacks=-9, shadows=12, contrast=16, fade=9),
    "Faded negative": Edit(fade=56, warmth=16, tint=6, saturation=-21, contrast=12, highlights=-19),
    "Silver print": Edit(saturation=-100, contrast=32, clarity=35, fade=10, vignette=24),
    "Alpine": Edit(vibrance=35, blacks=-14, contrast=14, warmth=-8, sharpen=22, clarity=20),
    "Cabin lights": Edit(exposure=18, shadows=45, highlights=-42, tint=6, fade=10, vignette=16),
    "Desert chrome": Edit(warmth=33, tint=-8, saturation=-19, contrast=27, fade=24, vignette=10),
}


def recipe_path(path):
    stat = path.stat()
    # A rename on a local volume preserves the file identity. On filesystems
    # without file IDs, use the canonical path as a conservative fallback.
    key = f"{stat.st_dev}/{stat.st_ino}" if stat.st_ino else str(path.resolve())
    identity = f"{key}|{stat.st_size}|{stat.st_mtime_ns}"
    return config.DATA / "edits" / (hashlib.sha256(identity.encode()).hexdigest() + ".json")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _timeline(data, strokes):
    history = []
    for state in data["edits"]:
        state["crop"] = tuple(state["crop"])
        indices = state.pop("strokes", [])
        if any(type(i) is not int or not 0 <= i < len(strokes) for i in indices):
            raise ValueError
        edit = Edit(**state, strokes=tuple(strokes[i] for i in indices))
        left, top, right, bottom = edit.crop
        if not (
            0 <= left < right <= 1
            and 0 <= top < bottom <= 1
            and edit.look in LOOKS
            and 0 <= edit.grain <= 100
            and 0 <= edit.halation <= 100
            and isinstance(edit.lut, str)
            and all(
                type(v) is int and -300 <= v <= 300
                for k, v in state.items()
                if k not in {"look", "lut", "crop"}
            )
        ):
            raise ValueError
        history.append(edit)
    if (
        type(data["cursor"]) is not int
        or not 0 <= data["cursor"] < len(history)
        or history[0] != Edit()
    ):
        raise ValueError
    return history, data["cursor"]


class History:
    """Each rendered version forks its own timeline, pointing at the same untouched source."""

    def __init__(self, path):
        self.photo = path.resolve()
        self.file = recipe_path(self.photo)
        self.original = self.photo
        self.edits = [Edit()]
        self.cursor = 0
        self.fingerprint = ""
        self.unavailable = False
        self.private = False
        self._saved: tuple[list[Edit], int] | None = None
        if self.file.exists():
            try:
                data = json.loads(self.file.read_text("utf8"))
                master = self.photo if data.get("master") else Path(data["source"])
                if not master.exists() and not data.get("master"):
                    # A completed flight can acquire its arrival code after an edit was saved.
                    from .flights import recent

                    for leg in recent():
                        if str(master.parent) in leg.prior and leg.folder:
                            moved = Path(leg.folder) / master.name
                            if moved.is_file() and digest(moved) == data["sha256"]:
                                master = moved
                                break
                if digest(master) != data["sha256"]:
                    self.unavailable = True
                    return
                strokes = [Stroke.load(s) for s in data.get("brushes", [])]
                edits, cursor = _timeline(data, strokes)
                if "saved" in data:
                    self._saved = _timeline(data["saved"], strokes)
                self.original = master
                self.edits = edits
                self.cursor = cursor
                self.fingerprint = data["sha256"]
                self.private = data.get("private", False)
            except (OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError):
                self.unavailable = True

    @property
    def current(self):
        return self.edits[self.cursor]

    def reconnect(self, path):
        data = json.loads(self.file.read_text("utf8"))
        if not isinstance(data, dict) or not data.get("sha256") or digest(path) != data["sha256"]:
            raise ValueError("That file does not match the saved original.")
        data["source"] = str(path.resolve())
        data["master"] = path.resolve() == self.photo
        config.atomic(self.file, data)

    def begin_editing(self):
        # Edits are immutable and changes replace the list. Keep the entire saved
        # branch, even when a new edit after Undo replaces its redo steps.
        if self._saved is None:
            self._saved = self.edits, self.cursor

    @property
    def dirty(self):
        return self.differs_from_saved(self.current)

    def differs_from_saved(self, edit):
        if self._saved is None:
            return False
        edits, cursor = self._saved
        return edit != edits[cursor]

    def discard(self):
        if self._saved is not None and self.dirty:
            self.commit(*self._saved)

    def save(self, version=None, private=False, *, draft=False):
        if self.unavailable:
            raise ValueError(
                "The original or its edit history is unavailable. Reconnect the original folder."
            )
        if not self.fingerprint:
            self.fingerprint = digest(self.original)
        target = recipe_path(version) if version else self.file
        history = self.edits[: self.cursor + 1] if version else self.edits
        # Keep long brush paths once, even when the next hundred steps reuse them.
        ids: dict[Stroke, int] = {}

        def timeline(edits, cursor):
            states = []
            for edit in edits:
                state = {f.name: getattr(edit, f.name) for f in fields(Edit) if f.name != "strokes"}
                if edit.strokes:
                    state["strokes"] = [ids.setdefault(s, len(ids)) for s in edit.strokes]
                states.append(state)
            return {"edits": states, "cursor": cursor}

        data = {
            "source": str(self.original),
            "master": not version and self.photo == self.original,
            "sha256": self.fingerprint,
            "private": private if version else self.private,
            **timeline(history, self.cursor),
        }
        # One atomic write protects both the recovered draft and its save point.
        # An export starts its own timeline, never inheriting the parent's draft.
        if draft and self.dirty and self._saved is not None:
            data["saved"] = timeline(*self._saved)
        data["brushes"] = [asdict(s) for s in ids]
        config.atomic(target, data)
        if not draft and not version and self._saved is not None:
            self._saved = self.edits, self.cursor

    def change(self, edit):
        if self.current == edit:
            return
        edits = self.edits[: self.cursor + 1] + [edit]
        if len(edits) > 101:
            del edits[1]
        self.commit(edits, len(edits) - 1)

    def move(self, step):
        self.commit(self.edits, max(0, min(len(self.edits) - 1, self.cursor + step)))

    def commit(self, edits, cursor):
        old = self.edits, self.cursor
        self.edits, self.cursor = edits, cursor
        try:
            self.save(draft=True)
        except Exception:
            self.edits, self.cursor = old
            raise

    def export(self, folder, name, kind, limit, quality, metadata, camera=(None, "")):
        if self.unavailable or (self.fingerprint and digest(self.original) != self.fingerprint):
            raise ValueError("The original is missing or changed. Restore it first.")
        target = export_copy(
            self.original, self.current, folder, name, kind, limit, quality, metadata, camera
        )
        if kind != "Original":
            try:
                self.save(target, private=not metadata)
            except (OSError, ValueError) as error:
                raise OSError(
                    f"Copy saved to {target}, but its edit history could not be saved."
                ) from error
        return target


def import_lut(path):
    # A second import may have an identical timestamp, even if the bytes changed.
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("LUT exceeds 64 MB")
    key = digest(path)
    cube(path, key)
    target = config.DATA / "luts" / key / path.name
    target.parent.mkdir(exist_ok=True, parents=True)
    if not target.exists() or digest(target) != key:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
            tmp = Path(file.name)
        try:
            shutil.copyfile(path, tmp)
            if digest(tmp) != key:
                raise ValueError("The LUT changed during import. Try again.")
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return str(target)


@lru_cache(maxsize=3)
def cube(path, revision):
    """Read a standard red-fastest 3D .cube table with optional input bounds."""
    size = 0
    low, high = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    values = array("f")
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("LUT exceeds 64 MB")
    with path.open(encoding="utf-8-sig") as file:
        for line in file:
            row = line.partition("#")[0].split()
            if not row or row[0] == "TITLE":
                continue
            if row[0] == "LUT_3D_SIZE" and not size and len(row) == 2:
                size = int(row[1])
                if not 2 <= size <= 65:
                    raise ValueError("Choose a 3D LUT between 2 and 65 points per axis.")
            elif row[0] in ("DOMAIN_MIN", "DOMAIN_MAX") and len(row) == 4:
                bounds = (float(row[1]), float(row[2]), float(row[3]))
                if row[0] == "DOMAIN_MIN":
                    low = bounds
                else:
                    high = bounds
            elif len(row) == 3 and size and len(values) < size**3 * 3:
                values.extend(map(float, row))
            else:
                raise ValueError("Expected a 3D .cube LUT.")
    if (
        not size
        or len(values) != size**3 * 3
        or not all(map(math.isfinite, values))
        or not all(
            math.isfinite(a) and math.isfinite(b) and a < b for a, b in zip(low, high, strict=True)
        )
    ):
        raise ValueError("Incomplete LUT or invalid input bounds.")
    domain = [
        round(255 * max(0, min(1, (v / 255 - a) / (b - a))))
        for a, b in zip(low, high, strict=True)
        for v in range(256)
    ]
    return domain, ImageFilter.Color3DLUT(size, values)


def lut_for(path):
    stat = path.stat()
    return cube(path, (stat.st_size, stat.st_mtime_ns))


def crop_image(image, box):
    if box == (0, 0, 1, 1):
        return image
    w, h = image.size
    x, y, r, b = box
    left, top = min(w - 1, round(x * w)), min(h - 1, round(y * h))
    return image.crop((left, top, max(left + 1, round(r * w)), max(top + 1, round(b * h))))


def adjust(image, e):
    if any(
        (e.exposure, e.contrast, e.highlights, e.shadows, e.whites, e.blacks, e.warmth, e.tint, e.fade)
    ):
        gains = (e.warmth + e.tint * 0.35, -e.tint * 0.65, -e.warmth + e.tint * 0.35)

        def code(i, gain):
            x = (i / 255) * 2 ** (e.exposure / 220 + gain / 260)
            x = (x - 0.46) * (1 + e.contrast / 120) + 0.46
            v = max(0, min(1, x))
            x += (e.shadows * (1 - v) ** 3 * v + e.highlights * v**3 * (1 - v)) * 0.019
            x += (e.whites * v**4 + e.blacks * (1 - v) ** 4) * 0.002
            x = x * (1 - 0.0035 * e.fade) + 0.0026 * e.fade
            return round(255 * max(0, min(1, x)))

        image = image.point([code(i, gain) for gain in gains for i in range(256)])
    if e.vibrance:
        mask = ImageOps.invert(image.convert("HSV").getchannel(1))
        richer = ImageEnhance.Color(image).enhance(1 + e.vibrance / 100)
        image = Image.composite(richer, image, mask)
    if e.saturation:
        image = ImageEnhance.Color(image).enhance(1 + e.saturation / 100)
    if e.clarity:
        image = image.filter(ImageFilter.UnsharpMask(max(1, image.width / 110), e.clarity, threshold=2))
    if e.sharpen:
        image = image.filter(ImageFilter.UnsharpMask(1.2, e.sharpen * 2, threshold=2))
    if e.vignette:
        mask = (
            Image.radial_gradient("L").point(lambda x: 255 - 0.006 * e.vignette * x).resize(image.size)
        )
        image = ImageChops.multiply(image, mask.convert("RGB"))
    return image


def render(image, edit, *, overlay=False):
    visible = Image.new("L", image.size) if overlay and edit.strokes else None
    original = crop_image(retouch(image, edit.strokes, visible=visible), edit.crop)
    stock = STOCKS.get(edit.look) if not edit.lut else None
    result = original
    if edit.amount and (edit.lut or edit.look != "Original"):
        if edit.lut:
            domain, table = lut_for(Path(edit.lut))
            result = original.point(domain).filter(table)
        elif stock:
            result = emulsion(original, stock)
        else:
            result = adjust(original, LOOKS[edit.look])
        if edit.amount < 100:
            result = Image.blend(original, result, edit.amount / 100)
    grain = min(100, edit.grain + (round(stock.grain * edit.amount / 100) if stock else 0))
    halo = min(100, edit.halation + (round(stock.halo * edit.amount / 100) if stock else 0))
    finished = finish_film(adjust(result, edit), grain, halo)
    if visible is not None:
        # Preview only. Keep the mask distinct even on black-and-white film.
        mask = crop_image(visible, edit.crop).point([round(i * 0.62) for i in range(256)])
        finished.paste((255, 56, 90), (0, 0, *finished.size), mask)
    return finished


def read_rgb(path, bounds=None):
    if hdr.is_pq(path):
        result = hdr.jpeg_image(path)
    else:
        with Image.open(path) as src:
            if bounds:
                src.draft("RGB", bounds)
            result = ImageOps.exif_transpose(src).convert("RGB")
    if bounds:
        result.thumbnail(bounds, Image.Resampling.LANCZOS)
    return result


def edited_exif(src, size, camera=(None, "")):
    # Never carry a stale thumbnail, orientation, or stale pixel dimensions.
    data = src.info.get("exif")
    make, model = camera
    if not data and not (make or model):
        return b""
    tags = piexif.load(data) if data else {"0th": {}, "GPS": {}, "Exif": {}}
    normalize_legacy_altitude(tags)
    if make is not None or model:
        sim = flight_fields(src.getexif()).get("Simulator", "")
        set_camera(tags, None if 271 in tags["0th"] else make, "" if 272 in tags["0th"] else model, sim)
    tags["thumbnail"] = None
    tags["1st"] = {}
    tags["0th"][274] = 1
    for group, key, value in (
        ("0th", 256, size[0]),
        ("0th", 257, size[1]),
        ("Exif", 40962, size[0]),
        ("Exif", 40963, size[1]),
    ):
        if key in tags[group]:
            tags[group][key] = value
    return pack_metadata(tags, data)


def export_copy(
    source, edit, folder, name, kind="PNG", limit=0, quality=96, metadata=True, camera=(None, "")
):
    if (
        not name.strip(" .")
        or any(ch in name for ch in '<>:"/\\|?*')
        or any(ord(ch) < 32 for ch in name)
    ):
        raise ValueError("Choose a filename without path characters.")
    ext = {"JPEG": ".jpg", "PNG": ".png", "WebP": ".webp", "Original": source.suffix}[kind]
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / (name.strip(" .") + ext)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".part") as out:
        tmp = Path(out.name)
    try:
        if kind == "Original":
            shutil.copyfile(source, tmp)
        else:
            image = render(read_rgb(source), edit)
            if limit:
                image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            with Image.open(source) as src:
                exif = edited_exif(src, image.size, camera) if metadata else b""
                profile = src.info.get("icc_profile") if not hdr.is_pq(source) else None
            opts: dict[str, object] = {
                "PNG": {"compress_level": 5},
                "JPEG": {"quality": quality, "subsampling": 0},
                "WebP": {"quality": quality, "lossless": quality == 100},
            }[kind]
            if kind == "JPEG" and exif:
                opts["extra"] = jpeg_captions(exif)
            with tmp.open("wb") as stream:
                image.save(stream, kind.upper(), exif=exif, icc_profile=profile, **opts)
                stream.flush()
                os.fsync(stream.fileno())
            with Image.open(tmp) as saved:
                if kind == "JPEG" and exif:
                    verify_captions(saved, exif)
                if saved.size != image.size or (
                    exif and piexif.load(exif)["GPS"] and not saved.getexif().get_ifd(34853)
                ):
                    raise ValueError("Could not verify the exported copy.")
        return publish(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
