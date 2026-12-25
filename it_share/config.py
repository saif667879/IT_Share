"""Configuration, brand constants, and PyInstaller-safe resource paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "IT Share"
APP_VERSION = "1.0.0"
COPYRIGHT_TEXT = "© 2026 Shahrazad. All rights reserved."

# Signature brand palette
COLOR_PRIMARY = "#00BFA5"
COLOR_PRIMARY_HOVER = "#1EC9B4"
COLOR_LIGHT_BG = "#F5F7FA"
COLOR_LIGHT_CARD = "#FFFFFF"
COLOR_DARK_BG = "#0D1117"
COLOR_DARK_CARD = "#161B22"

# Transfer & server defaults
DEFAULT_PORT = 8765
PORT_SEARCH_RANGE = 25
CHUNK_SIZE = 1024 * 1024  # 1 MiB chunks for streaming I/O


def get_bundle_root() -> Path:
    """Return the package root directory, supporting both source and PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "it_share"
    return Path(__file__).resolve().parent


def get_assets_dir() -> Path:
    return get_bundle_root() / "assets"


def get_web_dir() -> Path:
    return get_bundle_root() / "web"


def get_default_download_dir() -> Path:
    """Return the default destination folder (Downloads/IT_Share)."""
    home = Path.home()
    downloads = home / "Downloads"
    if os.name == "nt":
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            downloads = Path(userprofile) / "Downloads"
    target = downloads / "IT_Share"
    target.mkdir(parents=True, exist_ok=True)
    return target
