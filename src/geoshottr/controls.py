"""Desktop controls and small vector icons."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionComboBox,
    QWidget,
)

from . import ROOT


@lru_cache
def register_font():
    QFontDatabase.addApplicationFont(str(ROOT / "images/fonts/ZalandoSans-Variable.ttf"))


def load_ui_font(family="Zalando Sans"):
    register_font()
    if family not in QFontDatabase.families():
        family = "Zalando Sans"
    font = QFont(family)
    font.setPixelSize(14)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setKerning(True)
    if family == "Zalando Sans":
        font.setVariableAxis(QFont.Tag("wdth"), 95)
        font.setVariableAxis(QFont.Tag("wght"), 320)
    QApplication.setFont(font)


def text_style(widget: QWidget, name: str):
    """Use the font's actual weight axis. Qt stylesheets round to named faces."""
    widget.setObjectName(name)
    if name == "title":
        weight = 465
    elif name in ("count", "muted"):
        weight = 345
    elif name in ("section", "place", "status", "small", "segment", "primary", "simName", "addonState"):
        weight = 380
    else:
        return
    font = widget.font()
    if QApplication.font().family() == "Zalando Sans":
        font.setVariableAxis(QFont.Tag("wght"), weight)
    widget.setFont(font)


paths = {
    "check": "M4 12L9 17L20 6",
    "gallery": "M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z",
    "map": "M2 5L9 2L15 5L22 2V19L15 22L9 19L2 22ZM9 2V19M15 5V22",
    "folder": "M2.5 6Q2.5 4 4 4H9L11 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z M3 10H21",
    "settings": "M3 7H7M12 7H21M3 17H13M18 17H21 M7 7a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0 M13 17a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0",
    "pause": "M8 5V19 M16 5V19",
    "resume": "M7 4L19 12L7 20Z",
    "back": "M14 5L7 12L14 19",
    "next": "M10 5L17 12L10 19",
    "edit": "M4 16L16.5 3.5Q18 2 19.5 3.5L21 5Q22 6 20.5 7.5L8 20L3 21Z M14 6L18 10",
    "pin": "M12 22Q4 14 4 10A8 8 0 1 1 20 10Q20 14 12 22Z M9 10a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
    "camera": "M3 7H7L9 4H15L17 7H21V20H3Z M8 13a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
    "panel": "M3 4H21V20H3Z M3 9H21 M14 9V20",
    "refresh": "M21 10a9 9 0 0 0-16-3L3 10M3 4v6h6M3 14a9 9 0 0 0 16 3l2-3M21 20v-6h-6",
    "copy": "M9 9H20V21H9Z M5 15H3V3H15V5",
    "keys": "M2 5H22V19H2ZM6 9H7M11 9H12M16 9H17M7 15H17",
}


def glyph(name, color="#8b9fb3", size=17):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{paths[name]}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return pix


class Dropdown(QComboBox):
    """Fit the closed field to the selection. Qt still measures all items for the popup."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.currentTextChanged.connect(self.updateGeometry)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        option = QStyleOptionComboBox()
        super().initStyleOption(option)
        text = option.fontMetrics.size(Qt.TextFlag.TextSingleLine, option.currentText)
        return self.style().sizeFromContents(QStyle.ContentsType.CT_ComboBox, option, text, self)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        # Long folder and LUT names can exceed their panel. Only shorten the painted label.
        field = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        option.currentText = option.fontMetrics.elidedText(
            option.currentText, Qt.TextElideMode.ElideMiddle, max(0, field.width() - 1)
        )

    def minimumSizeHint(self) -> QSize:
        return super().minimumSizeHint().boundedTo(self.sizeHint())

    def widest_width(self) -> int:
        """Reserve stable layout space when switching between short and long labels."""
        return super().sizeHint().width()


class Segments(QWidget):
    currentIndexChanged = Signal(int)

    def __init__(self, options, value):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setSpacing(3)
        layout.setContentsMargins(0, 0, 0, 0)
        self.keys = list(options)
        self.buttons = []
        self.index = -1
        for i, title in enumerate(options.values()):
            b = QPushButton(title)
            text_style(b, "segment")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _, idx=i: self.setCurrentIndex(idx))
            self.buttons.append(b)
            layout.addWidget(b, 4 if len(title) > 6 else 3)
        self.setCurrentIndex(self.findData(value))

    def setCurrentIndex(self, index):
        if index != self.index:
            self.index = index
            self.buttons[index].setChecked(True)
            self.currentIndexChanged.emit(index)

    def findData(self, value):
        return self.keys.index(value)

    def currentData(self):
        return self.keys[self.index]
