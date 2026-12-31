import hashlib
import io
import json
import os
import threading
import time
from urllib.error import HTTPError

import pytest
from PySide6.QtWidgets import QApplication

from geoshottr import config, updates

PAYLOAD = b"fake package for offline testing"


def test_no_stable_release(monkeypatch):
    def request(url):
        if url == updates.API:
            raise HTTPError(url, 404, "Not Found", {}, None)
        return io.BytesIO(b"[]")

    monkeypatch.setattr(updates, "request", request)
    assert updates.latest() is None


def release():
    name = "GeoShottr-2.10.0-" + updates.package()
    checksum = hashlib.sha256(PAYLOAD).hexdigest()
    return {
        "draft": False,
        "prerelease": False,
        "tag_name": "v2.10.0",
        "assets": [
            {
                "name": name,
                "state": "uploaded",
                "size": len(PAYLOAD),
                "browser_download_url": f"{updates.REPOSITORY}/releases/download/v2.10.0/{name}",
                "digest": "sha256:" + checksum,
            }
        ],
        "body": f"| {name} | `{checksum}` |\n",
    }


def test_stable_packages():
    data = release()
    assert updates.candidate(data, "2.9.0").version == "2.10.0"
    assert updates.candidate(data, "2.10.0", True)
    assert updates.candidate(data, "2.10.0", False) is None
    assert updates.candidate(data, "2.11.0") is None
    for key, value in (("draft", True), ("prerelease", True), ("tag_name", "v2.10.0-beta.2")):
        assert updates.candidate({**data, key: value}, "2.0.0") is None
    asset = data["assets"][0]
    asset.pop("digest")
    assert updates.candidate(data, "2.0.0")
    asset["digest"] = "sha256:" + "f" * 64
    with pytest.raises(ValueError):
        updates.candidate(data, "2.0.0")
    asset["browser_download_url"] = "https://example.org/setup.exe"
    with pytest.raises(ValueError):
        updates.candidate(data, "2.0.0")


def test_verification(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    item = updates.candidate(release(), "2.0.0")
    stop = threading.Event()
    for bad in (PAYLOAD[:-1], b"x" * len(PAYLOAD), PAYLOAD + b"x"):
        monkeypatch.setattr(updates, "request", lambda url, body=bad: io.BytesIO(body))
        with pytest.raises(ValueError):
            updates.download(item, stop)
        assert not list((tmp_path / "updates").iterdir())
    monkeypatch.setattr(updates, "request", lambda url: io.BytesIO(PAYLOAD))
    path = updates.download(item, stop)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        updates.install(path, item)


def test_automatic_update_is_deferred(tmp_path, monkeypatch):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    calls = []

    def request(url):
        calls.append(url)
        return io.BytesIO(json.dumps(release()).encode() if url == updates.API else PAYLOAD)

    monkeypatch.setattr(updates, "request", request)
    installed = []
    monkeypatch.setattr(updates, "install", lambda p, r: installed.append((p, r)))
    controller = updates.Updater()
    controller.scheduled()
    assert not calls
    controller.configure("auto")
    controller.scheduled()
    deadline = time.monotonic() + 4
    while controller.busy and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert len(calls) == 2 and controller.ready and not installed
    assert controller.finish() == ""
    assert installed[0][0].read_bytes() == PAYLOAD


def test_windows_setup_handoff(tmp_path, monkeypatch):
    exe = tmp_path / "sample.exe"
    exe.write_bytes(PAYLOAD)
    launched = []
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.subprocess, "Popen", launched.append)
    updates.install(exe, updates.candidate(release(), "2.0.0"))
    assert launched[0][0] == str(exe) and "/SILENT" in launched[0] and "/NORESTART" in launched[0]
