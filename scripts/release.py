"""Derive release notes and checksum file from the exact packaged bytes."""

import argparse
import hashlib
import re
import runpy
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
build_id = runpy.run_path(str(ROOT / "src/geoshottr/build_info.py"))["BUILD_ID"]
base = f"GeoShottr-{version}-"
portable = base + "windows-x64.zip"
windows = {portable, base + "windows-x64-setup.exe"}
expected = windows | {
    base + name
    for name in ("linux-x64.AppImage", "linux-x64.tar.gz", "macos-arm64.dmg", "macos-x86_64.dmg")
}
manifest = "SHA256SUMS.txt"


def validate(tag):
    number = r"(?:0|[1-9]\d*)"
    if (
        not re.fullmatch(
            rf"v{number}\.{number}\.{number}(?:-(?:dev|(?:alpha|beta|rc)\.){number})?", tag
        )
        or tag != "v" + version
    ):
        raise ValueError("Tag must match the version in pyproject.toml")
    check_build((ROOT / "CHANGELOG.md").read_text("utf8"))


def check_build(changelog):
    header = re.search(r"^## (\S+).*?$", changelog, re.M)
    ids = re.findall(r"^### Build (.*)$", changelog, re.M)
    if (
        not header
        or header[1] != version
        or not changelog[header.end() :].startswith(f"\n\n### Build `{build_id}`\n")
        or not ids
        or len(set(ids)) != len(ids)
        or any(not re.fullmatch(r"`[a-z0-9]{6}`", code) for code in ids)
    ):
        raise ValueError("The latest changelog entry must match the version and unique build ID")


def capture_notes():
    doc = (ROOT / "README.md").read_text("utf8")
    _, start, body = doc.partition("<!-- capture-notes -->")
    block, end, _ = body.partition("<!-- /capture-notes -->")
    if not start or not end or not block.strip().startswith("> [!IMPORTANT]"):
        raise ValueError("Missing README capture callout")
    return block.strip()


def contents(folder, local=False):
    names = {file.name for file in folder.iterdir()} - {manifest}
    if (not local and names != expected) or (local and not windows <= names <= expected):
        raise ValueError(f"Unexpected or missing assets: {names ^ expected}")
    hashes = {}
    for name in sorted(names):
        with (folder / name).open("rb") as f:
            hashes[name] = hashlib.file_digest(f, "sha256").hexdigest()
    checks = "".join(f"{value}  {name}\n" for name, value in hashes.items())
    with zipfile.ZipFile(folder / portable) as z:
        if z.namelist().count("GeoShottr.exe") != 1 or z.testzip():
            raise ValueError("Invalid portable ZIP")
        with z.open("GeoShottr.exe") as f:
            hashes["GeoShottr.exe (inside the Windows ZIP)"] = hashlib.file_digest(
                f, "sha256"
            ).hexdigest()
    display = version + ("-dev" if local and "-" not in version else "")
    notes = f"""## GeoShottr {display} · Build `{build_id}`

Keep every pixel of your PNG screenshots with GPS, altitude and offline place names.
Choose your screenshot folders in the tour. Browse older Geotagged photos and edit versions in Gallery. Follow your flight on the live map.

- **Windows** supports MSFS 2020 and 2024 and experimental X-Plane 11 and 12. Extract the complete ZIP or run Setup.
- **macOS and Linux** target X-Plane only. X-Plane and both in-flight integrations need live flight testing.
- Choose manual or automatic flight folders in setup. SimBrief is optional. Tagged images can include the aircraft registration and flight number.
- Choose **Scan for simulators** in setup and enable each edition and optional add-on separately.
- The MSFS shortcut and toolbar save one tagged file by default. **PNG + JPG** saves two tagged files. Originals in monitored folders stay untouched.
- Try the filmstrip, six film looks and offline Heal, Clone and Erase brushes. Open Retouch to remove the MSFS toolbar handle.
- Gallery edits export in SDR. Keep the original for HDR and for restoring earlier edits. Stable updates are optional in Settings.
- Publisher signing and macOS notarization are not assumed.

{capture_notes()}

## SHA-256

| File | SHA-256 |
| --- | --- |
"""
    notes += "".join(f"| {name} | `{value}` |\n" for name, value in hashes.items())
    notes += f"\nCheck the downloaded ZIP in PowerShell.\n\n```powershell\nGet-FileHash .\\{portable} -Algorithm SHA256\n```\n"
    return checks, notes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="v" + version)
    parser.add_argument("--check-tag", action="store_true")
    parser.add_argument(
        "--local", action="store_true", help="Allow Windows previews with optional native packages"
    )
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    validate(args.tag)
    if args.check_tag:
        return
    assets = Path("artifacts")
    build = Path("build")
    build.mkdir(exist_ok=True)
    checks, notes = contents(args.verify or assets, args.local)
    if args.verify:
        if not (
            checks
            == (args.verify / manifest).read_text("utf8")
            == (assets / manifest).read_text("utf8")
            and notes.strip()
            == (build / "draft.md").read_text("utf8").strip()
            == (build / "notes.md").read_text("utf8").strip()
        ):
            raise ValueError("Downloaded assets, manifest or draft notes differ")
    else:
        (assets / manifest).write_text(checks, "utf8", newline="\n")
        (build / "notes.md").write_text(notes, "utf8", newline="\n")
        print(checks)


if __name__ == "__main__":
    main()
