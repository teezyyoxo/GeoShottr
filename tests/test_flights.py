import ctypes
import json
import time
from dataclasses import replace
from pathlib import Path

import piexif
import pytest
from PIL import Image
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QFontMetrics
from PySide6.QtNetwork import QNetworkReply
from PySide6.QtWidgets import QApplication

from geoshottr import config
from geoshottr.app import Window, theme
from geoshottr.develop import Edit, History, export_copy
from geoshottr.dialogs import Preferences, Tour
from geoshottr.domain import Fix
from geoshottr.engine import Engine, Job
from geoshottr.export import export, flight_copy, read_aircraft
from geoshottr.filmstrip import fit_font
from geoshottr.flight_ui import Dispatch, Flights, library_sessions
from geoshottr.flights import Leg, airport, copy_group, parse_plan, recent
from geoshottr.gallery import description
from geoshottr.providers import VERSION_REF, xp_aircraft, xp_text
from geoshottr.windows import AircraftInfo, aircraft_fix


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "profile")
    monkeypatch.setattr(config, "SETTINGS", config.DATA / "settings.json")
    return config.Settings(dest=str(tmp_path / "photos"), tour_done=True)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def shot(folder):
    path = folder / "picture.png"
    Image.new("RGB", (28, 20), "navy").save(path)
    return path


def dispatch():
    return json.dumps(
        {
            "origin": {"icao_code": "KATL"},
            "destination": {"icao_code": "KJFK"},
            "general": {"flight_number": "0123", "icao_airline": "DAL"},
            "aircraft": {"reg": "N818GS"},
            "times": {"generated": str(int(time.time()))},
        }
    )


def test_airports_including_ga():
    assert airport(33.8046, -83.9963, 287, True) == "2GA9"
    assert airport(33.6367, -84.4281, 313, None) == "KATL"
    assert not airport(33.6367, -84.4281, 413, None)
    assert not airport(33.6367, -84.4281, 313, False)
    assert not airport(0, 179.9, 313, True)


def test_no_flyover_or_invented_departure(env):
    book = Engine(env, lambda *_: None).flights
    for t in (0, 10, 90):
        f = book.observe(Fix("xp", 33.6367, -84.4281, 800, at=t, on_ground=False))
    assert not book.legs[f.leg].origin and not book.legs[f.leg].destination
    assert not recent()
    for t in (120, 145):
        f = book.observe(Fix("xp", 33.6367, -84.4281, 313, at=t, on_ground=True))
    assert book.legs[f.leg].route == "Unknown departure → KATL"
    assert book.observe(replace(f, at=150, on_ground=False)).leg != f.leg


def test_automatic_ga_folder_and_version_link(env, tmp_path):
    env.grouping = "auto"
    env.mode = "both"
    events = []
    e = Engine(env, lambda k, v: events.append(k))

    def observe(at, lat, lon, m, on_ground):
        return e.positions.put(
            Fix("xp", lat, lon, m, at=at, on_ground=on_ground, tail="G-TEST", edition="xp12")
        )

    origin = observe(0, 33.3573, -84.5718, 246, True)
    e.process(Job(shot(tmp_path), origin, 1))
    [leg] = recent()
    assert len(leg.files) == 2 and not leg.flight and leg.origin == "KFFC"
    file = Path(leg.files[0])
    hist = History(file)
    hist.change(Edit(fade=15))
    version = export_copy(file, hist.current, tmp_path, "edit")
    hist.save(version)
    first = observe(20, 33.37, -84.57, 350, False)
    observe(60, 33.41, -84.50, 1500, False)
    observe(140, 33.6367, -84.4281, 313, True)
    observe(145, 33.6367, -84.4281, 350, False)
    assert first.leg == origin.leg and not e.flights.legs[first.leg].destination
    observe(240, 33.87633, -84.30213, 306, True)
    landing = observe(262, 33.87633, -84.30213, 306, True)
    assert landing.leg == origin.leg
    e.flights.viewing = True
    e.flights.flush()
    assert file.exists()
    e.flights.viewing = False
    e.flights.flush()
    [done] = recent()
    assert done.route == "KFFC → KPDK"
    assert Path(done.folder).name.startswith(done.route) and "relocated" in events
    assert all(Path(file).is_file() for file in done.files) and not file.exists()
    assert not History(version).unavailable
    assert History(version).original == Path(done.files[0])
    assert not description(History(version).original)[1].flight
    e.process(Job(shot(tmp_path), landing, 2))
    assert len(recent()[0].files) == 4
    assert observe(300, 33.88, -84.30213, 350, False).leg != landing.leg


def test_missing_data_gap_tail_teleport_off(env):
    e = Engine(env, lambda *_: None)
    original = Fix("msfs", 0, 1, 1200, at=0, tail="n13x")
    fix = e.positions.put(original)
    assert e.positions.put(replace(original, tail="", at=1)).tail == "N13X"
    change = e.positions.put(replace(original, tail="N23Y", at=2))
    assert change.leg != fix.leg
    jump = e.positions.put(replace(change, lat=30, at=3))
    assert jump.leg != change.leg
    assert e.positions.put(replace(jump, at=3600)).leg != jump.leg
    cfg = replace(env, grouping="off", fallback_tail="N77GS")
    e = Engine(cfg, lambda *_: None)
    fix = e.positions.put(replace(original, tail=""))
    assert not fix.leg and fix.tail == "N77GS" and not e.flights.active


def test_metadata_preserved_and_private(tmp_path):
    orig = shot(tmp_path)
    source = orig.read_bytes()
    fix = Fix("msfs", 41, -73, 1084, tail="N818GS", flight="DAL0123")
    for file in export(orig, fix, mode="both"):
        with Image.open(file) as im:
            assert read_aircraft(im.getexif()) == ("N818GS", "DAL0123")
        before = file.read_bytes()
        version = export_copy(file, Edit(), tmp_path, "edit", "WebP")
        assert description(version)[1].flight == fix.flight
        no_meta = export_copy(file, Edit(), tmp_path, "private", metadata=False)
        assert not description(no_meta)[1].identity
        grouped = flight_copy(file, tmp_path / "Geotagged", "G-ABCD", "")
        with Image.open(grouped) as result, Image.open(file) as prev:
            assert result.tobytes() == prev.tobytes()
            assert result.getexif().get_ifd(34853) == prev.getexif().get_ifd(34853)
            assert read_aircraft(result.getexif()) == ("G-ABCD", "")
            assert b"Flight number" not in result.getexif().get_ifd(34665)[37510]
        assert file.read_bytes() == before
    assert orig.read_bytes() == source
    unknown = export(orig, replace(fix, tail="", flight="0"))[0]
    with Image.open(unknown) as result:
        assert b"Tail number: Unknown" in result.getexif().get_ifd(34665)[37510]


def test_existing_user_comment(tmp_path):
    path = tmp_path / "notes.jpg"
    old = b"ASCII\0\0\0Original comment"
    Image.new("RGB", (10, 10)).save(path, exif=piexif.dump({"Exif": {37510: old}}))
    [file] = export(path, Fix("xp", 50, 3, 55, tail="D-ABCD", flight="714"))
    assert description(file)[1].tail == "D-ABCD"
    assert piexif.load(str(file))["Exif"][37510] == old


def test_group_collision_and_rollback(env, tmp_path):
    f = shot(tmp_path)
    leg = Leg("abc", time.time(), "xp", "KATL", "KJFK", tail="N123")
    a = copy_group(leg, [f], Path(env.dest))
    b = copy_group(leg, [f], Path(env.dest))
    assert a != b and len(recent()) == 2
    with pytest.raises(OSError):
        copy_group(leg, [f, tmp_path / "absent.png"], Path(env.dest))
    assert set(Path(env.dest).iterdir()) == {a, b}
    assert f.exists() and not description(f)[1].identity


def test_simbrief_plan_needs_evidence(env):
    plan = parse_plan(dispatch())
    assert plan.flight == "DAL0123" and plan.tail == "N818GS"
    empty = Leg("abc", time.time(), "msfs")
    assert not plan.matches(empty)
    assert not plan.matches(replace(empty, tail=plan.tail, origin="EGLL"))
    assert not plan.matches(replace(empty, tail="G-ABC", origin="KATL"))
    assert not replace(plan, generated=0).matches(replace(empty, origin="KATL"))
    assert plan.matches(replace(empty, tail=plan.tail))
    with pytest.raises(ValueError):
        parse_plan('{"error":"unknown user"}')
    data = json.loads(dispatch())
    data["general"]["flight_number"] = {}
    assert not parse_plan(json.dumps(data)).flight
    e = Engine(env, lambda *_: None)
    e.flights.plan = plan
    first = e.positions.put(Fix("msfs", 33.6367, -84.4281, 313, on_ground=True))
    assert first.flight == plan.flight and e.flights.legs[first.leg].destination == "KJFK"
    conflict = e.positions.put(replace(first, tail="G-XXX", flight="", at=first.at + 1))
    assert not conflict.flight and not e.flights.legs[conflict.leg].destination


@pytest.mark.parametrize("mode", ["off", "manual", "auto"])
def test_dispatch_caption_is_bound_to_capture(env, mode):
    env.grouping = mode
    data = json.loads(dispatch())
    data["aircraft"].update(name="Airbus A320-200", icaocode="A320")
    plan = parse_plan(json.dumps(data))
    assert plan.aircraft == "Airbus A320-200"
    book = Engine(env, lambda *_: None).flights
    book.plan = plan
    raw = Fix(
        "msfs",
        33.749,
        -84.388,
        3048,
        edition="msfs2024",
        tail=plan.tail,
        flight="0123",
        on_ground=False,
    )
    first = book.observe(raw)
    assert (first.origin, first.destination, first.flight, first.aircraft) == (
        "KATL",
        "KJFK",
        "DAL0123",
        "Airbus A320-200",
    )
    assert bool(book.legs) == (mode != "off")
    book.plan = replace(plan, generated=0)
    book.split("msfs")
    other = book.observe(replace(raw, aircraft="C172"))
    assert not other.origin and not other.destination and other.aircraft == "C172"
    assert first.destination == "KJFK"
    book.plan = plan
    conflict = book.observe(replace(raw, tail="N123AB", aircraft="C172"))
    assert not conflict.destination and conflict.aircraft == "C172"


def test_provider_fields():
    class Bridge:
        def gs_model(self):
            return b"B738"

        def gs_aircraft(self, pointer):
            info = ctypes.cast(pointer, ctypes.POINTER(AircraftInfo)).contents
            info.tail = b"N1122 "
            info.flight = b"703"
            info.ground = 1
            return 1

    fix = aircraft_fix(Bridge(), (30, 20, 200), "msfs2024")
    assert fix.tail == "N1122" and fix.flight == "703" and fix.on_ground
    assert fix.aircraft == "B738"
    assert replace(fix, aircraft="TT:ATCCOM.AC_MODEL_A320.0.text").aircraft == "A320"
    start = VERSION_REF + 1
    model = {start + i: (10, ord(ch)) for i, ch in enumerate("C172")}
    assert xp_text(model, 11, start, 4) == "C172"
    assert not xp_text(model, 13, start, 4)
    data = {i + 4: (0, c) for i, c in enumerate(b"G-TEST\0")}
    data[3] = (0, 0)
    assert xp_aircraft(data, 1) == ("G-TEST", False)
    assert xp_aircraft(data, 3) == ("", None)


def test_tour_preferences_and_defaults(env, app):
    tour = Tour(env)
    tour.grouping.setCurrentIndex(tour.grouping.findData("auto"))
    tour.cfg.pilot_id = "51234"
    cfg = tour.configuration()
    assert cfg.grouping == "auto" and cfg.pilot_id == "51234"
    tour.reject()
    prefs = Preferences(cfg)
    prefs.flight_options.tail.setText("n88xy")
    cfg = prefs.read_fields()
    assert cfg.fallback_tail == "N88XY"
    cfg.save_defaults()
    cfg.pilot_id = ""
    assert cfg.defaults().pilot_id == ""
    with pytest.raises(ValueError):
        replace(cfg, pilot_id="a&b").validate()
    prefs.reject()


def test_main_refresh_and_review(env, tmp_path, app):
    theme(env)
    w = Window(env, offline=True)
    assert not w.sync_plan.isEnabled()
    try:
        dispatch_client = Dispatch(w)
        dispatch_client.result.connect(w.plan_result)

        class Reply:
            def error(self):
                return QNetworkReply.NetworkError.NoError

            def attribute(self, key):
                return 200

            def readAll(self):
                return QByteArray(dispatch().encode())

            def deleteLater(self):
                pass

        reply = Reply()
        dispatch_client.reply = reply
        dispatch_client.complete(reply)
        assert "KATL → KJFK" in w.route.text() and w.sync_plan.isEnabled()
        fix = w.engine.positions.put(Fix("msfs", 33.6367, -84.4281, 313, on_ground=True))
        w.refresh()
        assert "N818GS" in w.flight_label.text()
        w.engine.process(Job(shot(tmp_path), fix, 1))
        dialog = Flights(env, w.engine.flights, w)
        assert len(dialog.selected()) == 1
        dialog.select(False)
        assert not dialog.copy.isEnabled()
        dialog.select(True)
        dialog.end.setText("../")
        assert not dialog.copy.isEnabled()
        dialog.end.setText("KFLL")
        dialog.reg.setText("N7112")
        dialog.use_current()
        updated = w.engine.positions.put(Fix("msfs", 33.6367, -84.4281, 313, on_ground=True))
        assert updated.tail == "N7112" and w.engine.flights.legs[fix.leg].destination == "KFLL"
        w.plan_result(None)
        assert w.route.isHidden()
    finally:
        w.finish()


def test_gapped_sessions_and_full_altitude(tmp_path, app):
    paths = [
        (tmp_path / "first.jpg", 100),
        (tmp_path / "next.png", 600),
        (tmp_path / "later.png", 10000),
    ]
    assert [len(g.files) for g in library_sessions(paths)] == [1, 2]
    text = "89.999° S  179.999° W · -101,000 ft"
    for width in [225, 250, 312]:
        font = fit_font(app.font(), text, width, 13)
        assert QFontMetrics(font).horizontalAdvance(text) <= width
