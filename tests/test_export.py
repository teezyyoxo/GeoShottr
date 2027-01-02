import struct
import xml.etree.ElementTree as ET
import zlib

import piexif
import pytest
from PIL import Image, IptcImagePlugin

from geoshottr.develop import Edit, export_copy
from geoshottr.domain import Fix
from geoshottr.export import ExportError, export, flight_copy
from geoshottr.photo_metadata import ascii_description, jpeg_captions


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


def test_jpeg_photo_library_metadata(tmp_path):
    src = tmp_path / "arrival.png"
    Image.new("RGB", (40, 20)).save(src)
    fix = Fix("msfs", 33.749, -84.388, 3048)
    png, jpeg = export(src, fix, mode="both")
    assert jpeg.name == "arrival.jpg"
    for path in [jpeg, export_copy(png, Edit(), tmp_path, "print", "JPEG")]:
        with Image.open(path) as photo:
            gps = photo.getexif().get_ifd(34853)
            assert gps[1] == "N" and gps[3] == "W" and gps[6] == 3048
            assert gps[18] == "WGS-84" and gps[29] == fix.utc.strftime("%Y:%m:%d")
            assert photo.getexif().get_ifd(34665)[36867]
            iptc = IptcImagePlugin.getiptcinfo(photo)
            assert iptc is not None
            encoded = iptc[2, 120]
            assert isinstance(encoded, bytes)
            caption = encoded.decode("utf8")
            assert "Atlanta, GA" in caption and "10,000 ft (3,048 m)" in caption
            assert "33.74900° N" in caption and "84.38800° W" in caption
            assert ET.fromstring(photo.info["xmp"]).findtext(".//{*}li") == caption
    private = export_copy(jpeg, Edit(), tmp_path, "private", "JPEG", metadata=False)
    with Image.open(private) as photo:
        assert not photo.getexif() and "xmp" not in photo.info
        assert not IptcImagePlugin.getiptcinfo(photo)
    [moved] = export(jpeg, Fix("xp", -33, 122, -30.48), replace=True, places=False)
    with Image.open(moved) as photo:
        assert b"Atlanta" not in photo.info["xmp"]
        assert b"-100 ft" in photo.info["xmp"]
        assert photo.getexif().get_ifd(34853)[5] == b"\x01"


def test_legacy_altitude_on_new_copies_only(tmp_path):
    source = tmp_path / "legacy.jpg"
    tags = {
        "0th": {271: b"Microsoft Flight Simulator", 272: b"iPhone 19 Pro Max"},
        "GPS": {
            1: b"N",
            2: ((33, 1), (0, 1), (0, 1)),
            3: b"W",
            4: ((84, 1), (0, 1), (0, 1)),
            6: (10000, 1),
        },
    }
    Image.new("RGB", (50, 50)).save(source, exif=piexif.dump(tags))
    before = source.read_bytes()
    copies = [
        export_copy(source, Edit(), tmp_path, "version", "JPEG"),
        flight_copy(source, tmp_path, "N724GS", "JBU7244"),
    ]
    for path in copies:
        with Image.open(path) as photo:
            assert photo.getexif().get_ifd(34853)[6] == 3048
            assert b"10,000 ft" in photo.info["xmp"]
    assert source.read_bytes() == before


@pytest.mark.parametrize("make,model", [(None, ""), ("", ""), (None, "Test 35"), ("Camera", "Test 35")])
def test_multiline_flight_and_camera_on_capture_edit_and_group(tmp_path, make, model):
    src = tmp_path / "image.png"
    Image.new("RGB", (100, 80)).save(src)
    fix = Fix(
        "msfs",
        33.749,
        -84.388,
        3048,
        edition="msfs2024",
        tail="N724GS",
        flight="JBU7244",
        aircraft="Airbus A320-200",
        origin="KATL",
        destination="KJFK",
    )
    png, jpg = export(src, fix, mode="both", make=make, model=model)
    paths = [png, jpg]
    for kind in ("PNG", "JPEG", "WebP"):
        for source in (png, jpg):
            paths.append(export_copy(source, Edit(fade=24), tmp_path, "edited", kind, 60))
    for path in paths:
        with Image.open(path) as im:
            exif = im.getexif()
            assert exif.get(271) == ("Microsoft Flight Simulator" if make == "" else make)
            assert exif.get(272) == (model or None)
            assert exif.get_ifd(34853)[6] == 3048
            assert exif[270].splitlines() == [
                "JBU7244",
                "KATL -> KJFK",
                "Airbus A320-200",
                "N724GS",
                "Atlanta, GA",
                "33.74900 N  84.38800 W",
                "10,000 ft (3,048 m) MSL",
                "Microsoft Flight Simulator 2024",
            ]
            if path.suffix == ".jpg":
                text = IptcImagePlugin.getiptcinfo(im)[2, 120].decode()
                assert ET.fromstring(im.info["xmp"]).findtext(".//{*}li") == text
                assert ascii_description(text).decode() == exif[270] and "KATL → KJFK" in text
    copy = flight_copy(jpg, tmp_path, "N144AB", "AAL123", origin="KLAX", destination="KMIA")
    with Image.open(copy) as im:
        assert im.getexif()[270].splitlines()[:4] == [
            "AAL123",
            "KLAX -> KMIA",
            "Airbus A320-200",
            "N144AB",
        ]
        assert b"JBU7244" not in im.info["xmp"]
    private = export_copy(jpg, Edit(), tmp_path, "share", "JPEG", metadata=False, camera=(make, model))
    with Image.open(private) as im:
        assert not im.getexif() and "xmp" not in im.info and not IptcImagePlugin.getiptcinfo(im)


def test_custom_caption_survives_edits_and_regrouping(tmp_path):
    src = tmp_path / "shot.png"
    Image.new("RGB", (80, 60)).save(src)
    fix = Fix(
        "msfs",
        33.749,
        -84.388,
        3048,
        edition="msfs2024",
        tail="N724GS",
        aircraft="Airbus A320",
        flight="JBU7244",
        origin="KATL",
        destination="KJFK",
    )
    layout = (
        "{flight} | {route}\n{aircraft} & {tail}\n\n"
        "Café <test> ; {place} · {feet} / {meters}\n{simulator}"
    )
    expected = (
        "JBU7244 | KATL → KJFK\nAirbus A320 & N724GS\n\n"
        "Café <test> ; Atlanta, GA · 10,000 ft / 3,048 m\nMicrosoft Flight Simulator 2024"
    )
    png, jpg = export(src, fix, mode="both", caption_template=layout)
    before = jpg.read_bytes()
    for source in (png, jpg):
        edited = export_copy(source, Edit(fade=16), tmp_path, "edit", "JPEG")
        grouped = flight_copy(edited, tmp_path, "N111GS", "AAL123", origin="KJFK", destination="KRDU")
        updated = expected.replace("JBU7244 | KATL → KJFK", "AAL123 | KJFK → KRDU").replace(
            "N724GS", "N111GS"
        )
        for path, text in [(source, expected), (edited, expected), (grouped, updated)]:
            with Image.open(path) as im:
                assert im.getexif()[270] == ascii_description(text).decode()
                assert im.getexif().get_ifd(34853)[6] == 3048
                if im.format == "JPEG":
                    assert ET.fromstring(im.info["xmp"]).findtext(".//{*}li") == text
                    assert IptcImagePlugin.getiptcinfo(im)[2, 120].decode() == text
    [retagged] = export(jpg, fix, replace=True, captions=False, caption_template=layout)
    with Image.open(retagged) as im:
        assert 270 not in im.getexif() and "xmp" not in im.info and not IptcImagePlugin.getiptcinfo(im)
        assert b"Layout" not in im.getexif().get_ifd(34665)[37510]
    private = export_copy(jpg, Edit(), tmp_path, "private", "JPEG", metadata=False)
    with Image.open(private) as im:
        assert not im.getexif() and "xmp" not in im.info and not IptcImagePlugin.getiptcinfo(im)
    assert jpg.read_bytes() == before


def test_optional_caption_fields_and_single_line_without_place(tmp_path):
    src = tmp_path / "shot.png"
    Image.new("RGB", (80, 60)).save(src)
    fix = Fix("xp", 33.749, -84.388, -30.48, edition="xp12")
    layout = "Trip {flight} from {origin} to {destination}\nNear {place}\nAt {feet}"
    [jpg] = export(src, fix, places=False, mode="jpeg", caption_template=layout)
    with Image.open(jpg) as im:
        assert im.getexif()[270] == "At -100 ft"
        assert IptcImagePlugin.getiptcinfo(im)[2, 120] == b"At -100 ft"
    grouped = flight_copy(jpg, tmp_path, "N123GS", "AAL1", origin="KJFK", destination="KRDU")
    with Image.open(grouped) as im:
        assert im.getexif()[270] == "Trip AAL1 from KJFK to KRDU\nAt -100 ft"
    [empty] = export(src, fix, mode="jpeg", caption_template="Only {flight}")
    with Image.open(empty) as im:
        assert 270 not in im.getexif() and "xmp" not in im.info
    with Image.open(flight_copy(empty, tmp_path, "N111GS", "JBU7")) as im:
        assert im.getexif()[270] == "Only JBU7"
        assert IptcImagePlugin.getiptcinfo(im)[2, 120] == b"Only JBU7"


def test_captions_off_keeps_camera_and_gps(tmp_path):
    src = tmp_path / "input.png"
    Image.new("RGB", (40, 20)).save(src)
    fix = Fix("xp", 33.749, -84.388, 3048, edition="xp12")
    [jpg] = export(src, fix, mode="jpeg", captions=False, make="", model="Cam")
    [other] = export(src, fix, mode="jpeg")
    [replaced] = export(other, fix, replace=True, captions=False, make="", model="Cam")
    for path in [
        jpg,
        replaced,
        export_copy(jpg, Edit(), tmp_path, "test", "JPEG", camera=("Other", "Other")),
        flight_copy(jpg, tmp_path, "N724GS", ""),
    ]:
        with Image.open(path) as im:
            exif = im.getexif()
            assert exif[271] == "X-Plane" and exif[272] == "Cam"
            assert 270 not in exif and "xmp" not in im.info and not IptcImagePlugin.getiptcinfo(im)
            assert exif.get_ifd(34853)[6] == 3048


def test_preserve_external_description_and_replace_older_caption(tmp_path):
    from geoshottr.export import make_exif

    fix = Fix("msfs", 33.749, -84.388, 3048, edition="msfs2020", tail="N724GS")
    src = tmp_path / "external.jpg"
    old = piexif.load(make_exif(None, fix, place="Atlanta, GA"))
    old["0th"][270] = b"Atlanta, GA"
    data = piexif.dump(old)
    Image.new("RGB", (40, 20)).save(src, exif=data, extra=jpeg_captions(data, legacy=True))
    [updated] = export(src, Fix("xp", 48.8566, 2.3522, 200, edition="xp11"), replace=True)
    with Image.open(updated) as im:
        assert "Atlanta" not in im.getexif()[270] and "Paris, France" in im.getexif()[270]
        assert b"X-Plane 11" in im.info["xmp"] and b"Atlanta" not in im.info["xmp"]
    old["0th"][270] = b"Photographer's description"
    Image.new("RGB", (40, 20)).save(src, exif=piexif.dump(old))
    [preserved] = export(src, fix, replace=True)
    with Image.open(preserved) as im:
        assert im.getexif()[270] == "Photographer's description"
