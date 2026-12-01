"""Runtime resource path helpers compatible with both source runs and PyInstaller frozen builds."""

from __future__ import annotations

import sys
from pathlib import Path


def get_bundle_root() -> Path:
    """Return the root directory containing bundled package data."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def get_web_root() -> Path:
    """Locate the web/ static directory (dashboard + phone client)."""
    candidates = [
        get_bundle_root() / "roomstage" / "web",
        Path(__file__).resolve().parent / "web",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def get_icon_path() -> Path:
    """Locate the application Swiss icon (.ico)."""
    candidates = [
        get_bundle_root() / "assets" / "icon.ico",
        Path(__file__).resolve().parent.parent / "assets" / "icon.ico",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]
