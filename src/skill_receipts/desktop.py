"""The Windows app: the site in its own window, with a catalog it can renew by itself."""

from __future__ import annotations

import asyncio
import ctypes
import io
import json
import logging
import re
import shutil
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .places import crawl_store, home, renewed_site, replace_folder, shipped_site
from .server import make_server

log = logging.getLogger(__name__)

SITE = "https://joeyhlu.github.io/skill-receipts/"
ZIP_LIMIT = 80_000_000
UNPACKED_LIMIT = 300_000_000
EXPECTED = re.compile(r"(skills/\d{1,3}\.json|[a-z]+\.(json|bin))\Z")
WEBVIEW2 = "https://developer.microsoft.com/microsoft-edge/webview2/"


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def drop_outdated(renewed: Path, shipped: Path) -> None:
    """After an app update the shipped catalog can be newer than one fetched earlier."""
    mine, theirs = read_json(renewed / "version.json"), read_json(shipped / "version.json")
    if mine and theirs and (mine["format"] != theirs["format"] or mine["built"] < theirs["built"]):
        shutil.rmtree(renewed, ignore_errors=True)


def unpack(data: bytes, target: Path) -> None:
    """Replace ``target`` with the catalog in a zip file, taking only the files expected in it."""
    fresh = target.with_name(target.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    (fresh / "skills").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > UNPACKED_LIMIT:
            raise ValueError("The catalog is larger than expected.")
        for info in archive.infolist():
            if EXPECTED.match(info.filename):
                (fresh / info.filename).write_bytes(archive.read(info))
    if not read_json(fresh / "version.json") or not (fresh / "catalog.json").exists():
        shutil.rmtree(fresh, ignore_errors=True)
        raise ValueError("The download was not a complete catalog.")
    replace_folder(target, fresh)


class Api:
    """What the page may ask the app to do. Its methods appear as window.pywebview.api."""

    def __init__(self, renewed: Path, shipped: Path):
        self._renewed = renewed
        self._shipped = shipped
        self._lock = threading.Lock()
        self._state = {"job": None, "line": "", "done": 0, "total": 0, "error": None, "finished": None}

    def status(self) -> dict:
        state = self._state  # Read before the catalog, which is in place once a job has ended.
        current = read_json(self._renewed / "version.json") or read_json(self._shipped / "version.json") or {}
        return {**state, "built": current.get("built"), "listed": current.get("listed")}

    def update(self) -> None:
        """Fetch the newest catalog from the website."""
        self._start("update", self._update)

    def scan(self) -> None:
        """Run the scraper on this computer and build a catalog from what it finds."""
        self._start("scan", self._scan)

    def _start(self, job: str, work) -> None:
        with self._lock:
            if self._state["job"]:
                return
            self._state = {"job": job, "line": "Starting", "done": 0, "total": 0, "error": None, "finished": None}
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work) -> None:
        error = finished = None
        try:
            finished = work()
        except (OSError, ValueError, RuntimeError) as problem:
            log.exception("job failed")
            error = str(problem)
        except Exception:  # Whatever happens, the page must learn that the job has ended.
            log.exception("job failed")
            error = "Something went wrong. Details are in app.log."
        self._state = {"job": None, "line": "", "done": 0, "total": 0, "error": error, "finished": finished}

    def _progress(self, line: str, done: int = 0, total: int = 0) -> None:
        self._state = {**self._state, "line": line, "done": done, "total": total}

    def _update(self) -> str:
        self._progress("Looking for a newer catalog")
        newest = json.loads(_download(SITE + "data/version.json", 100_000))
        current = self.status()
        if newest["format"] != read_json(self._shipped / "version.json")["format"]:
            raise ValueError("The newest catalog needs a newer version of this app.")
        if current["built"] and newest["built"] <= current["built"]:
            return "current"
        self._progress("Downloading the catalog")
        unpack(_download(SITE + "data.zip", ZIP_LIMIT, self._progress), self._renewed)
        return "renewed"

    def _scan(self) -> str:
        from .build import build
        from .crawl import crawl
        from .store import Store

        store = Store(crawl_store())
        try:
            known = read_json(self._shipped / "repositories.json") or []
            asyncio.run(crawl(store, known=known, progress=self._progress))
            self._progress("Comparing copies and reading test results")
            build(store, self._renewed, self._progress)
        finally:
            store.close()
        return "renewed"


def _download(url: str, limit: int, progress=None) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "SkillReceiptsApp", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        total = int(answer.headers.get("Content-Length") or 0)
        parts, size = [], 0
        while part := answer.read(1 << 16):
            size += len(part)
            if size > limit:
                raise ValueError("The download is larger than expected.")
            parts.append(part)
            if progress:
                progress("Downloading the catalog", size, total)
    return b"".join(parts)


def run() -> None:
    import webview

    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=folder / "app.log", filemode="w", level=logging.INFO, format="%(asctime)s %(message)s", force=True)
    shipped = shipped_site()
    renewed = renewed_site()
    if renewed != shipped:
        drop_outdated(renewed / "data", shipped / "data")
    server = make_server([renewed, shipped])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.create_window(
        "Skill Receipts",
        f"http://127.0.0.1:{server.server_address[1]}/",
        js_api=Api(renewed / "data", shipped / "data"),
        width=1360,
        height=880,
        min_size=(420, 560),
        background_color="#dfe5ee",
    )
    try:
        webview.start(gui="edgechromium" if sys.platform == "win32" else None, private_mode=True)
    except Exception:
        log.exception("could not open the window")
        if sys.platform != "win32":
            raise
        text = f"Skill Receipts could not open its window. It needs Microsoft Edge WebView2, which you can get from\n{WEBVIEW2}"
        ctypes.windll.user32.MessageBoxW(None, text, "Skill Receipts", 0x10)
    finally:
        server.shutdown()
