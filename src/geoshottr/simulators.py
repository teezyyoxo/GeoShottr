"""Simulator editions are distinct even when they share a telemetry provider."""

import sys
from pathlib import Path

import psutil

TITLES = {
    "msfs2020": "Microsoft Flight Simulator 2020",
    "msfs2024": "Microsoft Flight Simulator 2024",
    "xp11": "X-Plane 11",
    "xp12": "X-Plane 12",
}
SHORT = {
    "msfs2020": "MSFS 2020",
    "msfs2024": "MSFS 2024",
    "xp11": "X-Plane 11",
    "xp12": "X-Plane 12",
}
FAMILIES = {"msfs": "Microsoft Flight Simulator", "xp": "X-Plane"}
MSFS_PROCESSES = {"flightsimulator.exe": "msfs2020", "flightsimulator2024.exe": "msfs2024"}


def supported():
    return [kind for kind in TITLES if sys.platform == "win32" or kind.startswith("xp")]


def matches(selector, kind):
    return (
        selector == "auto" or selector == kind or (selector in FAMILIES and kind.startswith(selector))
    )


def running_msfs():
    """SimConnect can't select a local edition when both are running."""
    active = {
        MSFS_PROCESSES[name]
        for p in psutil.process_iter(["name"], ad_value="")
        if (name := (p.info["name"] or "").lower()) in MSFS_PROCESSES
    }
    return next(iter(active)) if len(active) == 1 else ""


def xp_edition(cfg, root):
    root = Path(root).resolve()
    for kind, saved in cfg.roots.items():
        if kind.startswith("xp") and root == Path(saved).resolve():
            return kind if cfg.allows(kind) else ""
    if any(k.startswith("xp") for k in cfg.roots):
        return ""
    for kind in ("xp11", "xp12"):
        if SHORT[kind].casefold() in root.name.casefold():
            return kind if cfg.allows(kind) else ""
    return "xp" if cfg.allows("xp11") and cfg.allows("xp12") else ""


def running_xp(cfg):
    # Prefer the running executable and the installation selected in setup.
    roots = set()
    for p in psutil.process_iter(["name"], ad_value=""):
        if (p.info["name"] or "").lower() not in {"x-plane", "x-plane.exe", "x-plane-x86_64"}:
            continue
        try:
            exe = Path(p.exe())
        except (psutil.Error, OSError):
            continue
        roots.add(next((a.parent for a in exe.parents if a.suffix == ".app"), exe.parent))
    # Older profiles can receive RREF without a registered installation.
    if not roots and not cfg.roots and cfg.allows("xp11") and cfg.allows("xp12"):
        return "xp"
    return xp_edition(cfg, next(iter(roots))) if len(roots) == 1 else ""
