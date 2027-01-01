"""Original film profiles. Color curves, warm highlight diffusion and repeatable luminance grain."""

from dataclasses import dataclass
from functools import lru_cache
from random import Random
from statistics import NormalDist

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps


@dataclass(frozen=True)
class Stock:
    description: str
    red: tuple[int, ...]
    green: tuple[int, ...]
    blue: tuple[int, ...]
    saturation: float
    grain: int
    halo: int


# Densities at 0, 32, 64, 128, 192, 224, 255. Individual toes and shoulders
# preserve the hues of near-black cockpits and near-white cloud edges.
STOCKS = {
    "Daylight 100": Stock(
        "Fine grain, neutral skies and soft highlights",
        (8, 29, 65, 139, 205, 232, 249),
        (10, 33, 68, 137, 201, 229, 247),
        (13, 39, 76, 139, 197, 224, 241),
        1.06,
        12,
        5,
    ),
    "Amber 200": Stock(
        "Honey highlights and warm midtones",
        (12, 38, 80, 158, 221, 243, 253),
        (9, 32, 66, 137, 204, 232, 247),
        (16, 37, 68, 117, 177, 210, 236),
        1.13,
        26,
        14,
    ),
    "Pastel 400": Stock(
        "Muted greens, lifted shadows and pink highlights",
        (25, 50, 86, 151, 210, 234, 249),
        (26, 54, 85, 143, 196, 220, 240),
        (34, 60, 89, 144, 194, 221, 243),
        0.82,
        34,
        16,
    ),
    "Tungsten 800": Stock(
        "Cool shadows with a red glow around bright lights",
        (8, 19, 43, 109, 200, 243, 255),
        (13, 34, 72, 137, 193, 221, 244),
        (26, 56, 102, 167, 218, 240, 251),
        1.02,
        49,
        78,
    ),
    "Slide 50": Stock(
        "Deep blacks and saturated color",
        (1, 15, 48, 129, 216, 242, 253),
        (2, 19, 56, 132, 211, 237, 250),
        (6, 28, 72, 145, 216, 237, 250),
        1.32,
        9,
        0,
    ),
    "Mono 1600": Stock(
        "High contrast black and white with coarse grain",
        (6, 20, 51, 144, 221, 242, 253),
        (6, 20, 51, 144, 221, 242, 253),
        (6, 20, 51, 144, 221, 242, 253),
        0,
        74,
        0,
    ),
}


@lru_cache(maxsize=12)
def curves(stock):
    stops = (0, 32, 64, 128, 192, 224, 255)
    result: list[int] = []
    for channel in (stock.red, stock.green, stock.blue):
        for j, (low, high) in enumerate(zip(stops[:-1], stops[1:], strict=True)):
            result.extend(
                round(channel[j] + (i - low) * (channel[j + 1] - channel[j]) / (high - low))
                for i in range(low, high)
            )
        result.append(channel[-1])
    return result


def emulsion(image, stock):
    if stock.saturation == 0:
        image = ImageOps.grayscale(image).convert("RGB")
    else:
        image = ImageEnhance.Color(image).enhance(stock.saturation)
    return image.point(curves(stock))


@lru_cache(maxsize=8)
def grain_field(size):
    # Stable for every preview and export. Bound the cache independently of sensor resolution.
    noise = Image.frombytes("L", size, Random(35400).randbytes(size[0] * size[1]))
    distribution = NormalDist()
    return noise.point([128 + round(24 * distribution.inv_cdf((i + 0.5) / 256)) for i in range(256)])


def finish_film(image, grain, halo):
    if not grain and not halo:
        return image
    light = image.convert("L")
    if halo:
        hot = light.point([max(0, min(255, (i - 168) * 4)) for i in range(256)])
        glow = hot.filter(ImageFilter.GaussianBlur(max(1, image.width / 175)))
        bleed = ImageChops.subtract(glow, hot)
        channels = image.split()
        image = Image.merge(
            "RGB",
            tuple(
                ImageChops.screen(band, bleed.point([round(v * gain * halo / 100) for v in range(256)]))
                for band, gain in zip(channels, (0.93, 0.29, 0.09), strict=True)
            ),
        )
    if grain:
        width, height = image.size
        scale = max(1, max(width, height) / 3200)
        size = (max(1, round(width / scale)), max(1, round(height / scale)))
        noise = grain_field(size)
        if size != image.size:
            noise = noise.resize(image.size, Image.Resampling.BILINEAR)
        # The grain is strongest in the midtones, and falls away near clipping.
        strength = light.point(
            [
                round(255 * (0.24 + 0.76 * 4 * (v / 255) * (1 - v / 255)) * grain / 100)
                for v in range(256)
            ]
        )
        delta = Image.composite(noise, Image.new("L", image.size, 128), strength)
        image = ImageChops.add(image, delta.convert("RGB"), scale=1, offset=-128)
    return image
