"""Compile original vector artwork into native platform icon containers."""

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
root = Path("images")
svg = QSvgRenderer(str(root / "mark.svg"))
sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512, 1024]
icons = []
for size in sizes:
    surface = QImage(size, size, QImage.Format.Format_ARGB32)
    surface.fill(Qt.GlobalColor.transparent)
    painter = QPainter(surface)
    svg.render(painter)
    painter.end()
    name = root / f"app-{size}.png"
    surface.save(str(name))
    with Image.open(name) as im:
        icons.append(im.copy())
    if size not in (32, 256, 512):
        name.unlink()
icons[-1].save(
    root / "GeoShottr-2.ico", sizes=[(s, s) for s in sizes if s <= 256], append_images=icons[:-1]
)
icons[-1].save(root / "GeoShottr.icns", append_images=icons[:-1])
