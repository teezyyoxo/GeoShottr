import json
import logging
import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import platformdirs

from .captions import DEFAULT_CAPTION, validate_caption
from .simulators import FAMILIES, TITLES, matches, supported

DATA = Path(
    os.environ.get("GEOSHOTTR_HOME") or platformdirs.user_config_dir("GeoShottr", appauthor=False)
)
LOGS = (
    DATA / "logs"
    if "GEOSHOTTR_HOME" in os.environ
    else Path(platformdirs.user_log_dir("GeoShottr", appauthor=False))
)
SETTINGS = DATA / "settings.json"
LEGACY_CAMERA_MODEL = "iPhone 19 Pro Max"
NATIVE_SIZES = {"8k": (7680, 4320), "4k": (3840, 2160), "2k": (1920, 1080), "original": None}


def native_inbox(folder: str) -> Path:
    return Path(folder) if folder else Path(platformdirs.user_pictures_dir()) / "MSFS 2024 Screenshots"


def suggested_output():
    pictures = (
        Path.home() / "Pictures" if sys.platform == "win32" else Path(platformdirs.user_pictures_dir())
    )
    return pictures / "GeoShottr"


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(json.dumps(data, indent=2, ensure_ascii=False).encode())
            file.flush()
            os.fsync(file.fileno())
        except Exception:
            file.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def known_folders(items=None):
    from .addons import discover

    paths = []
    if sys.platform == "win32":
        video = Path(platformdirs.user_videos_dir())
        for path, kind in [
            (video / "Captures", "msfs"),
            (video / "NVIDIA" / "Microsoft Flight Simulator 2024", "msfs2024"),
            (video / "NVIDIA" / "Microsoft Flight Simulator", "msfs2020"),
        ]:
            if path.is_dir():
                paths.append([str(path), kind, "*Microsoft Flight Simulator*"])
    for item in discover() if items is None else items:
        if item.xp and item.valid:
            paths.append([str(item.root / "Output"), item.kind, "*.png"])
    return paths


def legacy(path):
    return [
        v.strip().strip("\"'")
        for v in re.findall(r"(?m)^\s*SCREENSHOT_PATH_\d+\s*=(.*)$", path.read_text("utf-8-sig"))
        if v.strip()
    ]


def chord(key):
    if not key:
        return ""
    parts = key.upper().split("+")
    mod = {"CTRL": "VK_LCONTROL", "SHIFT": "VK_LSHIFT", "ALT": "VK_LMENU"}
    if (
        len(parts) not in (2, 3)
        or any(t not in mod for t in parts[:-1])
        or len(set(parts)) != len(parts)
        or not re.fullmatch("([A-Z0-9]|F[1-9]|F1[01])", parts[-1])
        or key.upper() in ("ALT+F4", "CTRL+W", "CTRL+Q", "CTRL+S")
    ):
        raise ValueError(
            "Use Ctrl, Alt or Shift with one letter, digit or F1–F11. Avoid reserved shortcuts."
        )
    return "+".join(
        [mod[v] for v in parts[:-1]] + ["VK_" + parts[-1] if len(parts[-1]) > 1 else parts[-1].lower()]
    )


def simbrief_account(pilot: str, username: str) -> tuple[str, str] | None:
    """SimBrief looks up a dispatch by one identifier. Prefer the stable pilot ID."""
    pilot, username = pilot.strip(), username.strip()
    if pilot:
        if not re.fullmatch("[0-9]{1,7}", pilot):
            raise ValueError("Use a Pilot ID with 1–7 digits or clear it to use your username.")
        return "userid", pilot
    if username:
        if not username.isprintable() or len(username) > 100:
            raise ValueError("Check your SimBrief username.")
        return "username", username
    return None


@dataclass
class Settings:
    schema: int = 2
    folders: list[list[str]] = field(default_factory=list)
    sim: str = "auto"
    mode: str = "png"
    dest: str = ""
    template: str = "{name}"
    camera_make_enabled: bool = False
    camera_model_enabled: bool = False
    captions: bool = True
    caption_template: str = DEFAULT_CAPTION
    camera_make: str = ""
    model: str = LEGACY_CAMERA_MODEL
    private: bool = False
    replace: bool = False
    places: bool = True
    feet: bool = True
    theme: str = "System"
    shortcut: str = "Ctrl+Shift+G"
    xp_shortcuts: dict[str, str] = field(default_factory=dict)
    show_capture_panel: bool = True
    direct: bool = True
    msfs2024_capture: str = "window"
    native_size: str = "8k"
    native_folder: str = ""
    panel: bool = True
    port: int = 49000
    tray: bool = True
    minimized: bool = False
    startup: bool = False
    notify: bool = False
    sound: bool = False
    history: int = 10
    polling: bool = False
    use_defaults: bool = False
    font: str = "Zalando Sans"
    updates: str = "manual"
    grouping: str = "manual"
    pilot_id: str = ""
    simbrief_username: str = ""
    fallback_tail: str = ""
    tour_done: bool = False
    library: list[str] = field(default_factory=list)
    enabled: list[str] = field(default_factory=supported)
    plugins: list[str] = field(default_factory=supported)
    roots: dict[str, str] = field(default_factory=dict)

    def allows(self, kind):
        return kind in self.enabled and matches(self.sim, kind)

    @classmethod
    def from_saved(cls, values):
        # Earlier builds enabled the override by entering a model in Metadata.
        if not isinstance(values, dict):
            raise ValueError("Invalid settings")
        values = values.copy()
        if "camera_model_enabled" not in values:
            values["camera_model_enabled"] = bool(values.get("model"))
            values["model"] = values.get("model") or LEGACY_CAMERA_MODEL
        return cls(**values).validate()

    def camera(self):
        # None skips Make, while an enabled, blank Make follows the simulator.
        return (
            self.camera_make.strip() if self.camera_make_enabled else None,
            self.model.strip() if self.camera_model_enabled else "",
        )

    def active(self, provider):
        return [k for k in self.enabled if matches(provider, k) and self.allows(k)]

    def permits_panel(self, kind):
        return self.panel and any(k in self.plugins for k in self.active(kind))

    def validate(self):
        for f in fields(self):
            if not isinstance(getattr(self, f.name), type(getattr(Settings(), f.name))):
                raise ValueError("Invalid settings type")
        if (
            self.schema != 2
            or self.sim not in ("auto", *FAMILIES, *TITLES)
            or self.mode not in ("png", "both", "jpeg")
            or not 1 <= self.port <= 65535
            or not 1 <= self.history <= 50
        ):
            raise ValueError("Invalid settings")
        if (
            any(not isinstance(k, str) or k not in TITLES for k in self.enabled + self.plugins)
            or len(set(self.enabled)) != len(self.enabled)
            or any(
                k not in TITLES or not isinstance(v, str) or not Path(v).is_absolute()
                for k, v in self.roots.items()
            )
        ):
            raise ValueError("Invalid simulator selection")
        if self.theme not in ("Light", "Dark", "System", "Graphite", "Nordic", "Dusk", "Sand"):
            raise ValueError("Unknown appearance")
        if self.grouping not in ("manual", "auto", "off"):
            raise ValueError("Choose a flight grouping mode.")
        # Older profiles accepted up to twelve digits. Keep them readable, but
        # enforce SimBrief's current limit when entering or using the account.
        if self.pilot_id and not re.fullmatch(r"[0-9]{1,12}", self.pilot_id):
            raise ValueError("Enter your numeric SimBrief Pilot ID or leave it blank.")
        simbrief_account("", self.simbrief_username)
        if self.fallback_tail and not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9 -]{0,19}", self.fallback_tail
        ):
            raise ValueError("Use up to 20 letters, numbers, spaces or hyphens for your tail number.")
        if self.updates not in ("manual", "notify", "auto"):
            raise ValueError("Invalid update policy")
        if (
            not self.font.strip()
            or len(self.font) > 150
            or any(not isinstance(p, str) or not Path(p).is_absolute() for p in self.library)
        ):
            raise ValueError("Invalid font or gallery folder")
        validate_caption(self.caption_template)
        if self.camera_model_enabled and not self.model.strip():
            raise ValueError("Enter a model in Experimental or uncheck Model.")
        if any(
            len(v) > 80 or not v.isascii() or not v.isprintable()
            for v in self.camera()
            if v is not None
        ):
            raise ValueError("Use up to 80 printable ASCII characters for the camera make and model.")
        chord(self.shortcut)
        if any(
            kind not in ("xp11", "xp12") or not isinstance(keys, str) or len(keys) > 100
            for kind, keys in self.xp_shortcuts.items()
        ):
            raise ValueError("Invalid X-Plane shortcut display")
        if self.dest and not Path(self.dest).is_absolute():
            raise ValueError("Choose an absolute output path")
        if (
            self.msfs2024_capture not in ("window", "simconnect", "devmode")
            or self.native_size not in NATIVE_SIZES
        ):
            raise ValueError("Choose a valid MSFS 2024 capture method and size.")
        seen = set()
        for path, sim, pattern in self.folders:
            if (
                not isinstance(pattern, str)
                or sim not in ("auto", *FAMILIES, *TITLES)
                or not isinstance(path, str)
                or not Path(path).is_absolute()
            ):
                raise ValueError("Invalid capture folder")
            folder = Path(path).resolve()
            if folder in seen:
                raise ValueError("Duplicate capture folder")
            if folder.name.lower() == "geotagged" or (
                self.dest
                and (
                    folder == Path(self.dest).resolve()
                    or folder.is_relative_to(Path(self.dest).resolve())
                )
            ):
                raise ValueError("Keep the output separate from monitored folders")
            seen.add(folder)
        if self.msfs2024_capture == "devmode":
            inbox = native_inbox(self.native_folder)
            if not inbox.is_absolute():
                raise ValueError("Choose an absolute DevMode screenshot folder.")
            inbox = inbox.resolve()
            if inbox in seen or inbox.is_relative_to(Path(self.dest or suggested_output()).resolve()):
                raise ValueError(
                    "Choose a separate DevMode folder outside the output and monitored folders."
                )
        from .domain import Fix
        from .export import filename

        filename("Screenshot", self.template, Fix("msfs", 0, 0, 0))
        return self

    def save_defaults(self):
        self.validate()
        # Keep login registration and the choice to use this preset outside it.
        values = asdict(self)
        for name in (
            "startup",
            "use_defaults",
            "show_capture_panel",
            "updates",
            "pilot_id",
            "simbrief_username",
            "tour_done",
            "library",
            "enabled",
            "plugins",
            "roots",
        ):
            del values[name]
        atomic(DATA / "defaults.json", values)

    def defaults(self):
        values = json.loads((DATA / "defaults.json").read_text("utf8"))
        if not isinstance(values, dict) or values.get("schema") != self.schema:
            raise ValueError("Invalid personal defaults")
        values.update(
            startup=self.startup,
            use_defaults=self.use_defaults,
            show_capture_panel=self.show_capture_panel,
            updates=self.updates,
            pilot_id=self.pilot_id,
            simbrief_username=self.simbrief_username,
            tour_done=self.tour_done,
            library=self.library,
            enabled=self.enabled,
            plugins=self.plugins,
            roots=self.roots,
        )
        if not any(matches(values.get("sim", "auto"), k) for k in self.enabled):
            values["sim"] = "auto"
        result = Settings.from_saved(values)
        result.dest = result.dest or str(suggested_output())
        return result.validate()

    def remember_outputs(self, previous):
        """Keep previous gallery roots when a user redirects future screenshots."""
        roots = previous.output_paths() + [Path(f[0]) / "Geotagged" for f in previous.folders]
        self.library = list(dict.fromkeys([*self.library, *map(str, roots)]))

    def output_paths(self):
        if self.dest:
            return [Path(self.dest)]
        return [Path(p) / "Geotagged" for p, _, _ in self.folders]

    def gallery_paths(self):
        paths = [*self.output_paths(), *(Path(p) for p in self.library)]
        paths.extend(Path(p) / "Geotagged" for p, _, _ in self.folders)
        paths.extend(
            [
                suggested_output(),
                Path(platformdirs.user_videos_dir()) / "Captures/Geotagged",
                Path(platformdirs.user_pictures_dir()) / "GeoShottr/Geotagged",
            ]
        )
        return list(dict.fromkeys(paths))

    def save(self):
        self.validate()
        if SETTINGS.exists():
            try:
                old = json.loads(SETTINGS.read_text("utf8"))
                Settings.from_saved(old)
            except (TypeError, ValueError):
                pass
            else:
                atomic(DATA / "previous.json", old)
        atomic(SETTINGS, asdict(self))


def load(*, at_launch=False):
    for path in [SETTINGS, DATA / "previous.json"]:
        try:
            current = Settings.from_saved(json.loads(path.read_text("utf8")))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if at_launch and current.use_defaults:
            try:
                return current.defaults()
            except (OSError, ValueError, TypeError, AttributeError):
                logging.getLogger("geoshottr").warning(
                    "Personal defaults unavailable. Using last settings."
                )
        if not current.dest:
            current.dest = str(suggested_output())
            try:
                current.validate()
            except ValueError:
                current.dest = ""
        return current
    # A fresh profile stays offline until the user chooses a simulator.
    # Offer a lossless master and a JPEG for photo libraries on first setup.
    # Never change an existing profile's format or personal defaults on upgrade.
    return Settings(dest=str(suggested_output()), enabled=[], plugins=[], mode="both")
