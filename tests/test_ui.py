import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QPushButton,
    QStyle,
    QStyleOptionComboBox,
    QTabWidget,
    QWidget,
)

from geoshottr import addons, config
from geoshottr.app import Preferences, QApplication, Setup, Window, theme
from geoshottr.build_info import BUILD_ID, REPOSITORY
from geoshottr.controls import Dropdown
from geoshottr.dialogs import AddonPath, ToolbarConfirmation
from geoshottr.domain import Fix
from geoshottr.folderguide import FolderGuide


def test_dropdown_spacing_follows_selection(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    kinds = ["msfs2024", "msfs2020", "xp11", "xp12"]
    monkeypatch.setattr("geoshottr.dialogs.supported", lambda: kinds)
    monkeypatch.setattr(addons, "discover", lambda: [])
    cfg = config.Settings(enabled=kinds, folders=[[str(tmp_path), "auto", "*.png"]])
    theme(cfg)
    prefs = Preferences(cfg)
    tabs = prefs.findChild(QTabWidget)
    manual = prefs.toolbar.manual

    def check(box):
        app.processEvents()
        option = QStyleOptionComboBox()
        box.initStyleOption(option)
        assert option.currentText == box.currentText()
        control = QStyle.ComplexControl.CC_ComboBox
        rect = box.style().subControlRect
        field = rect(control, option, QStyle.SubControl.SC_ComboBoxEditField, box)
        arrow = rect(control, option, QStyle.SubControl.SC_ComboBoxArrow, box)
        end = field.left() + box.fontMetrics().horizontalAdvance(box.currentText())
        # The 12 px chevron is centered inside its clickable area.
        assert 7 <= arrow.center().x() - 5 - end <= 14

    try:
        tabs.setCurrentWidget(prefs.toolbar)
        prefs.show()
        for width in (805, 1100):
            prefs.resize(width, 550)
            app.processEvents()
            right = manual.geometry().right()
            for kind in kinds:
                manual.setCurrentIndex(manual.findData(kind))
                check(manual)
                assert manual.geometry().right() == right
        manual.showPopup()
        app.processEvents()
        assert manual.view().viewport().width() > max(
            manual.fontMetrics().horizontalAdvance(manual.itemText(i)) for i in range(manual.count())
        )
        manual.hidePopup()
        tabs.setCurrentIndex(1)
        selector = prefs.table.cellWidget(0, 1).findChild(Dropdown)
        for kind in ("xp11", "msfs"):
            selector.setCurrentIndex(selector.findData(kind))
            check(selector)
            assert prefs.read_fields().folders[0][1] == kind
        tabs.setCurrentIndex(0)
        check(prefs.theme)
        check(prefs.family)
    finally:
        prefs.reject()


def test_dropdown_only_shortens_the_visible_label():
    app = QApplication.instance() or QApplication([])
    theme(config.Settings())
    box = Dropdown()
    name = "Long folder name / Departure to destination"
    box.addItem(name)
    box.resize(145, 32)
    option = QStyleOptionComboBox()
    box.initStyleOption(option)
    assert option.currentText.startswith("Long") and option.currentText.endswith("tion")
    assert box.currentText() == box.itemText(0) == name
    box.resize(box.sizeHint())
    box.initStyleOption(option)
    assert option.currentText == name
    app.processEvents()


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


def test_header_centers_status_between_title_and_pause(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    cfg = config.Settings(
        folders=[[str(tmp_path), "auto", "*.png"]],
        enabled=["msfs2020", "msfs2024", "xp11", "xp12"],
        tour_done=True,
    )
    theme(cfg)
    window = Window(cfg, offline=True)
    try:
        window.timer.stop()
        window.show()
        title = window.findChild(QLabel, "title")
        pause = window.pause_button
        minimum = window.minimumWidth()
        button_size = pause.size()
        button_rects = {}
        fix = None
        monkeypatch.setattr(window.engine.positions, "nearest", lambda sim: fix)

        def check(text):
            window.refresh()
            assert window.traystate.text() == text
            assert window.tray.toolTip() == f"GeoShottr · {text}"
            assert pause.text() == ("Resume" if text.startswith("Paused") else "Pause")
            for width in (minimum - 100, minimum + 1, minimum + 64, 1200, minimum):
                window.resize(width, 564)
                app.processEvents()
                assert window.minimumWidth() == minimum
                assert window.width() == max(width, minimum)
                dot = window.dot.geometry()
                status = window.status
                assert status.text() == text and not status.wordWrap()
                assert status.height() >= status.sizeHint().height()
                assert window.sim.width() >= window.sim.sizeHint().width()
                left_gap = dot.left() - title.geometry().right() - 1
                right_gap = pause.x() - status.geometry().right() - 1
                assert min(left_gap, right_gap) >= 12 and abs(left_gap - right_gap) <= 1
                assert status.x() - dot.right() - 1 == 4
                assert title.width() == title.sizeHint().width()
                assert status.width() == status.sizeHint().width()
                assert pause.size() == button_size
                assert pause.width() >= pause.sizeHint().width()
                assert pause.geometry() == button_rects.setdefault(window.width(), pause.geometry())

        check("Waiting for simulator")
        for sim, edition, name in (
            ("msfs", "msfs2020", "Microsoft Flight Simulator 2020"),
            ("msfs", "msfs2024", "Microsoft Flight Simulator 2024"),
            ("xp", "xp11", "X-Plane 11"),
            ("xp", "xp12", "X-Plane 12"),
        ):
            window.engine.detected[sim] = edition
            check(f"Waiting for position · {name}")
            fix = Fix(sim, 0, 0, 100)
            check(f"Ready · {name}")
            window.engine.detected[sim] = ""
            fix = Fix(sim, 0, 0, 100, edition=edition)
            check(f"Ready · {name}")
            if sim == "msfs" and sys.platform == "win32":
                assert name in window.shortcut.toolTip()
                assert window.keycaps.keys == ["Ctrl", "Shift", "G"]
                assert window.sim.itemText(window.sim.findData(edition)) == name
            if sim == "xp":
                assert window.keycaps.isHidden()
                assert "Microsoft Flight Simulator" not in window.shortcut.text()
            window.toggle()
            check(f"Paused · {name}")
            window.toggle()
            fix = None
            check("Waiting for simulator")
        fix = Fix("msfs", 0, 0, 100)
        check("Ready · Microsoft Flight Simulator")
        fix = Fix("xp", 0, 0, 100)
        check("Ready · X-Plane")
        fix = None
        window.engine.detected.update(msfs="msfs2024", xp="xp11")
        check("Select a simulator")
        window.engine.detected.update(msfs="", xp="")
        cfg.enabled = []
        check("Gallery only")
    finally:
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
        assert not any(b.text() == "Add-ons" for b in w.findChildren(QPushButton))
        assert not any("add-ons" in a.text().lower() for a in w.menu.actions())
        tabs = pref.findChild(QTabWidget)
        assert tabs.tabText(tabs.indexOf(pref.toolbar)) == "Toolbar"
        assert not pref.toolbar.loaded
        tabs.setCurrentWidget(pref.toolbar)
        pref.show()
        app.processEvents()
        assert pref.toolbar.loaded and not pref.toolbar.options
        pref.reject()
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
    settings = Preferences(config.Settings(), parent)
    dialog = settings.toolbar
    settings.findChild(QTabWidget).setCurrentWidget(dialog)
    settings.show()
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
    reviewed = []

    def cancel(review):
        reviewed.append(review.confirm.text())
        review.show()
        app.processEvents()
        path = review.findChild(AddonPath)
        assert path.toolTip() == str(current.target) and "…" in path.text()
        assert not path.wordWrap() and review.width() <= 540
        review.findChild(QPushButton, "copyPath").click()
        assert copied[-1] == str(current.target)
        assert next(b for b in review.findChildren(QPushButton) if b.isDefault()).text() == "Cancel"
        review.reject()
        return review.result()

    monkeypatch.setattr(ToolbarConfirmation, "exec", cancel)
    applied = []
    monkeypatch.setattr(addons, "apply", lambda *_: applied.append(True))
    dialog.remove.click()
    dialog.primary.click()
    assert reviewed == ["Remove", "Update"] and not applied
    settings.close()
    uninstall = Setup(uninstall=True)
    removal = uninstall.toolbar
    assert [item for _, item in removal.options] == [current]
    assert not hasattr(removal, "manual")
    removal.options[0][0].click()
    assert not removal.primary.isEnabled()


def test_toolbar_actions_preserve_unsaved_preferences(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    cfg = config.Settings(enabled=[], plugins=[], panel=False, dest=str(tmp_path / "Photos"))
    item = addons.Install("xp12", tmp_path / "X-Plane 12")
    installed = set()
    monkeypatch.setattr(addons, "discover", lambda: [item])
    monkeypatch.setattr(
        addons.Install, "installed", property(lambda i: "2.1.0" if i in installed else None)
    )
    monkeypatch.setattr(
        addons,
        "inspect_install",
        lambda i: addons.Check("Status", state="verified" if i in installed else "absent"),
    )
    monkeypatch.setattr(
        addons, "apply", lambda i, remove: (installed.remove if remove else installed.add)(i)
    )
    monkeypatch.setattr(ToolbarConfirmation, "exec", lambda review: 1)
    pref = Preferences(cfg)
    pref.show()
    pref.findChild(QTabWidget).setCurrentWidget(pref.toolbar)
    app.processEvents()
    pref.mode.setCurrentIndex(2)
    pref.toolbar.options[0][0].click()
    pref.toolbar.primary.click()
    assert pref.toolbar_changed and pref.panel.isChecked()
    assert pref.toolbar.primary.text() == "Reinstall…"
    saved = config.load()
    assert saved.enabled == saved.plugins == ["xp12"] and saved.panel
    assert saved.folders == [[str(item.root / "Output"), "xp12", "*.png"]]
    assert pref.read_fields().folders == saved.folders
    assert saved.mode == "png" and pref.read_fields().mode == "jpeg"
    pref.toolbar.remove.click()
    pref.reject()
    assert not installed and not config.load().plugins and config.load().mode == "png"


def test_manual_addon_from_empty_list(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    theme(config.Settings(theme="Light"))
    monkeypatch.setattr(addons, "discover", lambda: [])
    host = Setup()
    host.show()
    dialog = host.toolbar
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
    host.close()
