"""Anthropic's plugin marketplaces, read from their public GitHub repositories.

claude.com shows the same catalog, but Anthropic's terms rule out scraping it, and
GitHub carries everything needed here, install counts included. OpenAI's plugin
directory holds skills in the same format; from there comes only who wrote them.
"""

from __future__ import annotations

import json
import re

from ..net import GitHub

# key -> (repository, the marketplace name used after "@" when installing)
MARKETPLACES = {
    "official": ("anthropics/claude-plugins-official", "claude-plugins-official"),
    "knowledge": ("anthropics/knowledge-work-plugins", "knowledge-work-plugins"),
    "skills": ("anthropics/skills", "anthropic-agent-skills"),
    "community": ("anthropics/claude-plugins-community", "claude-community"),
}
OPENAI_PLUGINS = "openai/plugins"


def github_repo(url: str | None) -> str | None:
    """owner/name from any spelling of a github.com URL, or None for other hosts."""
    found = re.match(r"(?:https?://|git@|ssh://git@)?(?:www\.)?github\.com[/:]([\w.-]+)/([\w.-]+)", url or "")
    if not found:
        return None
    return f"{found[1]}/{re.sub(r'[.]git$', '', found[2])}"


def locate(source, marketplace_repo: str) -> tuple[str, str] | None:
    """(repository, folder) for a marketplace entry's ``source``, if it lives on GitHub."""
    if isinstance(source, str):
        return marketplace_repo, _folder(source)
    repo = source.get("repo") if source.get("source") == "github" else github_repo(source.get("url"))
    return (repo, _folder(source.get("path") or "")) if repo else None


def _folder(path: str) -> str:
    return path.removeprefix("./").strip("/")


async def fetch(github: GitHub) -> dict[str, list[dict]]:
    """Every marketplace entry that points at a GitHub repository."""
    out: dict[str, list[dict]] = {}
    for key, (repo, name) in MARKETPLACES.items():
        manifest = await github.file_json(repo, ".claude-plugin/marketplace.json")
        if manifest is None:
            continue  # Anthropic has said the community marketplace will be deleted.
        entries = []
        for plugin in manifest["plugins"]:
            place = locate(plugin["source"], repo)
            if not place:
                continue
            entries.append(
                {
                    "plugin": plugin["name"],
                    "title": plugin.get("displayName") or plugin["name"],
                    "description": plugin.get("description") or "",
                    "category": plugin.get("category"),
                    "author": (plugin.get("author") or {}).get("name"),
                    "repo": place[0],
                    "folder": place[1],
                    "skills": [_folder(s) for s in plugin.get("skills") or [] if isinstance(s, str)]
                    if isinstance(plugin.get("skills"), list)
                    else [],
                    "marketplace": name,
                }
            )
        out[key] = entries
    return out


async def fetch_installs(github: GitHub) -> dict:
    """All-time unique installs per plugin, from the marketplace's ``stats`` branch."""
    body = await github.file_json("anthropics/claude-plugins-official", "stats/plugin-installs.json", ref="stats")
    if not body:
        return {}
    return {
        "as_of": body["generated_at"][:10],
        "installs": {p["plugin"]: p["unique_installs"] for p in body["plugins"]},
    }


async def fetch_partners(github: GitHub) -> dict[str, str]:
    """Folder -> developer for every plugin in OpenAI's directory. Many are by partners."""
    rows = await github.rest(f"/repos/{OPENAI_PLUGINS}/contents/plugins") or []
    folders = [row["path"] for row in rows if row["type"] == "dir"]
    owner, repo = OPENAI_PLUGINS.split("/")
    out = {}
    for start in range(0, len(folders), 40):
        batch = folders[start : start + 40]
        files = " ".join(
            f"p{n}: object(expression: {json.dumps(f'HEAD:{folder}/.codex-plugin/plugin.json')}) {{ ... on Blob {{ text }} }}"
            for n, folder in enumerate(batch)
        )
        data = await github.graphql(f"query {{ repository(owner: {json.dumps(owner)}, name: {json.dumps(repo)}) {{ {files} }} }}")
        found = (data or {}).get("repository") or {}
        for n, folder in enumerate(batch):
            if name := developer((found.get(f"p{n}") or {}).get("text")):
                out[folder] = name
    return out


def developer(manifest: str | None) -> str | None:
    """The name a plugin gives for its developer. One broken manifest is no reason to stop."""
    try:
        name = json.loads(manifest or "")["interface"]["developerName"]
    except (ValueError, KeyError, TypeError):
        return None
    return name.strip() or None if isinstance(name, str) else None
