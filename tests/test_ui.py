import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QFontInfo, QKeySequence
from PySide6.QtTest import QTest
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
from geoshottr.captions import DEFAULT_CAPTION
from geoshottr.controls import Dropdown
from geoshottr.dialogs import (
    AddonPath,
    CaptionEditor,
    NativeOptions,
    ShortcutDialog,
    ToolbarConfirmation,
)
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


def test_experimental_camera_fields(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(addons, "discover", lambda: [])
    cfg = config.Settings(dest=str(tmp_path / "out"), enabled=["xp12"], sim="xp12")
    assert cfg.camera() == (None, "")
    assert config.Settings.from_saved({"model": "Custom 1"}).camera() == (None, "Custom 1")
    assert config.Settings.from_saved({"model": ""}).camera() == (None, "")
    p = Preferences(cfg)
    tabs = p.findChild(QTabWidget)
    tabs.setCurrentIndex(tabs.count() - 2)
    assert tabs.tabText(tabs.currentIndex()) == "Experimental"
    assert not p.camera_make.placeholderText() and not p.model.placeholderText()
    assert not p.camera_make.isEnabled() and not p.model.isEnabled()
    assert "X-Plane 12" in p.photo_previews.description
    p.camera_preset()
    assert p.photo_previews.camera == "X-Plane\niPhone 19 Pro Max"
    p.camera_make.setText("Custom")
    p.model.setText("Model A")
    preview = p.photo_previews
    assert [preview.tabText(i) for i in range(preview.count())] == [
        "iOS",
        "Windows",
        "macOS",
        "Linux",
        "Command line",
    ]
    p.show()
    for i in range(preview.count()):
        preview.setCurrentIndex(i)
        app.processEvents()
        sample = preview.currentWidget()
        assert sample.make == "Custom" and sample.model == "Model A"
        assert "JBU7244" in sample.description
        assert not sample.grab().isNull()
    p.model.setText("Sony a7rIV")
    assert all(preview.widget(i).model == "Sony a7rIV" for i in range(preview.count()))
    p.model.setText("Model A")
    p.camera_make_enabled.click()
    assert p.read_fields().camera() == (None, "Model A")
    p.camera_model_enabled.click()
    assert p.read_fields().camera() == (None, "")
    p.camera_make_enabled.click()
    p.captions.click()
    assert not p.photo_previews.description
    p.save_preset.click()
    p.commit()
    assert p.result() == 1
    current = config.load()
    assert current.camera() == ("Custom", "") and not current.captions
    assert current.model == "Model A"
    assert current.defaults().camera() == current.camera()
    app.processEvents()


def test_caption_editor_and_preset_tooltip(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(addons, "discover", lambda: [])
    prefs = Preferences(config.Settings(dest=str(tmp_path / "out"), enabled=["xp12"], sim="xp12"))
    assert prefs.caption_template == DEFAULT_CAPTION
    layout = "{flight} · {route}\n\nAbove {place} at {feet}\n{simulator}"
    expected = "JBU7244 · KATL → KJFK\n\nAbove Atlanta, GA at 10,000 ft\nX-Plane 12"

    def edit(dialog):
        for invalid in ("", "{bogus}", "{flight", "{flight.foo}", "x" * 513, "x\n" * 12, "{place}" * 3):
            dialog.editor.setPlainText(invalid)
            assert not dialog.apply.isEnabled()
        dialog.editor.setPlainText("Aboard ")
        dialog.editor.moveCursor(dialog.editor.textCursor().MoveOperation.End)
        buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
        buttons["Aircraft"].click()
        assert dialog.preview.toPlainText() == "Aboard Airbus A320"
        buttons["Restore default"].click()
        assert dialog.editor.toPlainText() == DEFAULT_CAPTION
        dialog.editor.setPlainText(layout)
        assert dialog.preview.toPlainText() == expected and dialog.apply.isEnabled()
        dialog.apply.click()
        return dialog.result()

    monkeypatch.setattr(CaptionEditor, "exec", edit)
    prefs.customize_caption()
    assert prefs.read_fields().caption_template == layout
    preset = next(b for b in prefs.findChildren(QPushButton) if "1.x preset" in b.text())
    assert config.LEGACY_CAMERA_MODEL in preset.toolTip() and "simulator" in preset.toolTip()
    preset.click()
    assert prefs.photo_previews.description == expected
    prefs.captions.click()
    assert not prefs.customize.isEnabled() and not prefs.photo_previews.description
    prefs.captions.click()
    assert prefs.photo_previews.description == expected
    prefs.places.click()
    assert "Above" not in prefs.photo_previews.description
    prefs.places.click()

    def cancel(dialog):
        dialog.editor.setPlainText("Never saved")
        dialog.reject()
        return dialog.result()

    monkeypatch.setattr(CaptionEditor, "exec", cancel)
    prefs.customize.click()
    assert prefs.caption_template == layout
    prefs.save_preset.click()
    prefs.commit()
    saved = config.load()
    assert saved.caption_template == saved.defaults().caption_template == layout
    other = Preferences(config.Settings(enabled=["xp12"], sim="xp12"))
    other.fill(saved.defaults())
    assert other.photo_previews.description == expected
    other.reject()
    app.processEvents()


def test_capture_type_section_and_tab_geometry(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(addons, "discover", lambda: [])
    cfg = config.Settings(enabled=["msfs2024"], sim="msfs2024", theme="Dark")
    theme(cfg)
    prefs = Preferences(cfg)
    tabs = prefs.findChild(QTabWidget)
    pages = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
    section = pages["Experimental"].findChild(QWidget, "captureType")
    assert section.accessibleName() == "Capture Type (Microsoft Flight Simulator 2024 only)"
    assert section.isAncestorOf(prefs.capture_options)
    assert section.isAncestorOf(prefs.capture_summary)
    prefs.show()
    app.processEvents()
    initial = prefs.size()
    for size in (initial, prefs.minimumSize(), initial * 1.2):
        prefs.resize(size)
        app.processEvents()
        geometry = prefs.geometry()
        for page in ("Experimental", "About", "General", "Experimental"):
            tabs.setCurrentWidget(pages[page])
            app.processEvents()
            assert prefs.geometry() == geometry
        assert section.isVisible() == (sys.platform == "win32")
        if section.isVisible():
            assert section.geometry().bottom() < prefs.photo_previews.geometry().top()
            assert section.geometry().bottom() < prefs.camera_make.geometry().top()
    cfg.msfs2024_capture = "simconnect"
    prefs.fill(cfg)
    assert "Current view" in prefs.capture_summary.text()
    assert "BMP" in prefs.capture_summary.text()
    assert "Window is the GeoShottr default" in prefs.capture_summary.text()
    prefs.fill(config.Settings(enabled=["msfs2020"], sim="msfs2020"))
    assert not prefs.capture_options.isEnabled()
    assert "Enable Microsoft Flight Simulator 2024" in prefs.capture_summary.text()
    prefs.reject()
    app.processEvents()


def test_capture_comparison_keeps_geoshottr_default_visible(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(addons, "discover", lambda: [])
    cfg = config.Settings(
        enabled=["msfs2024"],
        sim="msfs2024",
        msfs2024_capture="simconnect",
        mode="both",
        shortcut="Ctrl+Shift+F11",
        plugins=[],
        theme="Dark",
    )
    theme(cfg)
    p = Preferences(cfg)
    dialog = NativeOptions(p, cfg.msfs2024_capture, cfg.native_size, "")
    dialog.show()
    dialog.activateWindow()
    app.processEvents()
    try:
        initial = dialog.geometry()
        choices = dialog.choices
        assert dialog.method == "simconnect"
        assert len(choices) == 3
        default = config.Settings().msfs2024_capture
        assert default == "window"
        assert "GeoShottr default" in choices[default].accessibleName()
        (badge,) = [w for w in dialog.findChildren(QLabel) if w.text() == "GeoShottr default"]
        assert choices[default].isAncestorOf(badge)
        choices["simconnect"].setFocus()
        QTest.keyClick(choices["simconnect"], Qt.Key.Key_Right)
        app.processEvents()
        assert dialog.method == "devmode" and dialog.form.isRowVisible(0)
        for key in ("window", "simconnect", "devmode"):
            QTest.mouseClick(choices[key], Qt.MouseButton.LeftButton)
            app.processEvents()
            assert dialog.method == key
            assert all(w.isVisible() and w.accessibleDescription() for w in choices.values())
            assert sum(w.isChecked() for w in choices.values()) == 1
            assert badge.isVisible() and dialog.geometry() == initial
            assert "Ctrl+Shift+F11" in dialog.instructions.text()
            assert "toolbar" not in dialog.instructions.text()
            assert "two tagged files (PNG and JPEG)" in dialog.files.text()
            assert ("keeps the original" in dialog.files.text()) == (key != "window")
            assert dialog.form.isRowVisible(1) == (key == "devmode")
            assert dialog.position.text() and dialog.hdr.text() and dialog.reshade.text()
        dialog.size_choice.setCurrentIndex(dialog.size_choice.findData("original"))
        assert "any size" in dialog.instructions.text()
    finally:
        dialog.reject()
        p.reject()
        app.processEvents()


def test_native_capture_settings_and_guidance(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(addons, "discover", lambda: [])
    cfg = config.Settings(
        enabled=["msfs2024"], sim="msfs2024", dest=str(tmp_path / "library"), direct=False
    )
    source = tmp_path / "devmode"
    p = Preferences(cfg)
    assert p.capture_options.isEnabled() and p.msfs2024_capture == "window"
    assert "Window (GeoShottr default)" in p.capture_summary.text()

    def edit(dialog):
        assert "one tagged PNG" in dialog.files.text()
        assert "Enable shortcut" in dialog.instructions.text()
        dialog.choices["simconnect"].click()
        assert "BMP" in dialog.instructions.text() and not dialog.form.isRowVisible(1)
        assert "12 seconds" in dialog.instructions.text()
        assert "original BMP" in dialog.files.text()
        dialog.choices["devmode"].click()
        assert "8K without UI" in dialog.instructions.text() and dialog.form.isRowVisible(1)
        assert "90 seconds" in dialog.instructions.text() and "original PNG" in dialog.files.text()
        assert "enables direct capture" in dialog.files.text()
        assert "ReShade" in dialog.reshade.text()
        assert any("No simulator restart" in w.text() for w in dialog.findChildren(QLabel))
        dialog.size_choice.setCurrentIndex(dialog.size_choice.findData("4k"))
        dialog.folder.setText(str(source))
        assert "4K without UI" in dialog.instructions.text()
        return 1

    monkeypatch.setattr(NativeOptions, "exec", edit)
    p.capture_options.click()
    assert "DevMode PNG · 4K" in p.capture_summary.text()
    assert not source.exists() and cfg.msfs2024_capture == "window"
    assert p.direct.isChecked()
    p.save_preset.click()
    p.commit()
    assert p.result() == 1
    saved = config.load()
    assert saved.msfs2024_capture == "devmode" and saved.native_size == "4k"
    assert saved.native_folder == str(source)
    assert source.is_dir() == (sys.platform == "win32")
    other = Preferences(cfg)
    other.fill(saved.defaults())

    def cancel(dialog):
        assert dialog.method == "devmode"
        assert "GeoShottr default" in dialog.choices["window"].accessibleName()
        dialog.choices["window"].click()
        return 0

    monkeypatch.setattr(NativeOptions, "exec", cancel)
    other.customize_capture()
    assert other.capture_summary.text() == p.capture_summary.text()
    assert other.read_fields().native_size == "4k"
    assert other.read_fields().msfs2024_capture == "devmode"
    other.reject()
    app.processEvents()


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


def test_main_menu_and_sidebar_toggle(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(addons, "discover", lambda: [])
    opened = []

    def inspect_preferences(dialog):
        tabs = dialog.findChild(QTabWidget)
        opened.append([tabs.tabText(i) for i in range(tabs.count())])
        return 0

    monkeypatch.setattr(Preferences, "exec", inspect_preferences)
    window = Window(config.Settings(), offline=True)
    try:
        window.show()
        app.processEvents()
        more = window.findChild(QPushButton, "more")
        toggle = window.panel_toggle
        assert more.menu() == window.menu
        assert not any(b.text() == "Settings and folders" for b in window.findChildren(QPushButton))
        settings = next(a for a in window.menu.actions() if a.text() == "Settings…")
        for visible in (True, False, True):
            if toggle.isChecked() != visible:
                toggle.click()
            app.processEvents()
            assert window.capture_panel.isVisible() == visible
            assert more.isVisible() and toggle.isVisible()
            assert window.gallery_button.geometry().right() < more.x()
            assert more.geometry().right() < toggle.x()
            assert window.header.itemAt(window.header.count() - 1).widget() == toggle
            settings.trigger()
        assert len(opened) == 3 and all("Folders" in tabs for tabs in opened)
    finally:
        window.finish()
        window.hide()


def test_dashboard_shortcut_centering_and_recording(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(Window, "has_tray", lambda self: False)
    cfg = config.Settings(enabled=["msfs2024"], plugins=[], sim="msfs2024", theme="Dark")
    theme(cfg)
    w = Window(cfg, offline=True)
    try:
        w.show()
        w.timer.stop()
        w.update_shortcut("msfs2024")
        if sys.platform == "win32":
            below = next(
                label
                for label in w.capture_panel.findChildren(QLabel)
                if label.text() == "Output folder"
            )
            for height in (548, 720, 900):
                w.resize(960, height)
                app.processEvents()
                top = w.shortcut.y() - w.unit.geometry().bottom()
                bottom = below.y() - w.change_keys.geometry().bottom()
                assert abs(top - bottom) <= 1 and top > 0
                for item in (w.shortcut, w.keycaps, w.change_keys):
                    assert abs(item.geometry().center().x() - w.capture_panel.rect().center().x()) <= 1
                assert w.keycaps.centered and w.shortcut.alignment() == Qt.AlignmentFlag.AlignCenter
                assert w.shortcut.font().pixelSize() > 13
            assert w.change_keys.text() == "Change…"
            # Exercise the actual modal, including saving to an isolated profile.
            w.offline, w.setting_up = False, True
            generation = w.generation

            def record():
                dialog = app.activeModalWidget()
                assert isinstance(dialog, ShortcutDialog)
                edit = dialog.recorders["msfs"]
                QTest.keyClick(edit, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier)
                dialog.accept()

            QTimer.singleShot(0, record)
            w.change_keys.click()
            assert w.generation == generation + 1
            assert w.keycaps.keys == ["Ctrl", "J"]
            assert w.engine.config.shortcut == config.load().shortcut == "Ctrl+J"
            assert cfg.shortcut == "Ctrl+Shift+G"
            w.offline = True
            w.cfg.shortcut = ""
            w.update_shortcut("msfs2024")
            assert w.keycaps.isHidden() and w.change_keys.isVisible()
        w.cfg.enabled = []
        w.update_shortcut("")
        assert w.change_keys.isHidden() and w.shortcut.isHidden() and w.keycaps.isHidden()
    finally:
        w.finish()
        w.hide()


def test_shortcut_dialog_validation_cancel_and_xplane(monkeypatch):
    app = QApplication.instance() or QApplication([])
    cfg = config.Settings(enabled=["xp11", "xp12"], plugins=[], xp_shortcuts={"xp11": "Shift+F2"})
    w = Window(cfg, offline=True)
    try:
        dialog = ShortcutDialog(w, ["msfs"])
        dialog.show()
        app.processEvents()
        edit = dialog.recorders["msfs"]
        assert edit.hasFocus()
        QTest.keyClick(edit, Qt.Key.Key_Escape)
        assert not dialog.isVisible() and cfg.shortcut == "Ctrl+Shift+G"
        dialog.show()
        for bad in ("G", "Alt+F4", "Ctrl+W"):
            edit.setKeySequence(QKeySequence.fromString(bad))
            dialog.accept()
            assert dialog.isVisible() and dialog.error.isVisible()
            assert cfg.shortcut == "Ctrl+Shift+G"
        edit.clear()
        dialog.accept()
        assert dialog.result() and not dialog.cfg.shortcut

        w.update_shortcut("")
        assert w.shortcut_targets == ["xp11", "xp12"]
        w.update_shortcut("xp12")
        assert w.shortcut_targets == ["xp12"]

        def record_xp(dialog):
            dialog.recorders["xp12"].setKeySequence(QKeySequence.fromString("Shift+F8"))
            dialog.accept()
            return dialog.result()

        monkeypatch.setattr(ShortcutDialog, "exec", record_xp)
        generation = w.generation
        w.change_shortcut()
        w.update_shortcut("xp12")
        assert w.keycaps.keys == ["Shift", "F8"]
        assert w.cfg.xp_shortcuts == {"xp11": "Shift+F2", "xp12": "Shift+F8"}
        assert w.cfg.shortcut == cfg.shortcut and w.generation == generation
    finally:
        w.finish()
        w.hide()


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
