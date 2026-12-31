import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox, QPushButton, QTabWidget, QWidget

from geoshottr import addons, config
from geoshottr.app import Preferences, QApplication, Setup, Window, theme
from geoshottr.build_info import BUILD_ID, REPOSITORY
from geoshottr.dialogs import AddonPath
from geoshottr.domain import Fix
from geoshottr.folderguide import FolderGuide


def test_preferences_defaults_and_about(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    cfg = config.Settings(folders=[[str(tmp_path), "xp", "*.png"]], dest=str(tmp_path / "out"))
    pref = Preferences(cfg)
    tabs = pref.findChild(QTabWidget)
    assert tabs.currentIndex() == 0 and tabs.tabText(0) == "General"
    tabs.setCurrentIndex(tabs.count() - 1)
    assert tabs.tabText(tabs.currentIndex()) == "About"
    assert pref.repo.toolTip() == REPOSITORY
    assert BUILD_ID in [label.text() for label in tabs.currentWidget().findChildren(QLabel)]
    pref.mode.setCurrentIndex(1)
    pref.save_preset.setChecked(True)
    pref.use_defaults.setChecked(True)
    pref.commit()
    assert pref.result() == 1 and config.load(at_launch=True).mode == "both"
    new = Preferences(config.load())
    new.mode.setCurrentIndex(2)
    new.feet.setChecked(False)
    new.commit()
    assert config.load().mode == "jpeg"
    last = Preferences(config.load())
    last.load_preset.click()
    assert last.mode.currentData() == "both" and last.feet.isChecked()
    last.reject()
    app.processEvents()
    assert config.load().mode == "jpeg"


def test_zalando_typography(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "discover", lambda: [])
    app = QApplication.instance() or QApplication([])
    cfg = config.Settings(folders=[[str(tmp_path), "auto", "*.png"]], theme="Light")
    theme(cfg)
    window = Window(cfg, offline=True)
    dialog = Setup(window)
    try:
        window.show()
        dialog.show()
        for mode in ("Light", "Dark"):
            cfg.theme = mode
            theme(cfg)
            app.processEvents()
            for widget, weight in (
                (window.sim, 320),
                (window.geo, 320),
                (window.date, 345),
                (window.place, 380),
                (window.unit.buttons[0], 380),
                (dialog.findChild(QLabel, "title"), 465),
            ):
                font = widget.font()
                assert QFontInfo(font).family() == "Zalando Sans"
                assert font.variableAxisValue(QFont.Tag("wdth")) == 95
                assert font.variableAxisValue(QFont.Tag("wght")) == weight
            assert -0.24 < window.place.font().letterSpacing() < -0.20
    finally:
        dialog.close()
        window.finish()
        window.hide()


def test_ui(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "discover", lambda: [])
    app = QApplication.instance() or QApplication([])
    cfg = config.Settings(folders=[[str(tmp_path), "auto", "*.png"]])
    theme(cfg)
    w = Window(cfg, offline=True)
    try:
        w.show()
        app.processEvents()
        assert not w.windowIcon().isNull()
        w.toggle()
        assert w.engine.paused
        w.toggle()
        w.engine.positions.put(Fix("xp", 0, 0, 100))
        w.refresh()
        assert "Ready" in w.status.text()
        w.mode.setCurrentIndex(1)
        assert [b.text() for b in w.unit.buttons] == ["Feet", "Meters"]
        w.unit.setCurrentIndex(1)
        assert w.cfg.mode == "both" and w.cfg.feet is False
        assert "100 m" in w.geo.text()
        monkeypatch.setattr(config, "DATA", tmp_path)
        monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
        w.cfg.save()
        pref = Preferences(config.load(), w)
        assert "meters" in pref.feet.text() and not pref.feet.isChecked()
        pref.add(str(tmp_path), "xp", "*.png")
        assert pref.table.rowCount() == 1
        assert not Setup(w).options
        cfg.theme = "Dark"
        theme(cfg)
        assert not w.grab().isNull()
    finally:
        w.finish()
        w.hide()


def test_addon_selection_and_refresh(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    theme(config.Settings(theme="Dark"))
    parent = QWidget()
    current = addons.Install("xp12", tmp_path / ("large folder " * 6) / "sim", "Steam")
    available = addons.Install("xp11", tmp_path / "other")
    stale = addons.Install("xp12", tmp_path / "unavailable")
    checks = {
        current: addons.Check("Files verified", state="verified"),
        available: addons.Check("Plugin not installed", state="absent"),
        stale: addons.Check("Folder unavailable", False, "unavailable"),
    }
    monkeypatch.setattr(addons, "discover", lambda: list(checks))
    monkeypatch.setattr(addons, "inspect_install", checks.__getitem__)
    monkeypatch.setattr(
        addons.Install, "installed", property(lambda i: "2.0.0" if i == current else None)
    )
    dialog = Setup(parent)
    dialog.show()
    app.processEvents()
    assert dialog.list.horizontalScrollBar().maximum() == 0
    path = dialog.findChild(AddonPath)
    assert path.text() != str(current.target) and path.toolTip() == str(current.target)
    copied = []
    monkeypatch.setattr(QApplication.clipboard(), "setText", copied.append)
    dialog.findChild(QPushButton, "copyPath").click()
    assert copied == [str(current.target)]
    selected, pending, missing = (box for box, _ in dialog.options)
    assert not missing.isEnabled()
    assert dialog.remove.isEnabled() and dialog.primary.text() == "Reinstall…"
    selected.click()
    assert not dialog.primary.isEnabled() and not dialog.remove.isEnabled()
    pending.click()
    assert dialog.primary.text() == "Install…" and not dialog.remove.isEnabled()
    dialog.update_list()
    assert [box.isChecked() for box, _ in dialog.options] == [False, True, False]
    for state, label in [("repair", "Repair…"), ("update", "Update…")]:
        checks[current] = addons.Check("Changed files", state=state)
        dialog.update_list()
        dialog.options[1][0].setChecked(False)
        dialog.options[0][0].setChecked(True)
        assert dialog.primary.text() == label
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    applied = []
    monkeypatch.setattr(addons, "apply", lambda *_: applied.append(True))
    dialog.remove.click()
    dialog.primary.click()
    assert not applied
    dialog.close()
    removal = Setup(uninstall=True)
    assert [item for _, item in removal.options] == [current]
    assert not hasattr(removal, "manual")
    removal.options[0][0].click()
    assert not removal.primary.isEnabled()


def test_manual_addon_from_empty_list(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    theme(config.Settings(theme="Light"))
    monkeypatch.setattr(addons, "discover", lambda: [])
    dialog = Setup()
    dialog.show()
    app.processEvents()
    assert not dialog.options and not dialog.primary.isEnabled() and dialog.remove is None
    (tmp_path / "Resources/plugins").mkdir(parents=True)
    for exe in ("X-Plane.exe", "X-Plane.app", "X-Plane-x86_64"):
        (tmp_path / exe).touch()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))

    def pick_folder(guide):
        guide.browse()
        guide.choose.click()
        return guide.result()

    monkeypatch.setattr(FolderGuide, "exec", pick_folder)
    dialog.manual.setCurrentIndex(dialog.manual.findData("xp12"))
    dialog.browse()
    dialog.browse()
    app.processEvents()
    [(cb, item)] = dialog.options
    assert item.root == tmp_path and cb.isChecked()
    assert dialog.primary.isEnabled() and dialog.primary.text() == "Install…"
    dialog.close()
