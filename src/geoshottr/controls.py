"""Desktop controls and small vector icons."""

import sys
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPixmap,
)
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
    "sidebar": "M5 4H19Q21 4 21 6V18Q21 20 19 20H5Q3 20 3 18V6Q3 4 5 4ZM15 4V20",
    "flights": "M3 12L10 9V4Q12 0 14 4V9L21 12V15L14 13V18L17 20V22L12 21L7 22V20L10 18V13L3 15Z",
    "refresh": "M21 10a9 9 0 0 0-16-3L3 10M3 4v6h6M3 14a9 9 0 0 0 16 3l2-3M21 20v-6h-6",
    "copy": "M9 9H20V21H9Z M5 15H3V3H15V5",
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


def key_labels(sequence: QKeySequence, platform: str) -> list[str]:
    """Keep the final key intact, including a literal plus or a keypad key."""
    if sequence.isEmpty():
        return []
    combo = sequence[0]  # type: ignore[index]  # Missing from PySide6's type stubs.
    mods = combo.keyboardModifiers()
    flag = Qt.KeyboardModifier
    if platform == "darwin":
        # Qt maps Command to ControlModifier and physical Control to MetaModifier.
        names = [
            (flag.MetaModifier, "Control"),
            (flag.AltModifier, "Option"),
            (flag.ShiftModifier, "Shift"),
            (flag.ControlModifier, "Command"),
        ]
    else:
        names = [
            (flag.MetaModifier, "Win" if platform == "win32" else "Super"),
            (flag.ControlModifier, "Ctrl"),
            (flag.AltModifier, "Alt"),
            (flag.ShiftModifier, "Shift"),
        ]
    keys = [name for mask, name in names if mods & mask]
    last = QKeySequence(combo.key()).toString(QKeySequence.SequenceFormat.NativeText)
    if not last:
        return []
    return [*keys, ("Num " if mods & flag.KeypadModifier else "") + last]


class Keycaps(QWidget):
    """Paint high-DPI key faces using the current theme and system key names."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.keys: list[str] = []
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_sequence(self, sequence: QKeySequence):
        self.keys = key_labels(sequence, sys.platform)
        self.setAccessibleName(" + ".join(self.keys))
        self.update()

    def paintEvent(self, event):
        if not self.keys:
            return
        app = QApplication.instance()
        if app is None:
            return
        colors = app.property("filmColors") or ["#f6f7f9", "#ffffff", "#182330", "#526376", "#c9d0da"]
        page, wash, ink, muted, edge = map(QColor, colors[:5])
        dark = page.lightness() < 135
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Medium)
        metrics = QFontMetrics(font)
        widths = [max(29, metrics.horizontalAdvance(key) + 17) for key in self.keys]
        width = sum(widths) + 18 * (len(widths) - 1)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        scale = min(1.0, (self.width() - 2) / width)
        painter.translate(1, (self.height() - 28 * scale) / 2)
        painter.scale(scale, scale)
        face = QLinearGradient(0, 0, 0, 24)
        face.setColorAt(0, wash.lighter(133) if dark else QColor("#ffffff"))
        face.setColorAt(1, wash.lighter(108) if dark else page.darker(102))
        for i, (key, size) in enumerate(zip(self.keys, widths, strict=True)):
            if i:
                painter.setPen(muted)
                painter.drawText(QRectF(0, 0, 18, 24), Qt.AlignmentFlag.AlignCenter, "+")
                painter.translate(18, 0)
            rect = QRectF(0, 0, size, 24)
            painter.setPen(edge)
            painter.setBrush(page.darker(150) if dark else edge)
            painter.drawRoundedRect(rect.translated(0, 3), 5, 5)
            painter.setBrush(face)
            painter.drawRoundedRect(rect, 5, 5)
            painter.setPen(ink)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, key)
            painter.translate(size, 0)
        painter.end()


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
