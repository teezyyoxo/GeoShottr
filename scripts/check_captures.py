"""Regression test on private captures. No files created alongside the originals."""

import argparse
import hashlib
import shutil
import statistics
import tempfile
import time
from pathlib import Path

from PIL import Image

from geoshottr.domain import Fix
from geoshottr.export import export


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def compare(root):
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for jpeg in sorted((root / "Geotagged").glob("Microsoft Flight Simulator*.jpg")):
            png = root / (jpeg.stem + ".png")
            if not png.exists():
                continue
            hashes = [digest(p) for p in (png, jpeg)]
            with Image.open(jpeg) as image:
                gps = image.getexif().get_ifd(34853)

            def decimal(tag, gps=gps):
                a, b, c = map(float, gps[tag])
                return (a + b / 60 + c / 3600) * (-1 if gps[tag - 1] in ("S", "W") else 1)

            fix = Fix("msfs", decimal(2), decimal(4), float(gps[6]) * 0.3048)
            source = work / "test.png"
            shutil.copyfile(png, source)
            start = time.perf_counter()
            [target] = export(source, fix)
            results.append(time.perf_counter() - start)
            with Image.open(source) as a, Image.open(target) as b:
                assert a.mode == b.mode and a.size == b.size and a.tobytes() == b.tobytes()
            content = target.read_bytes()
            offset = content.index(b"eXIf") - 4
            size = int.from_bytes(content[offset : offset + 4], "big")
            assert (
                hashlib.sha256(content[:offset] + content[offset + size + 12 :]).digest() == hashes[0]
            )
            assert [digest(p) for p in (png, jpeg)] == hashes
            target.unlink()
        if not results:
            raise ValueError("No matched captures")
        print(f"{len(results)} lossless copies passed GPS, pixel, chunk and original hash checks")
        print(
            f"Writer p50 {statistics.median(results) * 1000:.1f} ms, p95 {sorted(results)[int(len(results) * 0.95)] * 1000:.1f} ms"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    compare(parser.parse_args().root)
