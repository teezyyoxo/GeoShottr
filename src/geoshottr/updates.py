"""Check stable GitHub releases. Never replace a running capture process."""

import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal

from . import DEVELOPMENT, VERSION, config
from .build_info import REPOSITORY

API = (
    "https://api.github.com/repos/"
    + REPOSITORY.removeprefix("https://github.com/")
    + "/releases/latest"
)
LIMIT = 600 * 1024**2
log = logging.getLogger("geoshottr")


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or parts.netloc not in (
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        ):
            raise ValueError("Unexpected update host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url):
    headers = {
        "User-Agent": f"GeoShottr/{VERSION}",
        "Accept": "application/vnd.github+json"
        if url.startswith("https://api.github.com/")
        else "application/octet-stream",
    }
    return urllib.request.build_opener(GitHubRedirect()).open(
        urllib.request.Request(url, headers=headers), timeout=15
    )


def package():
    if sys.platform == "win32":
        return "windows-x64-setup.exe"
    if sys.platform == "darwin":
        return f"macos-{platform.machine()}.dmg"
    return "linux-x64.AppImage" if os.environ.get("APPIMAGE") else "linux-x64.tar.gz"


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    url: str
    size: int
    sha256: str


def candidate(data, current=VERSION, dev=DEVELOPMENT):
    tag = data["tag_name"]
    if (
        data["prerelease"]
        or data["draft"]
        or not re.fullmatch(r"v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", tag)
    ):
        return None
    version = tag[1:]
    offered = tuple(map(int, version.split(".")))
    installed = tuple(map(int, current.split("-")[0].split(".")))
    if offered < installed or (offered == installed and not dev):
        return None
    name = f"GeoShottr-{version}-{package()}"
    url = f"{REPOSITORY}/releases/download/{tag}/{name}"
    for asset in data["assets"]:
        if asset["name"] != name:
            continue
        size = asset["size"]
        if (
            asset["browser_download_url"] != url
            or asset["state"] != "uploaded"
            or not 0 < size <= LIMIT
        ):
            raise ValueError("Unexpected package details.")
        digest = asset.get("digest") or ""
        notes = re.search(
            r"^\| " + re.escape(name) + r" \| `([a-f0-9]{64})` \|\s*$", data.get("body") or "", re.M
        )
        if not digest and notes:
            digest = "sha256:" + notes[1]
        if not re.fullmatch("sha256:[a-f0-9]{64}", digest) or (
            notes and digest != "sha256:" + notes[1]
        ):
            raise ValueError("Missing or conflicting release checksum.")
        return Release(version, name, url, size, digest[7:])
    raise ValueError("No release package for this system.")


def latest():
    try:
        with request(API) as response:
            return candidate(json.loads(response.read(2 * 1024**2)))
    except HTTPError as error:
        if error.code != 404:
            raise
        # GitHub returns 404 before the first stable release. Distinguish
        # that from a missing or inaccessible repository.
        with request(API.removesuffix("/latest") + "?per_page=1") as response:
            if isinstance(json.loads(response.read(2 * 1024**2)), list):
                return None
        raise


def verify(path, release):
    with path.open("rb") as src:
        if (
            path.stat().st_size != release.size
            or hashlib.file_digest(src, "sha256").hexdigest() != release.sha256
        ):
            raise ValueError("Download failed SHA-256 verification.")


def download(release, stop):
    folder = config.DATA / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / release.name
    if target.is_file() and not target.is_symlink():
        try:
            verify(target, release)
            return target
        except ValueError:
            pass
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".part") as tmp:
        path = Path(tmp.name)
    try:
        with request(release.url) as response, path.open("wb") as out:
            while block := response.read(256 * 1024):
                if stop.is_set():
                    raise InterruptedError
                if out.tell() + len(block) > release.size:
                    raise ValueError("Unexpected download size.")
                out.write(block)
        verify(path, release)
        os.replace(path, target)
        return target
    finally:
        path.unlink(missing_ok=True)


def replace_bundle(source, target):
    """Stage beside a known app and roll back if the second rename fails."""
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        new = Path(td) / target.name
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/ditto", source, new], check=True)
        else:
            shutil.copytree(source, new, symlinks=True)
        if not (
            new / ("Contents/MacOS/GeoShottr" if sys.platform == "darwin" else "GeoShottr")
        ).is_file():
            raise ValueError("Incomplete application package.")
        # Put the previous install outside the staging tree. A failed
        # rollback must never cause the previous install to be cleaned up.
        backup = Path(tempfile.mkdtemp(dir=target.parent, prefix="GeoShottr-backup-"))
        old = backup / target.name
        target.rename(old)
        try:
            new.rename(target)
        except OSError:
            old.rename(target)
            backup.rmdir()
            raise
        # Leave exactly the prior install available for manual recovery.
        log.info("stage=update previous install retained in %s", backup.name)


def install(path, release):
    verify(path, release)
    if sys.platform == "win32":
        subprocess.Popen([str(path), "/SILENT", "/SP-", "/NORESTART", "/NOCLOSEAPPLICATIONS"])
        return
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        bundle = exe.parents[2]
        if bundle.name != "GeoShottr.app" or exe != bundle / "Contents/MacOS/GeoShottr":
            raise ValueError("Run the installed GeoShottr app to update.")
        with tempfile.TemporaryDirectory() as mount:
            subprocess.run(
                ["/usr/bin/hdiutil", "attach", path, "-readonly", "-nobrowse", "-mountpoint", mount],
                check=True,
            )
            try:
                replace_bundle(Path(mount) / "GeoShottr.app", bundle)
            finally:
                subprocess.run(["/usr/bin/hdiutil", "detach", mount], check=True)
    elif os.getenv("APPIMAGE"):
        image = Path(os.environ["APPIMAGE"]).resolve(strict=True)
        with tempfile.TemporaryDirectory(dir=image.parent) as td:
            staged = Path(td) / image.name
            shutil.copyfile(path, staged)
            verify(staged, release)
            staged.chmod(0o755)
            os.replace(staged, image)
    else:
        root = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "geoshottr"
        if (
            exe.name != "GeoShottr"
            or exe.parent.parent != root.resolve()
            or not exe.parent.name.startswith("app.")
        ):
            raise ValueError("Use install.sh to enable per-user updates.")
        with tempfile.TemporaryDirectory() as td, tarfile.open(path, "r:gz") as archive:
            archive.extractall(td, filter="data")
            replace_bundle(Path(td) / "GeoShottr", exe.parent)


class Updater(QObject):
    changed = Signal()
    notice = Signal(str)
    completed = Signal(object, object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.status = "Check GitHub for a stable release."
        self.release: Release | None = None
        self.ready: Path | None = None
        self.busy = False
        self.policy = "manual"
        self.stop = threading.Event()
        self.timer = QTimer(self)
        self.timer.setInterval(24 * 60 * 60 * 1000)
        self.timer.timeout.connect(self.scheduled)
        self.completed.connect(self.done)

    def configure(self, policy):
        if policy == self.policy:
            return
        if self.policy == "auto" or self.busy:
            self.cancel()
        self.policy = policy
        self.timer.stop()
        if policy != "manual":
            self.timer.start()
            QTimer.singleShot(3500, self, self.scheduled)

    def scheduled(self):
        if self.policy != "manual" and not self.ready:
            self.start(background=True)

    def cancel(self):
        self.stop.set()
        self.busy = False
        self.ready = None
        self.status = "No update scheduled."
        self.changed.emit()

    def start(self, *, fetch=False, background=False):
        if self.busy or self.ready:
            return
        self.busy = True
        self.stop = stop = threading.Event()
        self.status = "Downloading and checking SHA-256…" if fetch else "Checking GitHub…"
        self.changed.emit()
        selected = self.release if fetch else None

        def run():
            try:
                result = download(selected, stop) if selected else latest()
            except Exception as exc:
                log.warning("stage=update error=%s", type(exc).__name__)
                result = exc
            if not stop.is_set():
                self.completed.emit(stop, result, background)

        threading.Thread(target=run, name="release-check", daemon=True).start()

    def done(self, stop, result, background):
        if stop is not self.stop or stop.is_set():
            return
        self.busy = False
        if isinstance(result, Exception):
            self.status = (
                str(result)
                if isinstance(result, ValueError)
                else "Could not contact GitHub. Try again later."
            )
        elif isinstance(result, Path):
            self.ready = result
            self.status = "Verified. Installation will start when you quit GeoShottr."
            self.notice.emit(self.status)
        else:
            self.release = result
            self.status = (
                f"GeoShottr {result.version} is available."
                if result
                else "No newer stable release is available."
            )
            if result and self.policy == "auto" and background:
                self.start(fetch=True, background=True)
                return
            if result and background and self.policy == "notify":
                self.notice.emit(self.status)
        self.changed.emit()

    def finish(self):
        self.stop.set()
        self.timer.stop()
        if self.ready and self.release:
            try:
                install(self.ready, self.release)
            except Exception as exc:
                log.exception("stage=install")
                return f"Could not install the update. {exc}"
        return ""
