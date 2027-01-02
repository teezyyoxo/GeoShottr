"""Live, local photo-info previews of a single example capture."""

from datetime import datetime
from functools import lru_cache
from html import escape

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QTabWidget, QWidget

from . import ROOT
from .captions import DEFAULT_CAPTION
from .domain import Fix
from .export import make_exif
from .photo_metadata import caption

VIEWS = ("iOS", "Windows", "macOS", "Linux", "Command line")


@lru_cache(maxsize=1)
def thumbnail():
    banner = QPixmap(str(ROOT / "images/hero.jpg"))
    side = banner.height()
    return banner.copy(banner.width() - side, 0, side, side).scaledToWidth(
        96, Qt.TransformationMode.SmoothTransformation
    )


def sample_photo(kind, places, caption_template, *, make=None, model="", captions=True):
    sim = "msfs" if kind.startswith("msfs") else "xp"
    sample = Fix(
        sim,
        33.749,
        -84.388,
        3048,
        utc=datetime(2026, 12, 24, 16, 35, 46).astimezone(),
        edition=kind,
        aircraft="Airbus A320",
        tail="N724GS",
        flight="JBU7244",
        origin="KATL",
        destination="KJFK",
    )
    exif = Image.Exif()
    exif.load(
        make_exif(
            None,
            sample,
            model=model,
            make=make,
            place="Atlanta, GA" if places else "",
            captions=captions,
            caption_template=caption_template,
        )
    )
    return exif


class PhotoPreviews(QTabWidget):
    """Render the same EXIF snapshot in each view without writing any files."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Sample photo previews")
        self.setDocumentMode(True)
        self.tabBar().setExpanding(True)
        self.tabBar().setStyleSheet("QTabBar::tab {padding: 7px 6px; font-size: 13px;}")
        for title in VIEWS:
            self.addTab(PhotoView(title), title)
        self.setMinimumWidth(max(360, self.tabBar().sizeHint().width() + 4))

    def display(self, kind, make, model, places, captions, caption_template=DEFAULT_CAPTION):
        exif = sample_photo(kind, places, caption_template, make=make, model=model, captions=captions)
        self.camera = "\n".join(filter(None, (exif.get(271), exif.get(272))))
        self.description = caption(exif)
        for index in range(self.count()):
            page = self.widget(index)
            if isinstance(page, PhotoView):
                page.set_photo(exif, self.description)


class PhotoView(QWidget):
    """A scalable crop of the relevant details pane. The map is illustrative."""

    def __init__(self, title):
        super().__init__()
        self.title = title
        self.setAccessibleName(title + " sample photo details")
        self.setMinimumHeight(320)
        self.make = self.model = self.description = self.location = self.exif_text = ""

    def set_photo(self, exif, description):
        self.make = exif.get(271, "")
        self.model = exif.get(272, "")
        self.description = description
        self.exif_text = exif.get(270, "")
        self.location = exif.get(40091, b"").decode("utf-16le").rstrip("\0")
        text = "\n".join(filter(None, (self.make, self.model, description)))
        self.setAccessibleDescription(text)
        self.setToolTip("<qt>" + escape(text).replace("\n", "<br>") + "</qt>")
        self.update()

    def preview_lines(self):
        # Leave room for the map. The tooltip and caption editor show the full text.
        lines = self.description.splitlines()
        return lines if len(lines) <= 8 else [*lines[:7], f"… {len(lines) - 7} more lines"]

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            scale = min(self.width() / 366, (self.height() - 8) / 352)
            p.translate((self.width() - 366 * scale) / 2, 8)
            p.scale(scale, scale)
            self.p = p
            self.font_name = {
                "Windows": "Segoe UI",
                "Linux": "Cantarell",
                "Command line": "Consolas",
            }.get(self.title, "SF Pro Text")
            self.ink = "#f5f5f7"
            self.muted = "#a0a0a7"
            self.clip(0, 0, 366, 352, 12)
            (self.ios, self.windows, self.mac, self.linux, self.terminal)[VIEWS.index(self.title)]()
            p.restore()
        finally:
            p.end()

    def clip(self, x, y, w, h, r):
        self.p.save()
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, w, h), r, r)
        self.p.setClipPath(path, Qt.ClipOperation.IntersectClip)

    def box(self, x, y, w, h, color, r=0):
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QColor(color))
        self.p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def text(self, x, y, width, value, size=13, color="", *, bold=False, center=False):
        font = QFont()
        font.setFamilies(
            [
                self.font_name,
                "DejaVu Sans Mono" if self.title == "Command line" else "Segoe UI",
                "Arial",
            ]
        )
        font.setPixelSize(size)
        if bold:
            font.setWeight(QFont.Weight.DemiBold)
        self.p.setFont(font)
        self.p.setPen(QColor(color or self.ink))
        alignment = Qt.AlignmentFlag.AlignVCenter | (
            Qt.AlignmentFlag.AlignHCenter if center else Qt.AlignmentFlag.AlignLeft
        )
        label = self.p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, int(width))
        self.p.drawText(QRectF(x, y, width, size + 4), alignment, label)

    def map(self, x, y, width, height, mac=False):
        p = self.p
        self.clip(x, y, width, height, 10)
        p.translate(x, y)
        self.box(0, 0, width, height, "#26343d")
        p.save()
        p.rotate(-13)
        for col in range(-4, 18):
            self.box(col * 27, -12, 1.7, height + 140, "#3f4e55")
        for row in range(16):
            self.box(-55, row * 16, width + 90, 1.6, "#3f4e55")
        for left, top in [(1, 17), (244, 81), (82, 65), (297, 145)]:
            self.box(left, top, 25, 30, "#185347", 2)
        p.restore()
        path = QPainterPath(QPointF(0, 14))
        path.cubicTo(108, 18, 130, height - 6, width, height - 11)
        for color, stroke in [("#1c2830", 7), ("#667884", 4)]:
            p.setPen(QPen(QColor(color), stroke))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        self.text(19, height - 25, 110, "DOWNTOWN", 10, "#93a9b1", bold=True)
        self.text(width - 95, 6, 90, "AUBURN AVE", 9, "#92a7b3")
        mid = width / 2
        top = (height - 38) / 2
        if mac:
            self.box(mid - 4, top + 13, 3, 16, "#eeeeef")
            self.box(mid - 10, top + 4, 15, 15, "#ef474d", 8)
        else:
            self.box(mid - 4, top + 27, 8, 8, "#f4f4f5", 4)
            self.box(mid - 15, top, 30, 31, "#f4f4f5", 6)
            self.clip(mid - 13, top + 2, 26, 27, 4)
            p.drawPixmap(QRectF(mid - 13, top + 2, 26, 27), thumbnail(), QRectF(thumbnail().rect()))
            p.restore()
        p.restore()

    def ios(self):
        self.box(0, 0, 366, 352, "#000000")
        lines = self.preview_lines()
        height = 18 + max(1, len(lines)) * 15
        self.box(8, 8, 350, height, "#1c1c1e", 13)
        for i, line in enumerate(lines or ["Add a Caption"]):
            self.text(20, 16 + 15 * i, 325, line, 13, "" if lines else "#76767c")
        y = height + 16
        self.box(8, y, 350, 141, "#1c1c1e", 13)
        self.text(20, y + 8, 270, "Thursday • Dec 24, 2026 • 16:35", 13, bold=True)
        self.text(295, y + 8, 54, "Adjust", 13, "#0a84ff")
        cloud = QPainterPath(QPointF(23, y + 38))
        cloud.cubicTo(19, y + 38, 19, y + 32, 23, y + 32)
        cloud.cubicTo(24, y + 26, 31, y + 27, 32, y + 32)
        cloud.cubicTo(37, y + 32, 37, y + 38, 33, y + 38)
        cloud.closeSubpath()
        self.p.setPen(QPen(QColor(self.muted), 1.2))
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.drawPath(cloud)
        self.text(41, y + 25, 274, "Flight", 12, self.muted)
        self.box(8, y + 48, 350, 0.7, "#39393b")
        self.text(20, y + 55, 266, self.model or self.make or "No camera information", 13, bold=True)
        self.box(296, y + 56, 49, 16, "#3a3a3c", 5)
        self.text(296, y + 57, 49, "JPEG", 10, center=True)
        self.text(20, y + 75, 300, "No lens information", 12, self.muted)
        self.text(20, y + 91, 310, "3 MP  •  2560 × 1440  •  1.7 MB", 12, self.muted)
        self.box(8, y + 111, 350, 0.7, "#39393b")
        for i in range(5):
            if i:
                self.box(8 + 70 * i, y + 119, 1, 14, "#3a3a3c")
            self.text(8 + 70 * i, y + 117, 70, "–", 13, self.muted, center=True)
        self.map(8, y + 149, 350, 195 - y)

    def windows(self):
        self.ink = "#1c1c1c"
        self.box(0, 0, 366, 352, "#f0f0f0")
        self.box(0, 0, 366, 30, "#ffffff")
        self.p.drawPixmap(9, 7, 16, 16, thumbnail())
        self.text(31, 7, 280, "Flight.jpg Properties", 12)
        self.text(336, 4, 25, "×", 16, center=True)
        self.box(8, 55, 350, 289, "#ffffff")
        for x, width, title in [
            (9, 54, "General"),
            (64, 55, "Security"),
            (120, 52, "Details"),
            (173, 105, "Previous Versions"),
        ]:
            active = title == "Details"
            self.box(x, 32 if active else 35, width, 24, "#ffffff" if active else "#e4e4e4", 2)
            self.text(x, 36, width, title, 11, center=True)
        self.box(18, 66, 330, 241, "#d4d4d4")
        self.box(19, 67, 328, 239, "#ffffff")
        self.text(27, 70, 120, "Property", 12, "#435368")
        self.box(152, 68, 1, 18, "#e0e0e0")
        self.text(160, 70, 145, "Value", 12, "#435368")
        for y, name, fields in [
            (91, "Description", [("Title", self.exif_text.replace("\n", "  ") or self.location)]),
            (
                131,
                "Camera",
                [
                    ("Camera maker", self.make),
                    ("Camera model", self.model),
                    ("F-stop", ""),
                    ("Exposure time", ""),
                ],
            ),
            (
                227,
                "GPS",
                [("Latitude", "33; 44; 56.4"), ("Longitude", "84; 23; 16.8"), ("Altitude", "3048")],
            ),
        ]:
            self.text(27, y, 118, name, 12, "#0066cc")
            start = 35 + len(name) * 6.4
            self.box(start, y + 8, 338 - start, 1, "#dedede")
            for i, (prop, value) in enumerate(fields):
                self.text(31, y + 19 + 18 * i, 119, prop, 12)
                self.text(160, y + 19 + 18 * i, 175, value, 12)
        self.text(18, 315, 325, "Remove Properties and Personal Information", 12, "#0066cc")

    def mac(self):
        self.box(0, 0, 366, 352, "#2b2b2d")
        self.box(12, 10, 12, 12, "#747478", 6)
        self.text(0, 7, 366, "Info", 13, bold=True, center=True)
        self.text(18, 32, 300, "Add a Title", 14, self.muted)
        self.text(18, 51, 325, "Flight.jpg", 12)
        self.text(18, 68, 325, "Thursday, December 24, 2026 at 4:35:46 PM", 12)
        self.box(16, 90, 334, 77, "#39393c", 7)
        self.text(
            26,
            96,
            266,
            " ".join(filter(None, (self.make, self.model))) or "No camera information",
            12,
            bold=True,
        )
        self.text(302, 96, 43, "JPEG", 11, self.muted)
        self.text(26, 112, 310, "No lens information", 12, self.muted)
        self.text(26, 128, 310, "2560 × 1440    3 MP    1.7 MB", 12)
        self.text(
            26, 145, 310, "–             –             –             –             –", 12, self.muted
        )
        lines = self.preview_lines()
        for i, line in enumerate(lines or ["Add a Caption"]):
            self.text(18, 173 + i * 14, 333, line, 12, "" if lines else self.muted)
        y = 177 + 14 * max(1, len(lines))
        self.text(18, y, 320, "Add a Keyword", 12, self.muted)
        self.map(16, y + 19, 334, 325 - y, True)

    def linux(self):
        self.box(0, 0, 366, 352, "#242424")
        self.text(0, 12, 366, "Properties", 15, bold=True, center=True)
        self.box(328, 9, 24, 24, "#383838", 12)
        self.text(328, 11, 24, "×", 16, center=True)
        for y, name, entries in [
            (48, "Image", [("Size", "2560 × 1440"), ("Format", "JPEG"), ("File Size", "1.7 MB")]),
            (
                185,
                "Image Metadata",
                [
                    ("Date Taken", "Dec 24, 2026, 16:35"),
                    ("Camera Make", self.make or "—"),
                    ("Camera Model", self.model or "—"),
                    ("Location", self.location or "33.749° N, 84.388° W"),
                ],
            ),
        ]:
            self.text(18, y, 320, name, 13, bold=True)
            self.box(16, y + 24, 334, 31 * len(entries), "#393939", 11)
            for i, (label, value) in enumerate(entries):
                pos = y + 24 + i * 31
                if i:
                    self.box(16, pos, 334, 1, "#494949")
                self.text(29, pos + 7, 116, label, 13, self.muted)
                self.text(147, pos + 7, 190, value, 13)

    def terminal(self):
        self.box(0, 0, 366, 352, "#0c0c0c")
        self.box(0, 0, 366, 32, "#252526")
        self.box(7, 5, 153, 30, "#0c0c0c", 5)
        self.text(17, 11, 120, ">_  PowerShell", 12)
        for x, control in [(141, "×"), (169, "+"), (197, "⌄"), (264, "−"), (301, "□"), (338, "×")]:
            self.text(x, 9, 20, control, 14, center=True)
        self.text(13, 41, 340, "PS C:\\> exiftool -s Flight.jpg", 13, "#ffdc81")
        fields = [
            ("FileName", "Flight.jpg"),
            ("FileType", "JPEG"),
            ("Make", self.make),
            ("Model", self.model),
            ("ImageWidth", "2560"),
            ("ImageHeight", "1440"),
            ("GPSLatitude", "33 deg 44' 56.40\" N"),
            ("GPSLongitude", "84 deg 23' 16.80\" W"),
            ("GPSAltitude", "3048 m Above Sea Level"),
        ]
        y = 63
        for key, value in fields:
            if value:
                self.text(13, y, 344, f"{key:<14}: {value}", 12, "#dedede")
                y += 17
        if self.description:
            self.text(13, y, 344, "PS C:\\> exiftool -b -Description Flight.jpg", 12, "#ffdc81")
            for line in self.preview_lines():
                y += 14
                self.text(26, y, 327, line, 12, "#c6d7ee")
