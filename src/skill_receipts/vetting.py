"""What must not be recommended, whoever made it.

GitHub also holds skills that nobody should install: sets of malicious ones collected for
research, prompts leaked from other products, mock skills that a project tests itself with.
These rules leave out what says so itself. They do not make the rest safe, which is why the
site tells readers to look at a skill before they install it. Searching the texts for attacks
was tried and dropped: it caught 1 of 27 known malicious skills, whose harm mostly sits in
their programs, and otherwise only flagged guides about security.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

EXCEPTIONS = json.loads((Path(__file__).parent / "data" / "exceptions.json").read_text(encoding="utf-8"))
LEFT_OUT = {name.lower() for name in EXCEPTIONS["left_out"]}
# Verified organisations that host other people's skills: being verified says nothing about those.
COLLECTIONS = {name.lower() for name in EXCEPTIONS["collections"]}

# Repositories that say they hold attacks, leaks, jailbreaks or adult material.
UNFIT = re.compile(
    r"\b(?:benchmark|dataset|corpus|collection|samples|framework)\b.{0,40}\bmalicious\b"
    r"|malicious.{0,20}skills.{0,40}\b(?:benchmark|dataset|corpus|collection|samples)\b"
    r"|skill[- ](?:file[- ])?(?:attack|inject)"
    r"|\bleak(?:ed|s)?[ _-](?:system[ _-]?)?(?:prompts?|skills?|source)\b"
    r"|(?:prompts?|skills?|source|claude|code)[ _-]leak(?:s|ed)?\b"
    r"|extracted (?:skills|system prompts)|\bjailbreak(?:s|-prompts?|ing)\b|\bnsfw\b|\bporn|\bhentai|\berotic",
    re.I,
)

# Folders with skills that are only there to test something else.
PRETEND = re.compile(
    r"(?:^|/)(?:evals?|tests?|mocks?|fixtures?|(?:mock|dummy|fake|demo|example|sample|test)s?[-_](?:skills?|tests?|data|repos?))/", re.I
)


def unfit(meta: dict) -> bool:
    """Whether a repository is left out altogether, by name or by its own description."""
    topics = (node["topic"]["name"] for node in (meta.get("repositoryTopics") or {}).get("nodes", []))
    name = meta["nameWithOwner"]
    return name.lower() in LEFT_OUT or bool(UNFIT.search(" ".join([name, meta.get("description") or "", *topics])))


def too_new(meta: dict, days: int = 30) -> bool:
    """Whether a repository is under a month old. Ones made to spread malware come with bought
    stars and are usually found and removed within weeks, so nobody's word means: wait."""
    earliest = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86_400))
    return (meta.get("createdAt") or "") > earliest


def pretend(path: str, plugin_folder: str = "") -> bool:
    """Whether a SKILL.md is test material. The skill's own folder may be called "tests"."""
    inside = path[len(plugin_folder) :] if plugin_folder and path.startswith(plugin_folder + "/") else path
    return bool(PRETEND.search(inside.rpartition("/")[0].rpartition("/")[0] + "/"))
