"""Past versions of popular skills, read from their git history.

Skills get rewritten, and the old text lives on in other people's repositories. Knowing
the past versions makes it possible to recognise those copies, and to tell which version
an independent benchmark tested.
"""

from __future__ import annotations

import asyncio
import json

from ..net import GitHub


async def fetch(github: GitHub, places: list[tuple[str, str]]) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """For each (repository, path): its versions, newest first, and the texts by hash."""
    versions: dict[str, list[dict]] = {}
    texts: dict[str, str] = {}

    async def one(repo: str, path: str) -> None:
        commits = await github.rest(f"/repos/{repo}/commits", {"path": path, "per_page": "60"})
        if not commits:
            return
        owner, name = repo.split("/")
        parts = " ".join(
            f"c{n}: object(expression: {json.dumps(c['sha'] + ':' + path)}) {{ ... on Blob {{ oid text }} }}"
            for n, c in enumerate(commits)
        )
        data = await github.graphql(
            f"query {{ repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ {parts} }} }}"
        )
        found = (data or {}).get("repository") or {}
        rows = []
        for n, commit in enumerate(commits):
            blob = found.get(f"c{n}")
            if blob and blob.get("text"):
                texts[blob["oid"]] = blob["text"]
                rows.append({"sha": blob["oid"], "commit": commit["sha"], "date": commit["commit"]["committer"]["date"][:10]})
        if rows:
            versions[key(repo, path)] = rows

    await asyncio.gather(*(one(*place) for place in places))
    return versions, texts


def key(repo: str, path: str) -> str:
    return f"{repo}:{path}".lower()
