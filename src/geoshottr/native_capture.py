"""File handoff for the two native Microsoft Flight Simulator 2024 capture paths."""

import os
import tempfile
import time
from pathlib import Path

import platformdirs
from PIL import Image

from .config import NATIVE_SIZES, native_inbox, suggested_output
from .diagnostics import log
from .engine import Job, identity


def bmp_roots():
    # The SDK says My Documents\Pictures. Modern Windows redirects Pictures
    # independently, including on systems with OneDrive folder redirection.
    paths = (
        Path(platformdirs.user_pictures_dir()),
        Path(platformdirs.user_documents_dir()) / "Pictures",
    )
    return tuple(dict.fromkeys(p.resolve() for p in paths if p.is_dir()))


def candidates(roots, suffix):
    found = set()
    for root in roots:
        with os.scandir(root) as entries:
            for item in entries:
                if item.name.lower().endswith(suffix) and item.is_file(follow_symlinks=False):
                    found.add(Path(item.path))
    return found


def wait_for_file(engine, session, roots, suffix, before, started, seconds):
    """Accept one new, fully written file. Never claim a pre-existing name."""
    until = time.monotonic() + seconds
    seen = set()
    previous = None
    while not engine.stop.wait(0.2):
        if engine.paused or engine.positions.sessions.get("msfs", 0) != session:
            raise ValueError("Native capture canceled. The flight changed or monitoring paused.")
        if time.monotonic() >= until:
            if suffix == ".bmp":
                raise ValueError("No native BMP arrived. Try DevMode PNG or Window in Experimental.")
            raise ValueError("No DevMode PNG arrived. Prepare another shot and save with a new name.")
        seen.update(candidates(roots, suffix) - before)
        if not seen:
            continue
        if len(seen) != 1:
            raise ValueError("Multiple native screenshots arrived. Originals kept. Try one at a time.")
        path = next(iter(seen))
        try:
            stat = path.stat()
            if (
                path.is_symlink()
                or not path.is_file()
                or getattr(stat, "st_birthtime", stat.st_mtime) < started - 0.05
            ):
                raise ValueError("Native screenshot could not be matched to the request.")
            current = identity(path)
            if current[1] and current == previous:
                with Image.open(path, formats=[suffix[1:].upper()]) as image:
                    return path, image.size, stat
            previous = current
        except OSError:
            # The simulator may still hold the file exclusively.
            continue
    raise ValueError("Native capture canceled.")


def prepare_native(engine, session, trigger):
    cfg = engine.config
    devmode = cfg.msfs2024_capture == "devmode"
    if devmode:
        root = native_inbox(cfg.native_folder)
        root.mkdir(exist_ok=True, parents=True)
        roots = (root,)
        suffix = ".png"
    else:
        roots = bmp_roots()
        if not roots:
            raise ValueError("No Windows Pictures folder found. Try DevMode PNG.")
        suffix = ".bmp"
    before = candidates(roots, suffix)
    if devmode:
        started = time.time()
        size = cfg.native_size.upper() if cfg.native_size != "original" else "Original"
        status = f"Save one {size} PNG via DevMode → Tools → Screenshot in {roots[0].name} (90 s)."
        fix = None
    else:
        fix, started = trigger(session)
        status = "Waiting for the native MSFS 2024 BMP…"
    log.info("provider=msfs2024 stage=native method=%s", cfg.msfs2024_capture)
    engine.last["msfs"] = status
    engine.emit("native", status)
    path, size_px, stat = wait_for_file(
        engine, session, roots, suffix, before, started, 90 if devmode else 12
    )
    log.info("provider=msfs2024 stage=native received=%dx%d", *size_px)
    if devmode:
        expected = NATIVE_SIZES[cfg.native_size]
        if expected and size_px != expected:
            raise ValueError(
                f"Expected {expected[0]} × {expected[1]}, received {size_px[0]} × {size_px[1]}. "
                "Original kept. Check the DevMode size."
            )
        # A user can spend a minute composing the shot after arming. Use the
        # first file timestamp, never the aircraft position at the initial click.
        created = getattr(stat, "st_birthtime", stat.st_mtime)
        at = time.monotonic() - (time.time() - created)
        fix = engine.positions.nearest("msfs2024", at)
    if not fix or fix.edition != "msfs2024":
        raise ValueError("No fresh MSFS 2024 position for the native screenshot. Original kept.")
    dest = cfg.dest or str(suggested_output())
    if devmode:
        return Job(path, fix, next(engine.seq), dest)
    # Convert the SDK bitmap losslessly. Only this private intermediate can
    # be removed by Job.cleanup(), never the simulator's original.
    work = Path(tempfile.mkdtemp(prefix="geoshottr-"))
    job = Job(work / (path.stem + ".png"), fix, next(engine.seq), dest, True)
    try:
        with Image.open(path, formats=["BMP"]) as bitmap:
            bitmap.convert("RGB").save(job.path, compress_level=2)
        return job
    except Exception:
        job.cleanup()
        raise
