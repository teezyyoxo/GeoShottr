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
installer = base + "windows-x64-setup.exe"
windows = {portable, installer}
source = f"https://github.com/teezyyoxo/GeoShottr/blob/v{version}"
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
    # Relative README links do not resolve from the GitHub release page.
    return block.strip().replace("](docs/", f"]({source}/docs/")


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
        if (
            z.namelist().count("GeoShottr.exe") != 1
            or "_internal/pyproject.toml" not in z.namelist()
            or z.testzip()
        ):
            raise ValueError("Invalid portable ZIP")
        with z.open("GeoShottr.exe") as f:
            hashes["GeoShottr.exe (inside the Windows ZIP)"] = hashlib.file_digest(
                f, "sha256"
            ).hexdigest()
    display = version + ("-dev" if local and "-" not in version else "")
    platforms = (
        "This preview includes Windows x64 packages only. Both are unsigned."
        if names == windows and local
        else "The macOS and Linux builds target X-Plane only. Check signing before installing."
    )
    notes = f"""## GeoShottr {display} · Build `{build_id}`

**Choose one Windows x64 download.** Both contain the same app.

- **Installer** · Run `{installer}` for a Start menu entry and in-place upgrades.
- **Portable** · Extract all of `{portable}`. Run `GeoShottr.exe` beside the `_internal` folder.

{platforms} Quit the previous version first. Close the simulator before updating add-ons in **••• → Settings → Toolbar**. The in-app updater checks stable releases only.

### What’s new

- Browse full-resolution photos with **←** and **→**. Choose **Edit** for six film looks, offline retouching and reversible edits. Gallery exports are SDR.
- Group screenshots into flight folders manually or automatically. Connect SimBrief if you want route and aircraft details from a matching plan.
- Customize flight captions, camera make and model in **Settings → Experimental**. Sync the tagged JPEG to Apple Photos and keep the lossless PNG.
- Try two native capture options for Microsoft Flight Simulator 2024. Window capture saves one tagged file in PNG or JPEG mode, or two with **PNG + JPG**. Native and monitored captures also keep the source.

In-flight controls and X-Plane 11 and 12 still need live testing. [Setup guide]({source}/docs/GUIDE.md) · [Changelog]({source}/CHANGELOG.md) · [Test results]({source}/docs/VALIDATION.md)

{capture_notes()}

## SHA-256

| File | SHA-256 |
| --- | --- |
"""
    notes += "".join(f"| {name} | `{value}` |\n" for name, value in hashes.items())
    notes += f"""
Run the command for your download in PowerShell and compare the result with the matching row.

```powershell
Get-FileHash .\\{installer} -Algorithm SHA256
Get-FileHash .\\{portable} -Algorithm SHA256
```
"""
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
