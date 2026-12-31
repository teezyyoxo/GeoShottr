"""Discover candidate installations and manage only files with a verified ownership record."""

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import ROOT, VERSION
from .config import DATA, atomic
from .simulators import SHORT, supported

RECORD = ".geoshottr.json"
REGISTRY = DATA / "addons.json"
MSFS_PROFILES = {
    "msfs2020": ("FlightSimulator", "Microsoft Flight Simulator"),
    "msfs2024": ("Limitless", "Microsoft Flight Simulator 2024"),
}
XP_EXECUTABLES = {"win32": "X-Plane.exe", "darwin": "X-Plane.app", "linux": "X-Plane-x86_64"}


def community_folder(kind, packages):
    """Keep an existing toolbar in place to avoid loading a second copy."""
    shared = packages / "Community"
    dedicated = packages / "Community2024"
    if (
        kind == "msfs2024"
        and dedicated.is_dir()
        and ((dedicated / "geoshottr-toolbar").exists() or not (shared / "geoshottr-toolbar").exists())
    ):
        return dedicated
    return shared


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


@dataclass(frozen=True)
class Install:
    kind: str
    root: Path
    edition: str = "Manual"
    detected: bool = False

    @property
    def xp(self):
        return self.kind.startswith("xp")

    @property
    def simulator(self):
        return SHORT[self.kind]

    @property
    def label(self):
        return f"{self.simulator} · {self.edition}"

    @property
    def target(self):
        return (
            self.root / "Resources" / "plugins" / "GeoShottr"
            if self.xp
            else self.root / "geoshottr-toolbar"
        )

    @property
    def valid(self):
        if not self.xp:
            return (
                sys.platform == "win32"
                and self.root.is_dir()
                and (
                    self.root.name.lower() == "community"
                    or (self.kind == "msfs2024" and self.root.name.lower() == "community2024")
                )
            )
        exe = XP_EXECUTABLES.get(sys.platform, XP_EXECUTABLES["linux"])
        return (self.root / exe).exists() and self.target.parent.is_dir()

    @property
    def installed(self):
        try:
            return json.loads((self.target / RECORD).read_text("utf8"))["version"]
        except (OSError, ValueError, KeyError, TypeError):
            return None


def store_installed(family):
    """Check Windows package registration, even before the first sim launch."""
    if sys.platform != "win32":
        return False
    import ctypes as c

    try:
        packages = c.WinDLL("kernel32").GetPackagesByPackageFamily
        count, length = c.c_uint32(), c.c_uint32()
        result = packages(c.c_wchar_p(family), c.byref(count), None, c.byref(length), None)
        return result in (0, 122) and count.value > 0
    except (OSError, AttributeError):
        return False


def discover(home=None):
    system = home is None
    home = home or Path.home()
    local = home / "AppData/Local"
    found: list[Install] = []
    steam_targets: dict[str, Path] = {}
    if sys.platform == "win32":
        for kind, (pkg, profile) in MSFS_PROFILES.items():
            for edition, base in [
                ("Store", local / f"Packages/Microsoft.{pkg}_8wekyb3d8bbwe/LocalCache"),
                ("Steam", home / "AppData/Roaming" / profile),
            ]:
                folder = base / "Packages"
                cfg = base / "UserCfg.opt"
                if cfg.exists():
                    try:
                        hits = re.findall(
                            r'(?m)^\s*InstalledPackagesPath\s+"([^"]+)"',
                            cfg.read_text("utf-8-sig", errors="replace"),
                        )
                        if hits and Path(hits[-1]).is_absolute():
                            folder = Path(hits[-1])
                    except OSError:
                        pass
                community = community_folder(kind, folder)
                if edition == "Steam":
                    steam_targets[kind] = community
                registered_app = (
                    system and edition == "Store" and store_installed(f"Microsoft.{pkg}_8wekyb3d8bbwe")
                )
                if cfg.exists() or community.is_dir() or registered_app:
                    found.append(Install(kind, community, edition, registered_app))
    prefs = {"win32": local, "darwin": home / "Library/Preferences"}.get(
        sys.platform, home / ".x-plane"
    )
    steam = {
        "win32": (Path(os.getenv("ProgramFiles(x86)", "C:/Program Files (x86)")) if system else home)
        / "Steam",
        "darwin": home / "Library/Application Support/Steam",
    }.get(sys.platform, home / ".local/share/Steam")
    libs = [steam]
    if sys.platform.startswith("linux"):
        libs.extend(
            [home / ".steam/steam", home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
        )
    if sys.platform == "win32" and system:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                libs.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
    for directory in list(libs):
        try:
            vdf = (directory / "steamapps/libraryfolders.vdf").read_text("utf8", errors="replace")
            libs.extend(Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf))
        except OSError:
            pass
    libs = list(dict.fromkeys(libs))
    if steam_targets:
        for lib in libs:
            try:
                for game in (lib / "steamapps/common").glob("*"):
                    for kind, path in steam_targets.items():
                        exe = "FlightSimulator2024.exe" if kind == "msfs2024" else "FlightSimulator.exe"
                        if (game / exe).is_file():
                            found.insert(0, Install(kind, path, "Steam", True))
            except OSError:
                continue
    for ver in ("11", "12"):
        try:
            lines = (
                (prefs / f"x-plane_install_{ver}.txt")
                .read_text("utf-8-sig", errors="replace")
                .splitlines()
            )
            found.extend(
                Install("xp" + ver, Path(s.strip()), "Laminar")
                for s in lines
                if Path(s.strip()).is_absolute()
            )
        except OSError:
            pass
        for lib in libs:
            folder = lib / "steamapps/common" / ("X-Plane " + ver)
            if folder.exists():
                found.append(Install("xp" + ver, folder, "Steam"))
        for parent in (
            home,
            home / "Desktop",
            home / "Applications",
            Path("/Applications") if system and sys.platform == "darwin" else home / "Games",
        ):
            folder = parent / ("X-Plane " + ver)
            if folder.is_dir():
                found.append(Install("xp" + ver, folder, "Laminar"))
    found.extend(registered())
    return list(
        {
            (item.kind, item.target.resolve()): item
            for item in reversed(found)
            if item.kind in supported()
        }.values()
    )[::-1]


def registered():
    try:
        return [
            Install(kind, Path(root), "Saved")
            for kind, root in json.loads(REGISTRY.read_text("utf8"))
            if kind in ("xp11", "xp12", "msfs2020", "msfs2024") and Path(root).is_absolute()
        ]
    except (TypeError, ValueError, OSError):
        return []


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder):
    items = {}
    for file in folder.rglob("*"):
        if linked(file):
            raise ValueError("Links inside an add-on require manual review")
        if file.is_file() and file != folder / RECORD:
            items[file.relative_to(folder).as_posix()] = digest(file)
    return items


def payload(item):
    return ROOT / "build" / "payload" / ("xp" if item.xp else item.kind)


def unpack(item, work):
    archive = ROOT / "build/xp.zip"
    if item.xp and getattr(sys, "frozen", False):
        binary = {"win32": "win", "darwin": "mac"}.get(sys.platform, "lin")
        directory = work / "component"
        with zipfile.ZipFile(archive) as z:
            expected = {f"64/{binary}.xpl", "XPLM-license.txt"}
            if set(z.namelist()) != expected:
                raise ValueError("Unexpected X-Plane package contents")
            z.extractall(directory)
        return directory
    return payload(item)


def busy(item):
    names = (
        {"x-plane.exe", "x-plane", "x-plane-x86_64"}
        if item.xp
        else {"flightsimulator.exe", "flightsimulator2024.exe"}
    )
    return any(
        (p.info["name"] or "").lower() in names for p in psutil.process_iter(["name"], ad_value="")
    )


@dataclass(frozen=True)
class Check:
    message: str
    selectable: bool = True
    state: str = "review"


def inspect_install(item: Install) -> Check:
    """Read the installed files. Never rely on the installer receipt alone."""
    component = "Plugin" if item.xp else "Toolbar"
    if not item.valid:
        return Check("Simulator folder unavailable", False, "unavailable")
    target = item.target
    try:
        if linked(target) or linked(target.parent) or (item.xp and linked(item.root / "Resources")):
            return Check("Linked folder · browse to the actual folder to manage it", False)
        if not target.exists():
            return Check(f"{component} not installed", state="absent")
        if not target.is_dir() or linked(target / RECORD):
            return Check("Check the existing add-on path", False)
        if not (target / RECORD).is_file():
            if not item.xp and (target / "manifest.json").is_file():
                info = json.loads((target / "manifest.json").read_text("utf8"))
                version = info.get("package_version", "") if isinstance(info, dict) else ""
                if (target / "InGamePanels/GeoShottr.spb").is_file() and (
                    target / "layout.json"
                ).is_file():
                    return Check(f"Toolbar {version} found · installed manually", False, "manual")
            return Check("Unmanaged folder · review before installing", False)
        receipt = json.loads((target / RECORD).read_text("utf8"))
        if not isinstance(receipt, dict) or receipt.get("kind") != item.kind:
            return Check("Different or unknown add-on in this folder", False)
        prior = receipt.get("files")
        version = receipt.get("version")
        if not isinstance(prior, dict) or not prior or not isinstance(version, str) or not version:
            return Check("Invalid installation record", False)
        current = hashes(target)
        if any(current[k] != v for k, v in prior.items() if k in current):
            return Check("Modified files · back up changes before repair")
        if not prior.keys() <= current.keys():
            return Check(f"{component} incomplete · repair needed", state="repair")
        if not item.xp:
            expected = hashes(payload(item))
            if not expected:
                return Check("Desktop toolbar package missing", False)
            if expected != prior:
                return Check(f"Toolbar {version} installed · update available", state="update")
        if version != VERSION:
            return Check(f"{component} {version} installed · update available", state="update")
        return Check(f"{component} {version} installed · files verified", state="verified")
    except (OSError, ValueError):
        return Check("Cannot verify add-on files · check the folder", False)


def apply(item, remove=False):
    dest = item.target
    if (
        not item.valid
        or linked(dest)
        or linked(dest.parent)
        or (item.xp and linked(item.root / "Resources"))
    ):
        raise ValueError("Check the installation path and use a real folder")
    if busy(item):
        raise ValueError("Close the simulator and try again")
    prior = {}
    if dest.exists():
        if not item.installed or linked(dest / RECORD):
            raise ValueError("Existing folder is not managed by GeoShottr")
        record = json.loads((dest / RECORD).read_text("utf8"))
        if record.get("kind") != item.kind:
            raise ValueError("Different simulator found at target")
        prior = record["files"]
        if not isinstance(prior, dict):
            raise ValueError("Invalid ownership record")
    registry = [[i.kind, str(i.root)] for i in registered() if i.target.resolve() != dest.resolve()]
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".gs-") as tmp:
        stage = Path(tmp) / "new"
        # Keep the backup outside the disposable staging tree, including on rollback failure.
        previous = dest.parent / (Path(tmp).name + "-backup")
        if dest.exists():
            current = hashes(dest)
            shutil.copytree(dest, stage)
            for name, sha in current.items():
                if prior.get(name) == sha:
                    (stage / name).unlink()
            (stage / RECORD).unlink()
            for path in sorted(stage.rglob("*"), reverse=True):
                if (
                    path.is_dir()
                    and not any(path.iterdir())
                    and any(k.startswith(path.relative_to(stage).as_posix() + "/") for k in prior)
                ):
                    path.rmdir()
        else:
            stage.mkdir()
        if not remove:
            content = unpack(item, Path(tmp))
            new = hashes(content)
            if (
                not new
                or (item.xp and not any(k.endswith(".xpl") for k in new))
                or (
                    not item.xp
                    and not {"manifest.json", "layout.json", "InGamePanels/GeoShottr.spb"}.issubset(new)
                )
            ):
                raise ValueError("Incomplete add-on")
            if any((stage / name).exists() for name in new):
                raise ValueError("Modified files found. Back them up before updating")
            shutil.copytree(content, stage, dirs_exist_ok=True)
            if not all(digest(stage / name) == sha for name, sha in new.items()):
                raise ValueError("Copy verification failed")
            atomic(stage / RECORD, {"kind": item.kind, "version": VERSION, "files": new})
            registry.append([item.kind, str(item.root)])
        if dest.exists():
            if hashes(dest) != current:
                raise ValueError("Installation changed during setup")
            dest.rename(previous)
        published = False
        try:
            if any(stage.iterdir()):
                stage.rename(dest)
                published = True
            atomic(REGISTRY, registry)
        except Exception:
            if published:
                dest.rename(stage)
            if previous.exists():
                previous.rename(dest)
            raise
        if previous.exists():
            shutil.rmtree(previous)
