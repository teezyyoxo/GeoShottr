"""GeoShottr desktop application."""

import sys
import tomllib
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
if (ROOT / "pyproject.toml").exists():
    _release = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
else:
    from importlib.metadata import version

    # Python package metadata normalizes 2.0.0-dev1 to 2.0.0.dev1.
    _release = version("geoshottr").replace(".dev", "-dev")

# Simulator manifests and update comparisons use the numeric target. A tagged
# preview must still be offered the stable release with the same target.
VERSION = _release.partition("-")[0]
DEVELOPMENT = _release != VERSION or not (ROOT / "release-version.txt").is_file()
DISPLAY_VERSION = VERSION + "-dev" if DEVELOPMENT and _release == VERSION else _release
