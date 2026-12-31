import json
import os
import shutil
import subprocess

import pytest
from PIL import Image

from geoshottr.domain import Fix
from geoshottr.export import export


def test_exiftool(tmp_path):
    reader = os.getenv("EXIFTOOL") or shutil.which("exiftool")
    if not reader:
        pytest.skip("Install ExifTool for independent readback")
    src = tmp_path / "photo.png"
    Image.new("RGB", (120, 80)).save(src)
    for path in export(src, Fix("xp", -33.1234567, 122.9876543, -30.48), mode="both"):
        output = subprocess.run(
            [
                reader,
                "-j",
                "-n",
                "-Composite:GPSLatitude",
                "-Composite:GPSLongitude",
                "-Composite:GPSAltitude",
                str(path),
            ],
            capture_output=True,
            input=b"\n",
            timeout=15,
            check=True,
        )
        tags = json.JSONDecoder().raw_decode(output.stdout.decode("utf8"))[0][0]
        assert abs(tags["GPSLatitude"] + 33.1234567) < 1e-6
        assert abs(tags["GPSLongitude"] - 122.9876543) < 1e-6
        assert abs(tags["GPSAltitude"] + 30.48) < 0.01


@pytest.mark.parametrize("size", [(3840, 2160), (5120, 2880), (7680, 4320)])
def test_high_resolution(tmp_path, size):
    path = tmp_path / "shot.png"
    Image.new("RGB", size, (0, 3, 17)).save(path)
    [out] = export(path, Fix("msfs", 1, -2, 3048))
    raw = out.read_bytes()
    offset = raw.index(b"eXIf") - 4
    length = int.from_bytes(raw[offset : offset + 4], "big")
    assert raw[:offset] + raw[offset + length + 12 :] == path.read_bytes()


def test_write_failure_and_partial_pair(tmp_path, monkeypatch):
    src = tmp_path / "input.png"
    Image.new("RGB", (80, 60)).save(src)
    data = src.read_bytes()

    def full(*_, **kwargs):
        raise OSError(28, "Disk full")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError):
        export(src, Fix("xp", 1, 2, 3))
    out = tmp_path / "Geotagged"
    assert not list(out.iterdir())
    monkeypatch.undo()
    monkeypatch.setattr(Image.Image, "save", full)
    with pytest.raises(OSError):
        export(src, Fix("xp", 1, 2, 3), mode="both")
    assert list(out.iterdir()) == [out / src.name]
    assert src.read_bytes() == data
