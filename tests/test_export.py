import struct
import zlib

import pytest
from PIL import Image

from geoshottr.domain import Fix
from geoshottr.export import ExportError, export


def block(kind, data=b""):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


@pytest.mark.parametrize("depth", [8, 16])
@pytest.mark.parametrize(
    "lat,lon,h", [(0, 0, 0), (-90, 180, -30.48), (90, -180, 3048), (-33.1234, -43.999999999999, 1.99)]
)
def test_png(tmp_path, depth, lat, lon, h):
    src = tmp_path / "shot.PNG"
    body = zlib.compress(b"\0" + bytes(range(depth)))
    author = block(b"tEXt", b"Microsoft.GameDVR.Author\0test")
    original = (
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", struct.pack(">IIBBBBB", 2, 1, depth, 6, 0, 0, 0))
        + block(b"gAMA", struct.pack(">I", 45455))
        + author
        + block(b"IDAT", body[:4])
        + block(b"IDAT", body[4:])
        + block(b"IEND")
    )
    src.write_bytes(original)
    fix = Fix("msfs", lat, lon, h)
    [out] = export(src, fix, private=True)
    data = out.read_bytes()
    i = data.index(b"eXIf") - 4
    assert data[:i] + data[i + 12 + int.from_bytes(data[i : i + 4], "big") :] == original.replace(
        author, b""
    )
    assert data.index(b"eXIf") < data.index(b"IDAT")
    assert src.read_bytes() == original
    assert export(src, fix)[0] != out
    with pytest.raises(ExportError):
        export(out, fix)
    [another] = export(out, fix, replace=True)
    assert another.read_bytes().count(b"eXIf") == 1
    for bad in [original[:-5], original[:-8] + b"12345678", original + original]:
        src.write_bytes(bad)
        with pytest.raises(ExportError):
            export(src, fix)
    assert not list(out.parent.glob("*.part"))


def test_jpeg_and_palette(tmp_path):
    src = tmp_path / "image.png"
    exif = Image.Exif()
    exif[274] = 3
    Image.new("P", (100, 100)).save(src, exif=exif, transparency=0, icc_profile=b"demo")
    fix = Fix("xp", -10, 20, 3000)
    out, jpg = export(src, fix, mode="both")
    with Image.open(out) as im:
        assert (
            im.info["icc_profile"] == b"demo"
            and im.info["transparency"] == 0
            and im.getexif()[274] == 3
        )
    [next_image] = export(jpg, fix, replace=True)
    assert jpg.read_bytes().split(b"\xff\xda", 1)[1] == next_image.read_bytes().split(b"\xff\xda", 1)[1]
    with pytest.raises(ExportError):
        export(src, fix, template="../{name}")
    with pytest.raises(ValueError):
        Fix("xp", float("nan"), 0, 0)
