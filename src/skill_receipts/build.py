"""Turns the crawl store into the data files the site and the desktop app read.

catalog.json     every listed skill, short form, in columns named by "fields"
vectors.bin      what the language model made of each skill, same order, 256 bytes each
situations.json  what people say when they need something, and what they mean
phrases.bin      the same kind of vectors for every "says" and "find" in it, in order
skills/NN.json   the full receipt of each skill, split so a page loads only what it needs
repositories.json  every repository that was read, so another scan can start from there
version.json     the numbers and the date alone
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
import time
import zlib
from collections import Counter, defaultdict
from importlib.resources import files
from pathlib import Path

import numpy as np

from . import catalog, evidence, needs, topics
from .catalog import COLLECTION, RANK, Skill
from .embed import Encoder, Memory
from .places import shipped_site
from .sources.discovery import SUBJECTS
from .sources.skillsbench import TASK_PAGE
from .store import Store

log = logging.getLogger(__name__)

SHARDS = 128
FORMAT = 1  # raise when the site needs a newer data layout, or its language model changes

# Skills that say they are parts of another one, not something to ask for.
HELPER = re.compile(
    r"\bdo not (?:invoke|call|use|run|trigger)(?: this(?: skill)?| it)? directly"
    r"|\bnot (?:meant |intended )?(?:to be |for )?(?:direct(?:ly)?\b|user[- ]?(?:invocable|facing))"
    r"|\bnot (?:be )?invoked (?:directly|from user)|\binternal use only\b|^\W*internal (?:skill|helper|sub-?skill|only)\b",
    re.I,
)
# A repository with such a name exists to share skills. Skills found in other repositories
# of a company are often about working on that one product.
FOR_SKILLS = re.compile(r"skill|plugin|agent|claude|\bai\b|mcp|prompt|copilot|cursor|toolkit", re.I)

ABOUT = 480  # characters of a description kept in catalog.json

FIELDS = [
    "slug", "name", "repo", "publisher", "tier", "topic", "topic2", "grade", "without", "with", "cases",
    "installs", "prior", "about",
]  # fmt: skip


def build(store: Store, out: Path, progress=None) -> dict:
    started = time.time()
    skills = catalog.load(store)
    usable = len(skills)
    past = catalog.past_versions(store)
    unique = catalog.remove_copies(skills, past)
    evidence.attach(store, unique)
    unique += evidence.attach_bench(store, unique, past)
    situations = json.loads(files("skill_receipts").joinpath("data/situations.json").read_text(encoding="utf-8"))

    memory = Memory(store, Encoder(shipped_site() / "model"), progress)
    listed = select(unique, sought_after(unique, situations, memory))
    texts = [search_text(s) for s in listed]
    vectors = memory.skills(texts)
    said = [text for s in situations for text in (*s["says"], *s["find"])]
    phrases = memory.questions(said)
    memory.forget_unused()
    filed = topics.assign(listed, texts, vectors, situations, dict(zip(said, phrases)))
    summary = {
        "format": FORMAT,
        "built": time.strftime("%Y-%m-%d", time.gmtime()),
        "installs_as_of": store.source("installs", {}).get("as_of"),
        "repositories": len(store.repo_names()),
        "found": usable,
        "unique": len(unique),
        "listed": len(listed),
        "verified": sum(s.tier in ("anthropic", "official", "maker") for s in listed),
        "tested": sum(bool(s.results) for s in listed),
        "independent": sum(any(r["by"] == "SkillsBench" for r in s.results) for s in listed),
    }
    export(out, listed, filed, vectors, situations, phrases, summary, store.source("chosen", []))
    log.info("built in %.0fs: %s", time.time() - started, summary)
    return summary


# Choosing --------------------------------------------------------------------------------


def select(skills: list[Skill], needed: list[Skill] = ()) -> list[Skill]:
    """The skills worth listing.

    A finder with 100,000 entries nobody vouches for would bury the good ones. A skill is
    listed if someone trustworthy made or approved it, if it comes with evidence or an
    install count, if its repository is well liked for its size, or if it is among the best
    for something people often ask for (``needed``). No repository may fill the list by
    itself, except with skills that qualify one by one.
    """
    shelves: dict[str, list[Skill]] = defaultdict(list)
    chosen = list(needed)
    for skill in skills:
        if HELPER.search(skill.description):
            continue
        if skill.results or skill.claims or skill.sh_installs is not None or skill.tier in ("anthropic", "official"):
            chosen.append(skill)
        elif _well_regarded(skill):
            shelves[skill.repo].append(skill)
    for shelf in shelves.values():
        shelf.sort(key=lambda s: (-s.copies, -_reads_well(s.description), s.slug))
        chosen += shelf[: _room(shelf[0])]
    # One name, one repository, one entry: ids are used as links.
    ids: dict[str, Skill] = {}
    for skill in chosen:
        ids.setdefault(skill.id.lower(), skill)
    return sorted(ids.values(), key=lambda s: (-prior(s), s.id))


def _well_regarded(skill: Skill) -> bool:
    if len(skill.description) < 50:
        return False
    if skill.tier == "maker":
        return skill.stars >= 10
    if skill.tier == "screened":
        return skill.stars >= 50
    return not COLLECTION.search(skill.repo) and not skill.secondhand and _liked(skill) >= 400


def _liked(skill: Skill) -> float:
    """Stars belong to the repository. In one with many skills, each has earned fewer."""
    return skill.stars / math.sqrt(max(skill.shelf, 1))


def sought_after(skills: list[Skill], situations: list[dict], memory: Memory) -> list[Skill]:
    """The skills that fit what people often ask for best, however little known they are."""
    fair = [
        s
        for s in skills
        if (s.stars >= 20 or s.tier != "community") and not s.secondhand
        and len(s.description) >= 60 and not HELPER.search(s.description)
    ]
    subjects = [subject.replace('"', "") for subject in SUBJECTS]
    wanted = [text for s in situations for text in s["find"]] + subjects
    sought = wanted + [text for s in situations for text in s["says"]]
    shelf = needs.Shelf(
        [s.slug for s in fair],
        [purpose(shorten(s.description, ABOUT)) for s in fair],
        [prior(s) for s in fair],
        sought,
    )
    meaning = dict(zip(sought, memory.questions(sought)))
    likely = shelf.shortlist(wanted)
    vectors = np.zeros((len(fair), len(meaning[sought[0]])), np.int8)
    vectors[likely] = memory.skills([search_text(fair[at]) for at in likely])
    return [fair[at] for at in needs.best(shelf, vectors, situations, subjects, meaning)]


def _room(skill: Skill) -> int:
    """How many skills to list from this skill's repository on the strength of its maker or stars."""
    if skill.tier == "community":
        return 8
    root = math.sqrt(skill.stars)
    return int(min(50, 3 * root) if skill.tier == "maker" else min(30, 2 * root))


def _reads_well(description: str) -> int:
    return (60 <= len(description) <= 900) + bool(re.search(r"\buse (?:this |when|for|it)|\bwhen\b", description, re.I))


# Scoring ---------------------------------------------------------------------------------


def grade(skill: Skill) -> int:
    """How good the evidence is, whatever it says: 4 independent test, 3 the author's own
    test, 2 the author's word, 1 many people use it, 0 none."""
    makers = {r["by"] for r in skill.results}
    if "SkillsBench" in makers:
        return 4
    if makers:
        return 3
    if skill.claims:
        return 2
    return 1 if (skill.sh_installs or 0) >= 10_000 or (skill.plugin_installs or 0) >= 10_000 else 0


def headline(skill: Skill) -> dict | None:
    """The result to show first: the independent one if there is one."""
    return max(skill.results, key=lambda r: r["by"] == "SkillsBench", default=None)


def prior(skill: Skill) -> float:
    """How much to favour a skill before knowing the question, from 0 to 1."""
    trust = {"anthropic": 1.0, "official": 0.8, "maker": 0.65, "screened": 0.4, "community": 0.0}[skill.tier]
    result = headline(skill)
    proof = 0.0
    if result:
        gain = result["with"] - result["without"]
        cases = result["scenarios"] or 1
        if gain > 0.02:
            proof = 0.45 + 0.35 * min(gain / 0.4, 1) + 0.2 * min(cases / 10, 1)
            if result["by"] == "SkillsBench":
                proof = max(proof, 0.8)
        elif gain < -0.02:
            proof = -0.4
    elif skill.claims:
        proof = 0.25
    installs = max((skill.sh_installs or 0), (skill.plugin_installs or 0) / 3)
    popular = max(
        math.log10(installs + 1) / 6.3, 0.7 * math.log10(_liked(skill) + 1) / 5, 0.12 * math.log2(skill.copies + 1)
    )
    score = 0.4 * trust + 0.3 * proof + 0.3 * min(popular, 1)
    if skill.tier == "maker" and not installs and not FOR_SKILLS.search(skill.repo.split("/")[1]):
        score -= 0.12
    if {"high", "critical"} & set(skill.audit.values()):
        score -= 0.15
    return round(max(score, 0), 3)


# Words for the search -------------------------------------------------------------------

EXCLUSION = re.compile(
    r"\b(?:(?:do not|don['’]t|does not|never|not) (?:use|trigger|for|intended|apply|activate|invoke|meant|suitable|load)"
    r"|skip (?:when|for|if|this)|skip:)(?:[^.;)]|\.(?!\s|$))*",
    re.I,
)


def purpose(description: str) -> str:
    """A description without its "NOT for puzzle games" parts, whose words would match the
    very requests the author sends elsewhere. Same as purpose() in site/js/text.js."""
    return EXCLUSION.sub(" ", description)


def search_text(skill: Skill) -> str:
    """What the language model reads. Most descriptions say what they are for right away, and
    with more than their start it did no better."""
    name = re.sub(r"[-_.]+", " ", skill.slug)
    return f"{name}: {purpose(skill.description)}"[:260]


def product_names(skills: list[Skill]) -> list[str]:
    """Words that are mostly written with a capital in mid-sentence, such as Godot, each in
    its usual spelling."""
    spellings: dict[str, Counter] = defaultdict(Counter)
    for skill in skills:
        for word in re.findall(r"(?<=[a-z,;)] )[A-Za-z][\w+#.]*[\w+#]", shorten(skill.description, ABOUT)):
            spellings[word.lower()][word] += 1
    names = []
    for word, seen in spellings.items():
        lower = seen.pop(word, 0)
        if (count := seen.total()) >= 3 and count > 3 * lower:
            names.append(seen.most_common(1)[0][0])
    return sorted(names)


# Export ----------------------------------------------------------------------------------


def shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def shard_of(skill_id: str) -> int:
    """The site computes the same number to find a skill's file."""
    return zlib.crc32(skill_id.lower().encode()) % SHARDS


def export(
    out: Path,
    skills: list[Skill],
    filed: list[tuple],
    vectors: np.ndarray,
    situations: list[dict],
    phrases: np.ndarray,
    summary: dict,
    repositories: list[str],
) -> None:
    fresh = out.with_name(out.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    (fresh / "skills").mkdir(parents=True)

    repos: dict[str, int] = {}
    publishers: dict[str, int] = {}
    repo_rows = []
    rows = []
    shards: list[dict] = [{} for _ in range(SHARDS)]
    for skill, (topic, second) in zip(skills, filed):
        if skill.repo not in repos:
            repos[skill.repo] = len(repos)
            repo_rows.append([skill.repo, skill.stars, skill.pushed, skill.license, skill.branch])
        result = headline(skill)
        rows.append(
            [
                skill.slug,
                skill.name if skill.name.lower() != skill.slug else 0,
                repos[skill.repo],
                publishers.setdefault(skill.publisher, len(publishers)),
                RANK[skill.tier],
                topic,
                second or 0,
                grade(skill),
                _percent(result, "without"),
                _percent(result, "with"),
                (result or {}).get("scenarios"),
                skill.sh_installs or skill.plugin_installs,
                prior(skill),
                shorten(skill.description, ABOUT),
            ]
        )
        shards[shard_of(skill.id)][skill.id.lower()] = receipt(skill)

    _write(
        fresh / "catalog.json",
        {
            **summary,
            "publishers": list(publishers),
            "repos": repo_rows,
            "names": product_names(skills),
            "fields": FIELDS,
            "skills": rows,
        },
    )
    for n, shard in enumerate(shards):
        _write(fresh / "skills" / f"{n}.json", shard)
    _write(fresh / "situations.json", situations)
    (fresh / "vectors.bin").write_bytes(vectors.tobytes())
    (fresh / "phrases.bin").write_bytes(phrases.tobytes())
    _write(fresh / "repositories.json", repositories)
    _write(fresh / "version.json", summary)

    shutil.rmtree(out, ignore_errors=True)
    fresh.rename(out)


def receipt(skill: Skill) -> dict:
    """Everything known about one skill, leaving out what is empty."""
    plugin = skill.plugin
    full = {
        "about": skill.description[:1600],
        "path": skill.path,
        "results": [_result(r, skill) for r in sorted(skill.results, key=lambda r: r["by"] != "SkillsBench")],
        "claims": skill.claims,
        "readme": skill.readme if skill.claims else None,
        "prompts": skill.prompts,
        "weekly": skill.weekly,
        "sh_installs": skill.sh_installs,
        "plugin": plugin
        and {
            "name": plugin["plugin"],
            "title": plugin["title"],
            "market": plugin["market"],
            "installs": skill.plugin_installs,
        },
        "audit": skill.audit,
        "copies": skill.copies,
        "scripts": skill.scripts,
        "shelf": skill.shelf,
    }
    return {key: value for key, value in full.items() if value or value == 0}


def _result(result: dict, skill: Skill) -> dict:
    kept = {k: v for k, v in result.items() if v is not None and v != [] and k != "tasks"}
    if result["by"] == "SkillsBench":
        kept["tasks"] = [
            {
                "about": shorten(t["about"], 180) or t["task"].replace("-", " "),
                "without": t["without"],
                "with": t["with"],
                "runs": t["runs"],
                "together": t["together"],
                "url": TASK_PAGE.format(task=t["task"]),
            }
            for t in result["tasks"]
        ]
    return kept


def _percent(result: dict | None, side: str) -> int | None:
    return round(result[side] * 100) if result else None


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
