"""Per-user, opt-in login launch."""

import plistlib
import subprocess
import sys
from pathlib import Path

from . import ROOT


def configure(enabled):
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.append(str(ROOT / "python-simconnect-version/main.py"))
    if sys.platform == "win32":
        import winreg

        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as key:
            if enabled:
                winreg.SetValueEx(key, "GeoShottr", 0, winreg.REG_SZ, subprocess.list2cmdline(command))
            else:
                try:
                    winreg.DeleteValue(key, "GeoShottr")
                except FileNotFoundError:
                    pass
        return
    if sys.platform == "darwin":
        file = Path.home() / "Library/LaunchAgents/org.geoshottr.desktop.plist"
        contents = plistlib.dumps(
            {"Label": "org.geoshottr.desktop", "ProgramArguments": command, "RunAtLoad": True}
        )
    else:
        import os

        file = (
            Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
            / "autostart/geoshottr.desktop"
        )
        if os.getenv("APPIMAGE"):
            command = [os.environ["APPIMAGE"]]
        args = " ".join('"' + arg.replace("%", "%%").replace('"', '\\"') + '"' for arg in command)
        contents = ("[Desktop Entry]\nType=Application\nName=GeoShottr\nExec=" + args + "\n").encode()
    if enabled:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(contents)
    else:
        file.unlink(missing_ok=True)
