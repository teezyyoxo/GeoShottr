import json
import sys

import pytest

from geoshottr import VERSION, addons, config


@pytest.fixture
def installation(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "REGISTRY", tmp_path / "registry.json")
    monkeypatch.setattr(addons, "busy", lambda _: False)
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    root = tmp_path / "X-Plane 12"
    item = addons.Install("xp12", root)
    item.target.parent.mkdir(parents=True)
    (root / "Output").mkdir()
    for exe in ("X-Plane.exe", "X-Plane.app", "X-Plane-x86_64"):
        (root / exe).touch()
    pref = {"win32": "AppData/Local", "darwin": "Library/Preferences"}.get(sys.platform, ".x-plane")
    prefs = tmp_path / pref
    prefs.mkdir(parents=True)
    (prefs / "x-plane_install_12.txt").write_text(f"{root}\n{root}\n{tmp_path / 'stale'}\n", "utf8")
    payload = tmp_path / "payload/64"
    payload.mkdir(parents=True)
    (payload / "win.xpl").write_bytes(b"one")
    monkeypatch.setattr(addons, "payload", lambda _: payload.parent)
    return item


def test_discovery(tmp_path, installation):
    if sys.platform == "win32":
        base = tmp_path / "AppData/Local/Packages/Microsoft.Limitless_8wekyb3d8bbwe/LocalCache"
        base.mkdir(parents=True)
        moved = tmp_path / "New Packages"
        (moved / "Community").mkdir(parents=True)
        (base / "UserCfg.opt").write_text(f'InstalledPackagesPath "{moved}"', "utf8")
    found = addons.discover(tmp_path)
    assert len([i for i in found if i.valid and i.xp]) == 1
    assert any(i.root == installation.root and i.valid for i in found)
    assert any(i.root.name == "stale" and not i.valid for i in found)
    if sys.platform == "win32":
        assert any(i.valid and i.root == moved / "Community" for i in found)


def test_setup_repair_remove(installation):
    item = installation
    assert addons.inspect_install(item).message == "Plugin not installed"
    addons.apply(item)
    assert "verified" in addons.inspect_install(item).message
    assert item.installed == VERSION and addons.registered()[0].target == item.target
    plugin = item.target / "64/win.xpl"
    plugin.unlink()
    assert "repair needed" in addons.inspect_install(item).message
    addons.apply(item)
    assert plugin.read_bytes() == b"one"
    own = item.target / "extra.dat"
    own.write_text("other")
    plugin.write_text("modified")
    assert "Modified" in addons.inspect_install(item).message
    with pytest.raises(ValueError, match="Modified"):
        addons.apply(item)
    addons.apply(item, True)
    assert plugin.read_text() == "modified" and own.read_text() == "other"
    assert not item.installed and not addons.registered()
    assert not addons.inspect_install(item).selectable
    with pytest.raises(ValueError, match="not managed"):
        addons.apply(item)


@pytest.mark.skipif(sys.platform != "win32", reason="MSFS Store folders are Windows only")
def test_toolbar_detection_and_repair(tmp_path, installation, monkeypatch):
    base = tmp_path / "AppData/Local/Packages/Microsoft.Limitless_8wekyb3d8bbwe/LocalCache"
    base.mkdir(parents=True)
    folder = tmp_path / "Sim Packages"
    (base / "UserCfg.opt").write_text(f'InstalledPackagesPath "{folder}"', "utf8")
    shared = folder / "Community"
    dedicated = folder / "Community2024"
    shared.mkdir(parents=True)
    dedicated.mkdir()
    package = tmp_path / "msfs"
    (package / "InGamePanels").mkdir(parents=True)
    (package / "manifest.json").write_text(json.dumps({"package_version": VERSION}))
    (package / "layout.json").write_text("{}")
    (package / "InGamePanels/GeoShottr.spb").write_bytes(b"test")
    monkeypatch.setattr(addons, "payload", lambda _: package)

    def toolbar():
        [item] = [x for x in addons.discover(tmp_path) if x.kind == "msfs2024"]
        return item

    item = toolbar()
    assert item.root == dedicated and addons.inspect_install(item).message == "Toolbar not installed"
    assert not addons.Install("msfs2020", dedicated).valid
    addons.apply(item)
    assert "verified" in addons.inspect_install(toolbar()).message
    (item.target / "layout.json").unlink()
    assert "repair needed" in addons.inspect_install(item).message
    addons.apply(item)
    assert "verified" in addons.inspect_install(item).message
    (package / "layout.json").write_text('{"content":[]}')
    assert "update available" in addons.inspect_install(item).message
    addons.apply(item, True)
    legacy = addons.Install("msfs2024", shared)
    addons.apply(legacy)
    assert toolbar().root == shared
    (legacy.target / addons.RECORD).unlink()
    result = addons.inspect_install(legacy)
    assert "manually" in result.message and not result.selectable


def test_rollback(installation, monkeypatch):
    item = installation
    addons.apply(item)
    old = addons.hashes(item.target)
    (addons.payload(item) / "64/win.xpl").write_bytes(b"new")
    real = addons.atomic

    def fail(path, value):
        if path == addons.REGISTRY:
            raise PermissionError()
        real(path, value)

    monkeypatch.setattr(addons, "atomic", fail)
    with pytest.raises(PermissionError):
        addons.apply(item)
    assert old == addons.hashes(item.target)
    monkeypatch.setattr(addons, "busy", lambda _: True)
    with pytest.raises(ValueError, match="Close"):
        addons.apply(item, True)


def test_config_recovery(tmp_path, monkeypatch):
    file = tmp_path / "settings.json"
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", file)
    cfg = config.Settings(folders=[[str(tmp_path), "xp", "*.png"]])
    cfg.save()
    cfg.mode = "both"
    cfg.save()
    assert config.load().mode == "both"
    file.write_text("broken")
    assert config.load().mode == "png"
    cfg.dest = str(tmp_path)
    with pytest.raises(ValueError):
        cfg.validate()


def test_personal_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    cfg = config.Settings(
        folders=[[str(tmp_path), "xp", "*.png"]], mode="both", theme="Dark", feet=False
    )
    cfg.save_defaults()
    cfg.mode = "jpeg"
    cfg.folders.clear()
    cfg.startup = True
    cfg.save()
    assert config.load(at_launch=True).mode == "jpeg"
    cfg.use_defaults = True
    cfg.save()
    assert config.load().mode == "jpeg"
    personal = config.load(at_launch=True)
    assert personal.mode == "both" and personal.folders == [[str(tmp_path), "xp", "*.png"]]
    assert personal.startup and personal.use_defaults and not personal.feet
    (tmp_path / "defaults.json").write_text("broken")
    assert config.load(at_launch=True).mode == "jpeg"


def test_packaged_payload(tmp_path, monkeypatch):
    if not (addons.ROOT / "build/payload/xp").is_dir():
        pytest.skip("Native build required")
    monkeypatch.setattr(addons, "REGISTRY", tmp_path / "registry.json")
    monkeypatch.setattr(addons, "busy", lambda _: False)
    items = []
    for kind in ["xp11", "xp12"]:
        item = addons.Install(kind, tmp_path / kind)
        item.target.parent.mkdir(parents=True)
        for exe in ("X-Plane.exe", "X-Plane.app", "X-Plane-x86_64"):
            (item.root / exe).touch()
        items.append(item)
    if sys.platform == "win32":
        for kind in ["msfs2020", "msfs2024"]:
            root = tmp_path / kind / "Community"
            root.mkdir(parents=True)
            items.append(addons.Install(kind, root))
    for item in items:
        addons.apply(item)
        if item.xp:
            assert any(item.target.glob("64/*.xpl"))
        else:
            manifest = json.loads((item.target / "manifest.json").read_text())
            assert manifest["package_version"] == VERSION
            for row in json.loads((item.target / "layout.json").read_text())["content"]:
                assert (item.target / row["path"]).stat().st_size == row["size"]
        addons.apply(item, True)
        assert item.root.exists() and not item.target.exists()
