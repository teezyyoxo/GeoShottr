import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QSystemTrayIcon

from geoshottr import addons, config, simulators
from geoshottr.access import tray_commands
from geoshottr.app import Window, icon_for
from geoshottr.dialogs import Tour, sim_options, tray_label
from geoshottr.domain import Fix, Positions
from geoshottr.export import filename
from geoshottr.folderguide import FolderGuide, folder_hints, instructions
from geoshottr.providers import providers


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(config, "suggested_output", lambda: tmp_path / "Photos")
    monkeypatch.setattr(config.platformdirs, "user_videos_dir", lambda: str(tmp_path / "Videos"))
    monkeypatch.setattr(addons, "REGISTRY", tmp_path / "registry.json")
    monkeypatch.setattr(addons, "busy", lambda _: False)
    monkeypatch.setattr(QMessageBox, "warning", lambda w, title, text: pytest.fail(text))
    return QApplication.instance() or QApplication([])


def scan(tour, app):
    tour.scan_button.click()
    deadline = time.monotonic() + 5
    while tour.job is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert tour.job is None and tour.scanned, tour.summary.text()


def test_explicit_scan_and_finish(desktop, tmp_path, monkeypatch):
    root = tmp_path / "X-Plane 12"
    sim = addons.Install("xp12", root, "Laminar")
    sim.target.parent.mkdir(parents=True)
    (root / "Output").mkdir()
    for name in ("X-Plane.exe", "X-Plane.app", "X-Plane-x86_64"):
        (root / name).touch()
    payload = tmp_path / "sample/64"
    payload.mkdir(parents=True)
    (payload / "test.xpl").write_bytes(b"sample")
    monkeypatch.setattr(addons, "payload", lambda _: payload.parent)
    calls = []
    monkeypatch.setattr(addons, "discover", lambda: calls.append(1) or [sim])
    cfg = config.load()
    tour = Tour(cfg)
    assert not cfg.enabled and not tour.advance.isEnabled() and not calls
    scan(tour, desktop)
    assert calls == [1]
    enable, plugin, _ = tour.options[sim]
    assert not enable.isChecked() and not plugin.isEnabled()
    enable.click()
    plugin.click()
    assert tour.install_requests() == [sim]
    enable.click()
    assert not tour.selected_plugins() and not tour.install_requests() and not plugin.isChecked()
    enable.click()
    scan(tour, desktop)
    assert tour.install_requests() == [sim]
    tour.advance.click()
    assert "Output" in tour.explanation.text()
    source = tour.sources[(root / "Output").resolve()][0]
    assert source.isChecked() and not source.isEnabled()
    tour.destination.setText(str(tmp_path))
    assert tour.folder_status.text() == "Folder already exists!" and not tour.exists_mark.isHidden()
    tour.destination.setText(str(root / "X-Plane.exe"))
    assert "file" in tour.folder_status.text() and tour.exists_mark.isHidden()
    tour.destination.setText(cfg.dest)
    assert "creates the output folder" in tour.folder_status.text()
    tour.advance.click()
    assert tour.pages.currentIndex() == 2 and not Path(cfg.dest).exists() and not sim.target.exists()
    tour.advance.click()
    assert tour.result() == 1 and Path(cfg.dest).is_dir()
    assert addons.inspect_install(sim).state == "verified"
    tour.cfg.save()
    saved = config.load(at_launch=True)
    assert saved.enabled == saved.plugins == ["xp12"]
    assert saved.folders == [[str(root / "Output"), "xp12", "*.png"]]
    assert saved.roots == {"xp12": str(root)}
    assert simulators.xp_edition(saved, root) == "xp12"
    assert not simulators.xp_edition(saved, tmp_path / "X-Plane 11")
    assert not cfg.tour_done and calls == [1, 1]
    # A saved installation still works when Steam or the simulator record is unavailable.
    monkeypatch.setattr(addons, "discover", lambda: [])
    again = Tour(saved)
    scan(again, desktop)
    [item] = again.selected_plugins()
    assert item.root == root and not again.install_requests()
    again.options[item][1].click()
    assert "stays installed but disconnected" in again.addon_notes[item].text()
    again.advance.click()
    assert "plugin" not in again.explanation.text()
    again.advance.click()
    again.advance.click()
    assert again.cfg.plugins == [] and sim.target.is_dir()
    jobs = []
    providers(SimpleNamespace(config=again.cfg, spawn=lambda name, callback: jobs.append(name)))
    assert jobs == ["xplane"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows installation layouts")
def test_msfs_choice_and_monitors(desktop, tmp_path, monkeypatch):
    profile = tmp_path / "AppData/Roaming/Microsoft Flight Simulator/Packages/Community"
    store = (
        tmp_path
        / "AppData/Local/Packages/Microsoft.Limitless_8wekyb3d8bbwe/LocalCache/Packages/Community2024"
    )
    captures = tmp_path / "Videos/Captures"
    nvidia = tmp_path / "Videos/NVIDIA/Microsoft Flight Simulator"
    for path in (profile, store, captures, nvidia):
        path.mkdir(parents=True)
    found = addons.discover(tmp_path)
    assert {i.kind: i.root for i in found} == {"msfs2020": profile, "msfs2024": store}
    monkeypatch.setattr(addons, "discover", lambda: found)
    cfg = config.load()
    cfg.folders = [[str(nvidia), "msfs", "*.png"]]
    tour = Tour(cfg)
    scan(tour, desktop)
    for item, (box, toolbar, _) in tour.options.items():
        assert box.text() == simulators.TITLES[item.kind]
        if item.kind == "msfs2024":
            box.click()
            assert toolbar.isEnabled() and not toolbar.isChecked()
            assert toolbar.text() == "Install toolbar"
            assert "not installed" in tour.addon_notes[item].text()
    tour.advance.click()
    assert "MSFS 2024" in tour.explanation.text()
    assert "toolbar" not in tour.explanation.text()
    assert list(tour.sources) == [captures.resolve()]
    tour.sources[captures.resolve()][0].click()
    tour.back.click()
    tour.advance.click()
    assert not tour.sources[captures.resolve()][0].isChecked()
    tour.advance.click()
    tour.advance.click()
    result = tour.cfg
    assert result.enabled == ["msfs2024"] and not result.folders and not result.plugins
    assert not result.allows("msfs2020") and result.allows("msfs2024")
    assert sim_options(result) == {"auto": "Microsoft Flight Simulator 2024"}
    assert not result.permits_panel("msfs")
    assert not (store / "geoshottr-toolbar").exists()
    rerun = Tour(result)
    scan(rerun, desktop)
    rerun.advance.click()
    assert not rerun.sources[captures.resolve()][0].isChecked()
    rerun.reject()


def test_process_and_fix_edition(monkeypatch):
    names = ["FlightSimulator.exe"]
    monkeypatch.setattr(
        simulators.psutil,
        "process_iter",
        lambda *a, **kw: [SimpleNamespace(info={"name": n}) for n in names],
    )
    assert simulators.running_msfs() == "msfs2020"
    names.append("FlightSimulator2024.exe")
    assert not simulators.running_msfs()
    names.pop(0)
    assert simulators.running_msfs() == "msfs2024"
    positions = Positions()
    positions.put(Fix("msfs", 0, 0, 0, edition="msfs2020"))
    fix = Fix("msfs", 0, 0, 0, edition="msfs2024")
    positions.put(fix)
    assert positions.nearest("msfs2020") is None
    assert positions.nearest("msfs2024") == fix
    assert filename("sample", "{sim}", fix) == "msfs2024"


@pytest.mark.parametrize(
    ("process", "path", "expected"),
    [
        ("X-Plane.exe", "X-Plane 11/X-Plane.exe", "xp11"),
        ("X-Plane-x86_64", "X-Plane 12/X-Plane-x86_64", "xp12"),
        ("X-Plane", "X-Plane 12/X-Plane.app/Contents/MacOS/X-Plane", "xp12"),
    ],
)
def test_xplane_detects_running_edition_without_saved_roots(
    monkeypatch, tmp_path, process, path, expected
):
    cfg = config.Settings(enabled=["xp11", "xp12"])
    processes = [SimpleNamespace(info={"name": process}, exe=lambda: str(tmp_path / path))]
    monkeypatch.setattr(simulators.psutil, "process_iter", lambda *a, **kw: processes)
    assert simulators.running_xp(cfg) == expected
    cfg.enabled.remove(expected)
    assert not simulators.running_xp(cfg)


@pytest.mark.parametrize(
    ("platform", "label", "tray"),
    [("darwin", "menu bar", True), ("linux", "desktop panel", False), ("win32", "system tray", True)],
)
def test_platform_guide(desktop, monkeypatch, platform, label, tray):
    cfg = config.load()
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: tray))
    tour = Tour(cfg)
    assert tray_label() == label
    assert icon_for(False, True).isMask() == (platform == "darwin")
    names = [action.text() for action in tour.manual.menu().actions()]
    assert ("Microsoft Flight Simulator 2024" in names) == (platform == "win32")
    assert "X-Plane 12" in names
    tour.show_step(2)
    tour.show()
    desktop.processEvents()
    assert tour.guide.isVisible() == tray and tour.guide.timer.isActive() == tray
    assert (label if tray else "no active tray") in tour.access.text()
    if tray:
        assert not tour.guide.grab().isNull()
    tour.reject()
    assert not tour.guide.timer.isActive()


def test_finish_restores_main_window(desktop, monkeypatch):
    cfg = config.load()
    cfg.minimized = True
    window = Window(cfg, offline=True)
    monkeypatch.setattr(Tour, "exec", lambda self: 1)
    try:
        assert not window.isVisible()
        window.first_run()
        assert window.isVisible() and not window.isMinimized()
        assert config.load().tour_done
    finally:
        window.hide()
        window.finish()


def test_tour_sizes_each_step_to_its_content(desktop, tmp_path, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    cfg = config.load()
    tour = Tour(cfg)
    folders = [[str(tmp_path), "xp12", "*.png"]]
    monkeypatch.setattr(config, "known_folders", lambda _: folders)
    try:
        tour.show()
        desktop.processEvents()
        for width in (708, 820, 708):
            tour.resize(width, tour.height())
            desktop.processEvents()
            image = tour.banner.image
            expected = round(tour.banner.width() * image.height() / image.width())
            assert abs(tour.banner.height() - expected) <= 1
            assert tour.results_view.y() - tour.summary.geometry().bottom() <= 14
            assert tour.choice_note.y() - tour.results_view.geometry().bottom() <= 14
        initial = tour.height()
        item = addons.Install("xp12", tmp_path)
        tour.results = [(item, addons.Check("Plugin not installed", state="absent"))]
        tour.display_installs()
        desktop.processEvents()
        assert tour.height() < initial
        assert tour.sim_list.viewport().height() == tour.sim_list.widget().heightForWidth(
            tour.sim_list.viewport().width()
        )
        tour.advance.click()
        desktop.processEvents()
        single = tour.height()
        assert tour.source_list.viewport().height() == tour.source_group.heightForWidth(
            tour.source_list.viewport().width()
        )
        tour.back.click()
        folders.extend([[str(tmp_path / f"folder-{i}"), "xp12", "*.png"] for i in range(12)])
        tour.advance.click()
        desktop.processEvents()
        assert tour.height() > single and tour.source_list.verticalScrollBar().maximum() > 0
        tour.back.click()
        del folders[1:]
        tour.advance.click()
        desktop.processEvents()
        assert tour.height() == single
        tour.advance.click()
        desktop.processEvents()
        assert tour.guide.isVisible()
        assert "available in the " + tray_label() in tour.access.text()
        assert "Open GeoShottr" in tour.access.text()
    finally:
        tour.reject()


@pytest.mark.parametrize(
    "platform,exe,steam",
    [
        ("win32", "X-Plane.exe", r"%ProgramFiles(x86)%\Steam"),
        ("darwin", "X-Plane.app", "~/Library/Application Support/Steam"),
        ("linux", "X-Plane-x86_64", "~/.local/share/Steam"),
    ],
)
@pytest.mark.parametrize("kind", ["xp11", "xp12"])
def test_xplane_manual_hints(platform, exe, steam, kind):
    examples = dict(folder_hints(kind, platform))
    assert examples["Steam"].startswith(steam)
    assert all(p.endswith(simulators.SHORT[kind]) for p in examples.values())
    assert ("Steam · Flatpak" in examples) == (platform == "linux")
    target, tip = instructions(kind, platform)
    assert exe in target and "Resources/plugins" in target and "Browse local files" in tip


def test_windows_manual_hints():
    classic, modern = (dict(folder_hints(kind, "win32")) for kind in ("msfs2020", "msfs2024"))
    assert "Microsoft.FlightSimulator_" in classic["Microsoft Store / Xbox app"]
    assert "Microsoft.Limitless_" in modern["Microsoft Store / Xbox app"]
    assert classic["Steam"] == r"%APPDATA%\Microsoft Flight Simulator\Packages\Community"
    assert modern["Steam"] == r"%APPDATA%\Microsoft Flight Simulator 2024\Packages\Community"
    assert "Community2024" in instructions("msfs2024", "win32")[0]
    assert "Community2024" not in instructions("msfs2020", "win32")[0]


def test_manual_guide_requires_main_folder(desktop, tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "discover", lambda: pytest.fail("Manual setup must not scan"))
    root = tmp_path / "X-Plane 11"
    plugins = root / "Resources/plugins"
    plugins.mkdir(parents=True)
    for name in ("X-Plane.exe", "X-Plane.app", "X-Plane-x86_64"):
        (root / name).touch()
    guide = FolderGuide("xp11")
    guide.path.setText(str(tmp_path / "Missing"))
    guide.choose.click()
    assert not guide.item and "not found" in guide.status.text()
    guide.path.setText(str(plugins))
    guide.choose.click()
    assert not guide.item and "simulator folder" in guide.status.text()
    guide.path.setText(f'"{root}"')
    guide.choose.click()
    assert guide.item == addons.Install("xp11", root) and not guide.item.target.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows path expansion")
def test_setup_toolbar_switches_and_folder_hints(desktop, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(addons, "discover", lambda: pytest.fail("Manual setup must not scan"))
    root = tmp_path / "Microsoft Flight Simulator 2024/Packages/Community2024"
    root.mkdir(parents=True)
    package = tmp_path / "sample"
    (package / "InGamePanels").mkdir(parents=True)
    (package / "manifest.json").write_text("{}")
    (package / "layout.json").write_text("{}")
    (package / "InGamePanels/GeoShottr.spb").write_bytes(b"test")
    monkeypatch.setattr(addons, "payload", lambda _: package)

    def select(guide):
        use = next(
            b for b in guide.findChildren(QPushButton) if b.accessibleName() == "Use path for Steam"
        )
        use.click()
        assert Path(guide.path.text()) == root
        guide.choose.click()
        return guide.result()

    monkeypatch.setattr(FolderGuide, "exec", select)
    first = Tour(config.load())
    first.add_manual("msfs2024")
    [sim] = first.selected()
    first.options[sim][1].click()
    assert "Finish" in first.addon_notes[sim].text()
    first.advance.click()
    assert "toolbar" in first.explanation.text()
    first.advance.click()
    assert not sim.target.exists()
    first.advance.click()
    assert first.cfg.permits_panel("msfs2024")
    assert addons.inspect_install(sim).state == "verified"
    second = Tour(first.cfg)
    second.add_manual("msfs2024")
    toolbar = second.options[sim][1]
    assert toolbar.text() == "Use installed toolbar" and toolbar.isChecked()
    toolbar.click()
    second.advance.click()
    assert "shortcut" in second.explanation.text() and "toolbar" not in second.explanation.text()
    second.advance.click()
    assert "Keep installed and disconnected" in second.review.text()
    second.advance.click()
    second.cfg.save()
    saved = config.load()
    assert saved.direct and saved.allows("msfs2024") and not saved.permits_panel("msfs2024")
    assert addons.inspect_install(sim).state == "verified"


def test_windows_taskbar_menu(desktop, monkeypatch):
    window = Window(config.load(), offline=True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    tour = Tour(window.cfg)
    try:
        tour.show_step(2)
        tour.show()
        desktop.processEvents()
        guide = tour.guide
        assert guide.desktop.isValid()
        assert all(
            guide.desktop.elementExists(name) for name in ("wallpaper", "bar", "pinned", "notification")
        )
        for paused in (False, True):
            window.engine.paused = paused
            window.refresh()
            guide.paused = paused
            tour.show_step(2)
            actual = [a.text() for a in window.tray.contextMenu().actions()]
            assert actual == [guide.status, *tray_commands(guide.paused).values()]
        guide.timer.stop()
        frames = []
        for millis in (0, 3000, 5400):
            guide.clock = SimpleNamespace(elapsed=lambda time=millis: time)
            frames.append(guide.grab().toImage())
        assert frames[0] == frames[2] and frames[0] != frames[1]
        # In a hidden window's walkthrough, only the notification area gets
        # a GeoShottr icon. Switching to the pause mark must leave pins alone.
        guide.paused = False
        idle = guide.grab().toImage()
        scale = idle.devicePixelRatio()
        taskbar = idle.height() - round(48 * scale)
        pinned = idle.width() - round(194 * scale)
        height = idle.height() - taskbar
        assert idle.copy(0, taskbar, pinned, height) == frames[0].copy(0, taskbar, pinned, height)
        assert idle.copy(pinned, taskbar, idle.width() - pinned, height) != frames[0].copy(
            pinned, taskbar, idle.width() - pinned, height
        )
    finally:
        tour.reject()
        window.finish()


def test_close_to_tray_and_reopen(desktop, monkeypatch):
    cfg = config.load()
    cfg.tray = True
    window = Window(cfg, offline=True)
    monkeypatch.setattr(window, "has_tray", lambda: True)
    monkeypatch.setattr(window.tray, "isVisible", lambda: True)
    try:
        window.show()
        window.close()
        assert not window.isVisible() and not window.exiting
        menu = window.tray.contextMenu()
        next(a for a in menu.actions() if a.text() == "Open GeoShottr").trigger()
        assert window.isVisible() and not window.isMinimized()
    finally:
        window.hide()
        window.finish()
