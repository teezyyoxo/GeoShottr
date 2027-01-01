"""Direct MSFS captures with Windows HDR enabled."""

import ctypes as c
import struct
import sys
import zlib

from PIL import Image

SIGNATURE = b"\x89PNG\r\n\x1a\n"
PQ = bytes((9, 16, 0, 1))  # BT.2020 primaries, ST 2084, RGB, full range


def write_png(path, api, address, width, height):
    """Stream native FP16 pixels to a 16-bit HDR PNG with bounded scratch space."""
    if not address or width <= 0 or height <= 0:
        raise ValueError("No HDR frame received")
    batch = min(height, 64)
    stride = 1 + 6 * width
    buf = c.create_string_buffer(batch * stride)
    compressor = zlib.compressobj(2)
    with path.open("wb") as out:

        def chunk(kind, data):
            out.write(struct.pack(">I", len(data)))
            out.write(kind)
            out.write(data)
            out.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(kind))))

        out.write(SIGNATURE)
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 16, 2, 0, 0, 0))
        chunk(b"cICP", PQ)
        for y in range(0, height, batch):
            count = min(batch, height - y)
            if not api.gs_hdr_rows(address + y * width * 8, buf, width, count):
                raise ValueError("Invalid HDR frame. Try a PNG from a monitored folder.")
            data = compressor.compress(memoryview(buf)[: count * stride])
            if data:
                chunk(b"IDAT", data)
        chunk(b"IDAT", compressor.flush())
        chunk(b"IEND", b"")


def is_pq(path):
    """Recognize the cICP header written directly after IHDR by our capture path."""
    if sys.platform != "win32" or path.suffix.lower() != ".png":
        return False
    with path.open("rb") as f:
        header = f.read(45)
    return (
        header.startswith(SIGNATURE)
        and header[24:26] == b"\x10\x02"
        and header[33:45] == struct.pack(">I", 4) + b"cICP" + PQ
    )


def tone_map(path, bounds=None):
    """Decode PQ at 16 bits before mapping to SDR, including for the JPEG companion."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImageReader

    reader = QImageReader(str(path))
    size = reader.size()
    if bounds and size.isValid() and (size.width() > bounds.width() or size.height() > bounds.height()):
        reader.setScaledSize(size.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio))
    return mapped_image(reader.read())


def mapped_image(source):
    from PySide6.QtGui import QImage

    from .windows import bridge

    if source.format() not in (QImage.Format.Format_RGBX64, QImage.Format.Format_RGBA64):
        source = source.convertToFormat(QImage.Format.Format_RGBA64)
    dest = QImage(source.size(), QImage.Format.Format_RGBX8888)
    if source.isNull() or dest.isNull():
        raise ValueError("Could not read the HDR image for SDR conversion")
    bridge().gs_hdr_sdr(
        c.addressof(c.c_char.from_buffer(source.bits())),
        c.addressof(c.c_char.from_buffer(dest.bits())),
        source.width() * source.height(),
    )
    return dest


def viewer_images(source):
    """Decode once. Keep a mapped fallback for SDR screens and an FP16 HDR surface."""
    from PySide6.QtGui import QColorSpace, QImage

    from .windows import bridge

    if source.format() not in (QImage.Format.Format_RGBX64, QImage.Format.Format_RGBA64):
        raise ValueError("Expected 16-bit HDR pixels")
    fallback = mapped_image(source)
    bridge().gs_hdr_linear(
        c.addressof(c.c_char.from_buffer(source.bits())), source.width() * source.height()
    )
    if not source.reinterpretAsFormat(QImage.Format.Format_RGBA16FPx4):
        raise ValueError("Could not prepare the HDR display surface")
    source.setColorSpace(QColorSpace.NamedColorSpace.SRgbLinear)
    return fallback, source


def jpeg_image(path):
    image = tone_map(path)
    return Image.frombytes("RGB", (image.width(), image.height()), image.constBits(), "raw", "RGBX")
