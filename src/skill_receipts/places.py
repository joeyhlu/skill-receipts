"""Where things live, both in a source checkout and in the packaged Windows app."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGED = bool(getattr(sys, "frozen", False))
CHECKOUT = Path(__file__).resolve().parents[2]


def home() -> Path:
    """The app's own folder in the user's profile."""
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "Skill Receipts"


def shipped_site() -> Path:
    """The site as it came with the program."""
    return (Path(sys._MEIPASS) if PACKAGED else CHECKOUT) / "site"


def renewed_site() -> Path:
    """Catalog files fetched or built later. They cover the shipped ones."""
    return home() / "site" if PACKAGED else CHECKOUT / "site"


def crawl_store() -> Path:
    return home() / "scan" / "crawl.sqlite" if PACKAGED else CHECKOUT / ".cache" / "crawl.sqlite"
