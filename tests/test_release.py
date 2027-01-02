import hashlib
import importlib.util
import re
import runpy
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

from geoshottr import diagnostics

release = runpy.run_path(str(Path(__file__).parents[1] / "scripts/release.py"))


@pytest.mark.parametrize("module", ["PIL.ImageMath", "PIL._imagingmath"])
def test_packaged_self_test_rejects_imagemath(monkeypatch, module):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if name == module else None)
    with pytest.raises(RuntimeError, match=re.escape(module)):
        diagnostics.self_test()


def test_version():
    validate = release["validate"]
    validate("v" + release["version"])
    for tag in ("v1.0.0", "HEAD", "v20", "v2.0.0;"):
        with pytest.raises(ValueError):
            validate(tag)


@pytest.mark.parametrize(
    ("version", "tagged", "display", "dev"),
    [
        ("2.0.0-dev1", False, "2.0.0-dev1", True),
        ("2.0.0-dev1", True, "2.0.0-dev1", True),
        ("2.0.0", False, "2.0.0-dev", True),
        ("2.0.0", True, "2.0.0", False),
    ],
)
def test_packaged_version(tmp_path, monkeypatch, version, tagged, display, dev):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    if tagged:
        (tmp_path / "release-version.txt").write_text(version)
    info = runpy.run_path(str(Path(__file__).parents[1] / "src/geoshottr/__init__.py"))
    assert info["VERSION"] == "2.0.0"
    assert info["DISPLAY_VERSION"] == display
    assert info["DEVELOPMENT"] is dev


def test_digests(tmp_path):
    for name in release["expected"]:
        (tmp_path / name).write_bytes(b"sample")
    with zipfile.ZipFile(tmp_path / release["portable"], "w") as z:
        z.writestr("GeoShottr.exe", b"program")
        z.writestr("_internal/pyproject.toml", b"[project]")
    manifest, notes = release["contents"](tmp_path)
    assert notes.startswith(f"## GeoShottr {release['version']} · Build")
    if "-" in release["version"]:
        assert release["contents"](tmp_path, local=True) == (manifest, notes)
    assert release["build_id"] in notes
    highlights = release["highlights"]()
    assert highlights and highlights in notes
    assert "### Build" not in highlights and "## " not in highlights
    assert release["capture_notes"]() in notes
    assert "HDR" in notes and "8K" in notes and "output resolution" in notes
    assert len(manifest.splitlines()) == 6
    assert release["manifest"] not in manifest
    assert hashlib.sha256(b"program").hexdigest() in notes
    for line in manifest.splitlines():
        digest, name = line.split("  ")
        assert digest == hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
        assert digest in notes
    (tmp_path / "unexpected").touch()
    with pytest.raises(ValueError):
        release["contents"](tmp_path)


def test_windows_release_offers_complete_portable_or_setup(tmp_path):
    (tmp_path / release["installer"]).write_bytes(b"setup")
    archive = tmp_path / release["portable"]
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("GeoShottr.exe", b"program")
    with pytest.raises(ValueError, match="Invalid portable ZIP"):
        release["contents"](tmp_path, local=True)
    with zipfile.ZipFile(archive, "a") as z:
        z.writestr("_internal/pyproject.toml", b"[project]")
    manifest, notes = release["contents"](tmp_path, local=True)
    assert len(manifest.splitlines()) == 2
    assert "Windows x64 packages only" in notes and "_internal" in notes
    assert "](docs/" not in notes
    assert f"{release['source']}/docs/GUIDE.md#native-msfs-2024-capture" in notes


def test_build_id_and_history(tmp_path):
    root = Path(__file__).parents[1]
    for filename in ("pyproject.toml", "CHANGELOG.md", "src/geoshottr/build_info.py"):
        (tmp_path / filename).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy(root / filename, tmp_path / filename)
    stamp = runpy.run_path(str(root / "scripts/stamp_build.py"))["stamp"]
    changes = tmp_path / "CHANGELOG.md"
    initial = changes.read_text("utf8")
    release["check_build"](initial)
    old = release["build_id"]
    assert re.fullmatch("[a-z0-9]{6}", old)
    for bad in [old.upper(), old + "x", "other"]:
        with pytest.raises(ValueError):
            release["check_build"](initial.replace(old, bad))
    ids = [stamp(tmp_path, "Test build") for _ in range(2)]
    assert len({*ids, old}) == 3
    for code in ids:
        assert re.fullmatch("[a-z0-9]{6}", code) and not code.isdigit() and not code.isalpha()
        assert f"### Build `{code}`" in changes.read_text("utf8")
    assert old in changes.read_text("utf8")
    assert runpy.run_path(str(tmp_path / "src/geoshottr/build_info.py"))["BUILD_ID"] == ids[-1]
    with pytest.raises(ValueError):
        release["check_build"](changes.read_text("utf8"))
