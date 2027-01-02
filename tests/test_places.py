import pytest
from PIL import Image

from geoshottr.domain import Fix
from geoshottr.export import export
from geoshottr.places import lookup


@pytest.mark.parametrize(
    "lat,lon,label",
    [
        (33.749, -84.388, "Atlanta, GA"),
        (48.8566, 2.3522, "Paris, France"),
        (40, -40, "North Atlantic Ocean"),
        (-30, -20, "South Atlantic Ocean"),
        (20, -165, "North Pacific Ocean"),
        (40.6609964, -74.0270239, "New York City, NY"),
    ],
)
def test_place(tmp_path, lat, lon, label):
    assert lookup(lat, lon) == label
    src = tmp_path / "capture.png"
    Image.new("RGB", (60, 60)).save(src)
    for p in export(src, Fix("xp", lat, lon, 100), mode="both"):
        with Image.open(p) as im:
            exif = im.getexif()
            assert exif[270].splitlines()[0] == label
            assert exif[270].splitlines()[-1] == "X-Plane"
            assert bytes(exif[40091]).decode("utf-16le").rstrip("\0") == label
    [other] = export(src, Fix("xp", lat, lon, 100), places=False)
    with Image.open(other) as im:
        assert label not in im.getexif()[270] and 40091 not in im.getexif()
