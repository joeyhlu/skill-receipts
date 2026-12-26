"""Where things live, both in a source checkout and in the packaged Windows app."""

from __future__ import annotations

import os
import shutil
import sys
import time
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


def replace_folder(target: Path, fresh: Path, patience: float = 10) -> None:
    """Put a finished folder in the place of an older one, which stays whole if that fails.

    Windows does not move a folder while a file in it is open, because the page is loading
    or a virus scanner is busy. That passes, so every step is tried for ``patience`` seconds.
    """
    old = target.with_name(target.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if target.exists():
        _move(target, old, patience)
    try:
        _move(fresh, target, patience)
    except OSError:
        if old.exists():
            _move(old, target, patience)
        raise
    shutil.rmtree(old, ignore_errors=True)


def _move(folder: Path, to: Path, patience: float) -> None:
    end = time.monotonic() + patience
    while True:
        try:
            folder.rename(to)
            return
        except OSError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.05)
