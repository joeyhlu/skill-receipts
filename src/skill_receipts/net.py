"""Polite HTTP for web pages, and a rate-limit-aware GitHub client.

Two rules hold everywhere in this project:

* Web pages are fetched only if the site's robots.txt allows it, one at a time per
  host, with a pause in between.
* GitHub is read through its API, never by scraping github.com.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import shutil
import subprocess
import time
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp

from .robots import Robots

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; SkillCatalogBot/1.0)"
ROBOTS_AGENT = "SkillCatalogBot"
API = "https://api.github.com"
RETRY_STATUS = {429, 500, 502, 503, 504}


class NotAllowed(RuntimeError):
    """The site's robots.txt disallows this URL."""


class BudgetSpent(RuntimeError):
    """The run has used the number of GitHub calls it was allowed."""


class Refused(RuntimeError):
    """GitHub did not answer, however often it was asked."""


class Web:
    """Fetches public web pages, one at a time per host."""

    def __init__(self, session: aiohttp.ClientSession, pause: float = 1.0):
        self._session = session
        self._pause = pause
        self._robots: dict[str, Robots] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def _robots_for(self, origin: str) -> Robots:
        if origin not in self._robots:
            async with self._session.get(f"{origin}/robots.txt") as res:
                if res.status in (401, 403) or res.status >= 500:
                    text = "User-agent: *\nDisallow: /"
                else:
                    text = await res.text() if res.status == 200 else ""
            self._robots[origin] = Robots(text, ROBOTS_AGENT)
        return self._robots[origin]

    async def get(self, url: str, *, tries: int = 4) -> str:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        lock = self._locks.setdefault(parts.netloc, asyncio.Lock())
        async with lock:
            robots = await self._robots_for(origin)
            if not robots.allows(url):
                raise NotAllowed(url)
            for attempt in range(tries):
                async with self._session.get(url) as res:
                    if res.status == 200:
                        text = await res.text()
                        await asyncio.sleep(self._pause)
                        return text
                    if res.status not in RETRY_STATUS or attempt == tries - 1:
                        res.raise_for_status()
                        raise RuntimeError(f"{url} answered {res.status}")
                    wait = _retry_after(res.headers) or 2 ** (attempt + 1)
                await asyncio.sleep(wait)
        raise AssertionError("unreachable")


def _retry_after(headers) -> float | None:
    value = headers.get("Retry-After")
    return float(value) if value and value.isdigit() else None


def find_token() -> str | None:
    """A GitHub token from the environment, or from the GitHub CLI if it is signed in."""
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    if shutil.which("gh"):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, creationflags=flags
        )
        return out.stdout.strip() or None
    return None


class GitHub:
    """REST, GraphQL and search calls that wait for GitHub's rate limits.

    ``budget`` caps the REST calls of one run. Scheduled runs need it: the token
    GitHub Actions provides allows 1,000 calls an hour.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str | None,
        *,
        budget: int | None = None,
        parallel: int = 5,
    ):
        self._session = session
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        self.authenticated = bool(token)
        self.budget = budget
        self.calls = 0
        self._gate = asyncio.Semaphore(parallel)
        self._graph_gate = asyncio.Semaphore(4)
        self._search_lock = asyncio.Lock()
        self._search_ready_at = 0.0
        self._resume_at = 0.0

    async def rest(self, path: str, params: dict[str, Any] | None = None, *, tries: int = 6) -> Any:
        """GET a REST path. Returns None for 404, 409 (empty repo) and 451 (blocked)."""
        if self.budget is not None and self.calls >= self.budget:
            raise BudgetSpent(f"used all {self.budget} GitHub calls for this run")
        self.calls += 1
        async with self._gate:
            for attempt in range(tries):
                await self._pause_if_limited()
                try:
                    async with self._session.get(
                        API + path, params=params, headers=self._headers
                    ) as res:
                        if res.status == 200:
                            return await res.json()
                        if res.status in (404, 409, 451):
                            return None
                        if res.status in (403, 429):
                            self._note_limit(res.headers)
                        elif res.status not in RETRY_STATUS:
                            res.raise_for_status()
                except (aiohttp.ClientConnectionError, asyncio.TimeoutError):
                    pass
                await asyncio.sleep(1 + attempt * 2)
        raise Refused(f"GitHub kept refusing {path}")

    async def file_json(self, repo: str, path: str, *, ref: str = "HEAD") -> Any:
        """Parse a JSON file from a repository, or None if the file is gone."""
        found = await self.rest(f"/repos/{repo}/contents/{quote(path)}", {"ref": ref})
        if not found:
            return None
        blob = await self.rest(f"/repos/{repo}/git/blobs/{found['sha']}")
        return json.loads(base64.b64decode(blob["content"]))

    async def graphql(self, query: str, *, tries: int = 5) -> dict[str, Any]:
        """POST a GraphQL query. Missing repos and blobs come back as null, not as errors."""
        async with self._graph_gate:
            for attempt in range(tries):
                await self._pause_if_limited()
                try:
                    async with self._session.post(
                        f"{API}/graphql", data=json.dumps({"query": query}), headers=self._headers
                    ) as res:
                        if res.status == 200:
                            body = await res.json()
                            if body.get("data") is not None:
                                return body["data"]
                        elif res.status in (403, 429):
                            self._note_limit(res.headers)
                except (aiohttp.ClientConnectionError, asyncio.TimeoutError, json.JSONDecodeError):
                    pass
                await asyncio.sleep(2 + attempt * 3)
        return {}

    async def search(self, kind: str, query: str, *, pages: int = 1, **params: Any) -> tuple[int, list]:
        """Run a search and return (total matches, items). ``kind`` is code or repositories."""
        spacing = 6.5 if kind == "code" else 2.2
        total, items = 0, []
        for page in range(1, pages + 1):
            async with self._search_lock:
                await asyncio.sleep(max(0.0, self._search_ready_at - time.monotonic()))
                self._search_ready_at = time.monotonic() + spacing
                body = await self.rest(
                    f"/search/{kind}", {"q": query, "per_page": 100, "page": page, **params}
                )
            if not body:
                break
            total = body["total_count"]
            items += body["items"]
            if len(body["items"]) < 100:
                break
        return total, items

    async def _pause_if_limited(self) -> None:
        wait = self._resume_at - time.time()
        if wait > 0:
            await asyncio.sleep(wait)

    def _note_limit(self, headers) -> None:
        retry = _retry_after(headers)
        if retry is None and headers.get("X-RateLimit-Remaining") == "0":
            retry = float(headers.get("X-RateLimit-Reset", "0")) - time.time() + 2
        resume = time.time() + max(retry or 30.0, 1.0)
        if resume > self._resume_at + 5:
            log.info(
                "GitHub asked for a pause (%s limit). Continuing at %s.",
                headers.get("X-RateLimit-Resource", "unnamed"),
                time.strftime("%H:%M:%S", time.localtime(resume)),
            )
        self._resume_at = max(self._resume_at, resume)


def open_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(
        headers={"User-Agent": USER_AGENT},
        timeout=aiohttp.ClientTimeout(total=90, connect=20),
    )
