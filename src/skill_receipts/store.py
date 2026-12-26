"""The crawl's memory: a SQLite file that makes every later run incremental.

File contents are keyed by their git blob hash, so a file is downloaded once and
never again until it changes.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (key TEXT PRIMARY KEY, body TEXT NOT NULL, fetched REAL NOT NULL);
CREATE TABLE IF NOT EXISTS repos (
    name TEXT PRIMARY KEY, meta TEXT, meta_at REAL, head TEXT, tree TEXT, tree_at REAL
);
CREATE TABLE IF NOT EXISTS blobs (sha TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vectors (key BLOB PRIMARY KEY, body BLOB NOT NULL);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        # Every write commits at once: a scan can pause for an hour at a rate limit, and
        # an open transaction would lock out the app and any other command meanwhile.
        self._db = sqlite3.connect(path, timeout=60, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self._db.close()

    # Whole-source snapshots: marketplaces, leaderboards, search results.

    def put_source(self, key: str, body: Any) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO sources VALUES (?, ?, ?)",
            (key, json.dumps(body, ensure_ascii=False), time.time()),
        )

    def source(self, key: str, default: Any = None) -> Any:
        row = self._db.execute("SELECT body FROM sources WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def sources(self, kind: str) -> list[Any]:
        """The bodies of all sources whose key starts with ``kind`` and a colon."""
        rows = self._db.execute("SELECT body FROM sources WHERE key GLOB ? ORDER BY key", (f"{kind}:*",))
        return [json.loads(body) for (body,) in rows]

    def source_age(self, key: str) -> float:
        """Seconds since this source was fetched, or infinity if it never was."""
        row = self._db.execute("SELECT fetched FROM sources WHERE key = ?", (key,)).fetchone()
        return time.time() - row[0] if row else float("inf")

    # Repositories.

    def put_meta(self, name: str, meta: dict | None) -> None:
        self._db.execute(
            "INSERT INTO repos (name, meta, meta_at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET meta = excluded.meta, meta_at = excluded.meta_at",
            (name.lower(), json.dumps(meta) if meta else None, time.time()),
        )

    def put_tree(self, name: str, head: str, tree: list) -> None:
        self._db.execute(
            "UPDATE repos SET head = ?, tree = ?, tree_at = ? WHERE name = ?",
            (head, json.dumps(tree), time.time(), name.lower()),
        )

    def repo(self, name: str) -> dict | None:
        row = self._db.execute(
            "SELECT name, meta, meta_at, head, tree, tree_at FROM repos WHERE name = ?",
            (name.lower(),),
        ).fetchone()
        if not row:
            return None
        return {
            "name": row[0],
            "meta": json.loads(row[1]) if row[1] else None,
            "meta_at": row[2] or 0.0,
            "head": row[3],
            "tree": json.loads(row[4]) if row[4] else None,
            "tree_at": row[5] or 0.0,
        }

    def repo_names(self) -> list[str]:
        return [r[0] for r in self._db.execute("SELECT name FROM repos WHERE tree IS NOT NULL")]

    # File contents.

    def put_blobs(self, rows: Iterable[tuple[str, str]]) -> None:
        self._db.execute("BEGIN IMMEDIATE")
        self._db.executemany("INSERT OR IGNORE INTO blobs VALUES (?, ?)", rows)
        self._db.execute("COMMIT")

    def blob(self, sha: str) -> str | None:
        row = self._db.execute("SELECT body FROM blobs WHERE sha = ?", (sha,)).fetchone()
        return row[0] if row else None

    def missing_blobs(self, shas: Iterable[str]) -> set[str]:
        have = {r[0] for r in self._db.execute("SELECT sha FROM blobs")}
        return {s for s in shas if s not in have}

    # What the language model made of each skill's text.

    def vectors(self) -> dict[bytes, bytes]:
        return dict(self._db.execute("SELECT key, body FROM vectors"))

    def put_vectors(self, rows: Iterable[tuple[bytes, bytes]]) -> None:
        self._db.execute("BEGIN IMMEDIATE")
        self._db.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?)", rows)
        self._db.execute("COMMIT")

    def keep_vectors(self, keys: set[bytes]) -> None:
        """Drops the vectors of texts that no longer exist."""
        old = [(row[0],) for row in self._db.execute("SELECT key FROM vectors") if row[0] not in keys]
        self._db.execute("BEGIN IMMEDIATE")
        self._db.executemany("DELETE FROM vectors WHERE key = ?", old)
        self._db.execute("COMMIT")
