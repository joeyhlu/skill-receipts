"""skills.sh: install counts, weekly trends, official makers and security audits.

Only pages its robots.txt allows are read, a handful per run. Its terms encourage
caching results.
"""

from __future__ import annotations

import json
import re

from ..net import Web

SITE = "https://www.skills.sh"
RISKS = {"SAFE", "LOW", "MEDIUM", "HIGH", "CRITICAL"}


def page_data(html: str) -> str:
    """Join the data chunks a Next.js page streams into its HTML."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    return "".join(json.loads(f'"{chunk}"') for chunk in chunks)


def value_after(data: str, key: str):
    """Decode the JSON value that follows ``"key":`` in a page's data."""
    found = re.search(rf'"{key}":\s*', data)
    if not found:
        raise ValueError(f"skills.sh changed its pages: no {key!r} found")
    return json.JSONDecoder().raw_decode(data, found.end())[0]


def parse_leaderboard(html: str) -> list[dict]:
    rows = value_after(page_data(html), "initialSkills")
    return [
        {
            "repo": row["source"],
            "skill": row["skillId"],
            "installs": row["installs"],
            "weekly": row.get("weeklyInstalls") or [],  # oldest week first
            "official": bool(row.get("isOfficial")),
        }
        for row in rows
        if row["source"].count("/") == 1
    ]


def parse_official(html: str) -> dict[str, list[str]]:
    """Owner -> repositories, for the makers skills.sh lists as official."""
    owners = value_after(page_data(html), "owners")
    return {o["owner"].lower(): [r["repo"] for r in o["repos"]] for o in owners}


def parse_audits(html: str) -> dict[str, dict]:
    """``owner/repo/skill`` -> what each of three security scanners reported."""
    out = {}
    for row in value_after(page_data(html), "initialRows"):
        audit = {}
        for key, label in (("agentTrustHub", "Gen Agent Trust Hub"), ("snyk", "Snyk")):
            result = (row.get(key) or {}).get("result") or {}
            level = str(result.get("overall_risk_level") or "").upper()
            if level in RISKS:
                audit[label] = level.lower()
        socket = (row.get("socket") or {}).get("result") or {}
        if "alertCount" in socket:
            audit["Socket"] = f"{socket['alertCount']} alerts"
        if audit:
            out[f"{row['source']}/{row['skillId']}".lower()] = audit
    return out


def parse_sitemap(xml: str) -> list[str]:
    """Repositories in the order the sitemap lists their skills."""
    repos = re.findall(r"<loc>https://www\.skills\.sh/([\w.-]+/[\w.-]+)/[^<]+</loc>", xml)
    return list(dict.fromkeys(r for r in repos if not r.startswith(("site/", "topic/", "agent/", "package/"))))


async def fetch(web: Web) -> dict:
    return {
        "leaderboard": parse_leaderboard(await web.get(f"{SITE}/")),
        "official": parse_official(await web.get(f"{SITE}/official")),
        "audits": parse_audits(await web.get(f"{SITE}/audits")),
        "listed": parse_sitemap(await web.get(f"{SITE}/sitemap-skills-1.xml")),
    }
