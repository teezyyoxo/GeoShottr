"""Manual setup is independent of automatic discovery."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .addons import MSFS_PROFILES, XP_EXECUTABLES, Install, community_folder
from .controls import text_style
from .simulators import SHORT, TITLES


def folder_hints(kind, platform):
    """Return common locations as portable examples, without inspecting the PC."""
    if kind.startswith("msfs"):
        package, profile = MSFS_PROFILES[kind]
        base = rf"%LOCALAPPDATA%\Packages\Microsoft.{package}_8wekyb3d8bbwe\LocalCache"
        return [
            ("Microsoft Store / Xbox app", base + r"\Packages\Community"),
            ("Steam", rf"%APPDATA%\{profile}\Packages\Community"),
        ]
    name = SHORT[kind]
    if platform == "win32":
        return [
            ("Laminar Research", rf"%USERPROFILE%\Desktop\{name}"),
            ("Steam", rf"%ProgramFiles(x86)%\Steam\steamapps\common\{name}"),
        ]
    direct = ("Laminar Research", f"~/Desktop/{name}")
    if platform == "darwin":
        return [
            direct,
            ("Steam", f"~/Library/Application Support/Steam/steamapps/common/{name}"),
        ]
    return [
        direct,
        ("Steam", f"~/.local/share/Steam/steamapps/common/{name}"),
        (
            "Steam · Flatpak",
            f"~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/{name}",
        ),
    ]


def instructions(kind, platform):
    if kind == "msfs2024":
        return (
            "Choose Community2024 if available, or Community. If the toolbar is already installed, choose the folder that contains geoshottr-toolbar.",
            "Custom location? In MSFS 2024, open Marketplace → My Library → Settings → Open. Look for Community2024 beside Community.",
        )
    if kind == "msfs2020":
        return (
            "Choose the Community folder for MSFS 2020. GeoShottr places the toolbar inside it.",
            "Moved your packages? In UserCfg.opt, find InstalledPackagesPath and open the Community folder there. UserCfg.opt is one level above Packages in the example paths.",
        )
    exe = XP_EXECUTABLES.get(platform, XP_EXECUTABLES["linux"])
    tip = {
        "win32": "You can paste the folder path from File Explorer below.",
        "darwin": "Check Applications too. In Finder, press Shift + Command + G to open a hidden location.",
    }.get(platform, "Show hidden folders to find Steam. Some installs use ~/.steam/steam instead.")
    return (
        f"Select the main {SHORT[kind]} folder. It contains {exe} and Resources/plugins.",
        f"In Steam, right-click {SHORT[kind]} and choose Manage → Browse local files. {tip}",
    )


class FolderGuide(QDialog):
    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.item: Install | None = None
        self.setObjectName("preferences")
        self.setWindowTitle("Add manually · GeoShottr")
        self.resize(
            664, 462 if sys.platform.startswith("linux") else 420 if kind.startswith("msfs") else 388
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        platform = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
        target, tip = instructions(kind, sys.platform)
        layout.addWidget(self.label(f"{platform}     /     Add manually", "small"))
        layout.addWidget(self.label(TITLES[kind], "title"))
        layout.addWidget(self.label(target))
        for source, example in folder_hints(kind, sys.platform):
            card = QWidget()
            card.setObjectName("simRow")
            content = QHBoxLayout(card)
            content.setContentsMargins(12, 9, 10, 9)
            labels = QVBoxLayout()
            labels.setSpacing(4)
            labels.addWidget(self.label(source, "simName"))
            # Let long paths break at directory boundaries. Use path keeps the original string.
            sep = "\\" if sys.platform == "win32" else "/"
            display = self.label(
                example.replace(sep, sep + "\u200b").replace("X-Plane ", "X-Plane\u00a0"), "muted"
            )
            display.setAccessibleName(example)
            labels.addWidget(display)
            content.addLayout(labels, 1)
            pick = QPushButton("Use path")
            pick.setAccessibleName("Use path for " + source)
            pick.setAutoDefault(False)
            pick.clicked.connect(lambda _, path=example: self.use_path(path))
            content.addWidget(pick)
            layout.addWidget(card)
        layout.addWidget(self.label(tip, "muted"))
        layout.addStretch()
        self.path = QLineEdit()
        self.path.setAccessibleName("Simulator folder")
        self.path.setPlaceholderText("Paste a folder path or choose Browse…")
        fields = QHBoxLayout()
        fields.addWidget(self.path, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        fields.addWidget(browse)
        layout.addLayout(fields)
        self.status = self.label("", "addonState")
        self.status.setProperty("state", "review")
        self.status.hide()
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.choose = QPushButton("Select folder")
        text_style(self.choose, "primary")
        self.choose.setDefault(True)
        self.choose.setEnabled(False)
        self.choose.clicked.connect(self.validate_path)
        self.path.textChanged.connect(self.edited)
        buttons.addWidget(self.choose)
        layout.addLayout(buttons)
        self.path.setFocus()

    @staticmethod
    def label(value, style=""):
        label = QLabel(value)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        if style:
            text_style(label, style)
        return label

    def edited(self, value):
        self.choose.setEnabled(bool(value.strip()))
        self.status.hide()

    def use_path(self, example):
        path = Path(os.path.expandvars(example)).expanduser()
        if self.kind == "msfs2024":
            path = community_folder(self.kind, path.parent)
        self.path.setText(str(path))
        self.path.setFocus()
        self.path.end(False)

    def current(self):
        raw = self.path.text().strip().strip('"')
        if not raw:
            return None
        try:
            path = Path(os.path.expandvars(raw)).expanduser()
            return path if path.is_absolute() else None
        except (OSError, RuntimeError, ValueError):
            return None

    def browse(self):
        start = self.current()
        if start and not start.is_dir():
            start = next((p for p in start.parents if p.is_dir()), None)
        folder = QFileDialog.getExistingDirectory(
            self, "Select folder for " + SHORT[self.kind], str(start or Path.home())
        )
        if folder:
            self.path.setText(folder)

    def validate_path(self):
        path = self.current()
        if path and path.is_dir():
            item = Install(self.kind, path)
            if item.valid:
                self.item = item
                self.accept()
                return
            expected = (
                "the simulator folder containing the application and Resources/plugins"
                if item.xp
                else "Community2024 or Community"
                if self.kind == "msfs2024"
                else "Community"
            )
            message = f"For {SHORT[self.kind]}, choose {expected}."
        else:
            message = "Folder not found. Check the path or browse to your installation."
        self.status.setText(message)
        self.status.show()
        self.path.setFocus()
