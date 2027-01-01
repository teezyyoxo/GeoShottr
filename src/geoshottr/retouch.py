"""Local brush masks, in uncropped, orientation-corrected image coordinates."""

from dataclasses import dataclass
from math import ceil, floor
from statistics import median

from PIL import Image, ImageDraw, ImageFilter, ImageOps

Point = tuple[float, float]


@dataclass(frozen=True)
class Stroke:
    tool: str
    points: tuple[Point, ...]
    diameter: float  # fraction of full image width, independent of crop and preview scale
    feather: int = 35
    opacity: int = 100
    offset: Point = (0, 0)

    def __post_init__(self):
        if not (
            self.tool in ("heal", "clone", "erase", "handle")
            and 1 <= len(self.points) <= 16384
            and (self.tool != "handle" or len(self.points) == 2)
            and all(0 <= x <= 1 and 0 <= y <= 1 for x, y in self.points)
            and 0 < self.diameter <= 1
            and 0 <= self.feather <= 100
            and 1 <= self.opacity <= 100
            and len(self.offset) == 2
            and all(-1 <= x <= 1 for x in self.offset)
        ):
            raise ValueError("Invalid brush stroke")

    @classmethod
    def load(cls, data):
        return cls(
            **{
                **data,
                "points": tuple(tuple(p) for p in data["points"]),
                "offset": tuple(data["offset"]),
            }
        )


def toolbar(image):
    """Locate the thin symmetrical MSFS line and the short central triangle below it."""
    w, h = image.size
    if w < 320 or h < 360 or w < h / 2:
        return None
    scale = max(0.5, h / 1440)
    step = max(2, round(scale * 5))
    center = w // 2
    band = image.crop((0, 0, w, round(h * 0.1) + step)).convert("L")
    pixels = band.load()
    offsets = [round(w * v / 1000) for v in (16, 24, 33, 42, 51, 60, 69, 78, 87)]

    def response(y):
        return min(
            median(
                pixels[x, y] - max(pixels[x, y - step], pixels[x, y + step])
                for x in (center + sign * dx for dx in offsets)
            )
            for sign in (-1, 1)
        )

    y = max(range(step, round(h * 0.075)), key=response)
    if response(y) < 14:
        return None

    # Distinguish the handle from a horizon, window edge, or a straight HUD line.
    def triangle(depth):
        row = y + round(depth * scale)
        return pixels[center, row] - max(
            pixels[center + sign * round(24 * scale), row] for sign in (-1, 1)
        )

    if min(triangle(4), triangle(7)) < 14 or triangle(19) > 12:
        return None
    radius = min(0.24 * w, max(0.185 * w, 470 * scale))
    return Stroke(
        "handle",
        (((center - radius) / w, (y + 0.5) / h), ((center + radius) / w, (y + 0.5) / h)),
        min(0.08, max(7, round(scale * 12)) / w),
        30,
    )


def mask_patch(size, stroke):
    w, h = size
    points = [(min(w - 1, round(x * w)), min(h - 1, round(y * h))) for x, y in stroke.points]
    diameter = max(1, round(stroke.diameter * w))
    radius = diameter / 2
    margin = ceil(diameter * 3) + 4
    xs, ys = zip(*points, strict=True)
    left, top = max(0, min(xs) - margin), max(0, min(ys) - margin)
    box = (left, top, min(w, max(xs) + margin + 1), min(h, max(ys) + margin + 1))
    mask = Image.new("L", (box[2] - left, box[3] - top))
    brush = ImageDraw.Draw(mask)
    local = [(x - left, y - top) for x, y in points]
    if len(local) > 1:
        brush.line(local, fill=255, width=diameter, joint="curve")
    for x, y in (local[0], local[-1]):
        if diameter <= 1:
            brush.point((x, y), fill=255)
        else:
            x0, y0 = floor(x - (diameter - 1) / 2), floor(y - (diameter - 1) / 2)
            brush.ellipse((x0, y0, x0 + diameter - 1, y0 + diameter - 1), fill=255)
    if stroke.tool == "handle":
        x, y = w // 2 - left, local[0][1]
        brush.polygon(((x - 4 * radius, y), (x + 4 * radius, y), (x, y + 3.7 * radius)), fill=255)
    spread = radius * stroke.feather / 300
    alpha = mask.filter(ImageFilter.GaussianBlur(spread)) if spread >= 0.25 else mask
    if stroke.opacity != 100:
        alpha = alpha.point([round(i * stroke.opacity / 100) for i in range(256)])
    return box, mask, alpha


def heal(patch, mask):
    """Pull surrounding colors through a pyramid, pushing detail back only from unmasked pixels."""
    valid = ImageOps.invert(mask)
    if not valid.getbbox():
        return patch
    # Pillow resizes RGBA in premultiplied space. Covered pixels have zero
    # weight at every scale, so a bright overlay cannot bleed into its repair.
    layer = patch.copy()
    layer.putalpha(valid)
    levels = []
    # Do not seed the repair with a nearly transparent coarse sample. Its
    # premultiplied 8-bit channels have too little precision to preserve color.
    while layer.getchannel("A").getextrema()[0] < 128:
        levels.append(layer)
        layer = layer.resize(((layer.width + 1) // 2, (layer.height + 1) // 2), Image.Resampling.BOX)
        if layer.size == (1, 1):
            break
    fill = layer.convert("RGB")
    for level in reversed(levels):
        fill = fill.resize(level.size, Image.Resampling.BILINEAR)
        fill.paste(level.convert("RGB"), mask=level.getchannel("A"))
        fill = fill.filter(ImageFilter.GaussianBlur(0.85))
    return fill


def repair_handle(patch, mask):
    """Bridge the narrow HUD line vertically, keeping the sky's color gradient.

    Treat the central arrow separately from the shallower runs on either side.
    Pulling the entire line through a rounded 8-bit pyramid can leave a seam.
    """
    bounds = mask.getbbox()
    if not bounds:
        return patch
    left, top, right, bottom = bounds
    sample = 3
    if top < sample or bottom + sample >= patch.height:
        return heal(patch, mask)
    result = patch.copy()
    # Only the triangle and round ends change depth. Batch equal columns so
    # the long horizontal runs cost a handful of native resampling calls.
    columns = mask.crop(bounds).transpose(Image.Transpose.TRANSPOSE).tobytes()
    height = bottom - top

    def span(x):
        start = (x - left) * height
        column = columns[start : start + height]
        return top + column.find(b"\xff"), top + column.rfind(b"\xff") + 1

    x = left
    while x < right:
        a, b = span(x)
        end = x + 1
        while end < right and span(end) == (a, b):
            end += 1
        width = end - x
        sample_rows = Image.new("RGB", (width, 2))
        for row, y in enumerate((a - sample, b)):
            color = patch.crop((x, y, end, y + sample)).resize((width, 1), Image.Resampling.BOX)
            sample_rows.paste(color, (0, row))
        # Sampling band centers are sample/2 pixels beyond each edge.
        pad = sample / (2 * (b - a + sample))
        bridge = sample_rows.resize(
            (width, b - a), Image.Resampling.BILINEAR, box=(0, 0.5 + pad, width, 1.5 - pad)
        )
        result.paste(bridge, (x, a))
        x = end
    return result


def retouch(image, strokes, *, visible=None):
    if not strokes:
        return image
    result = image.copy()
    for stroke in strokes:
        box, mask, alpha = mask_patch(image.size, stroke)
        if stroke.tool == "erase":
            replacement = image.crop(box)
        elif stroke.tool == "clone":
            dx, dy = round(stroke.offset[0] * image.width), round(stroke.offset[1] * image.height)
            x, y, r, b = box
            src = (x + dx, y + dy, r + dx, b + dy)
            replacement = result.crop(src)
            # Do not paint black if a sampled area runs off the photo.
            bounds = ImageDraw.Draw(alpha)
            if src[0] < 0:
                bounds.rectangle((0, 0, -src[0] - 1, alpha.height), fill=0)
            if src[1] < 0:
                bounds.rectangle((0, 0, alpha.width, -src[1] - 1), fill=0)
            if src[2] > image.width:
                bounds.rectangle((max(0, image.width - src[0]), 0, alpha.width, alpha.height), fill=0)
            if src[3] > image.height:
                bounds.rectangle((0, max(0, image.height - src[1]), alpha.width, alpha.height), fill=0)
        elif stroke.tool == "handle":
            replacement = repair_handle(result.crop(box), mask)
        else:
            replacement = heal(result.crop(box), mask)
        result.paste(replacement, box, alpha)
        if visible is not None:
            visible.paste(0 if stroke.tool == "erase" else 255, box, alpha)
    return result
