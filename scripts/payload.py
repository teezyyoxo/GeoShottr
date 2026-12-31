"""Prepare platform payloads. Preserve the SDK-compiled panel registration between builds."""

import json
import shutil
import sys
import tomllib
from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[1]
version = tomllib.loads((root / "pyproject.toml").read_text("utf8"))["project"]["version"]
target = root / "build/payload"


def prepare():
    if sys.platform == "win32":
        src = root / "addons/msfs"
        spb = src / "Panel/GeoShottr.spb"
        if (
            sha256(spb.read_bytes()).hexdigest()
            != "ece856cca98e66f4c7635c78a4b4d7cfafd2ac129b530ff0e1f15a2b26fd4745"
        ):
            raise ValueError("Review the rebuilt toolbar registration")
        for year in ("2020", "2024"):
            out = target / ("msfs" + year)
            if out.exists():
                shutil.rmtree(out)
            (out / "InGamePanels").mkdir(parents=True)
            shutil.copy2(spb, out / "InGamePanels" / spb.name)
            shutil.copytree(src / "html_ui", out / "html_ui")
            files = [
                {
                    "path": p.relative_to(out).as_posix(),
                    "size": p.stat().st_size,
                    "date": p.stat().st_mtime_ns // 100 + 116444736000000000,
                }
                for p in sorted(out.rglob("*"))
                if p.is_file()
            ]
            package = json.loads((src / "manifest.json").read_text("utf-8-sig"))
            if year == "2020":
                for field in (
                    "builder",
                    "minimum_compatibility_version",
                    "export_type",
                    "package_order_hint",
                ):
                    package.pop(field, None)
                package["minimum_game_version"] = "1.37.18"
            package["package_version"] = version.partition("-")[0]
            package["total_package_size"] = str(sum(f["size"] for f in files))
            (out / "manifest.json").write_text(json.dumps(package, indent=2), "utf8")
            (out / "layout.json").write_text(json.dumps({"content": files}, indent=2), "utf8")
    name = {"win32": "win", "darwin": "mac"}.get(sys.platform, "lin")
    out = target / "xp/64"
    out.mkdir(exist_ok=True, parents=True)
    shutil.copy2(root / "build/native/GeoShottr.xpl", out / (name + ".xpl"))
    shutil.copy2(root / ".tools/xplane/SDK/license.txt", out.parent / "XPLM-license.txt")


if __name__ == "__main__":
    prepare()
