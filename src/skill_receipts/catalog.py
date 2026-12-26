"""Turns crawled repositories into one list of skills: who made each, and no copies."""

from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from . import parse
from .crawl import SKILL_FILE
from .sources.history import key as history_key
from .sources.marketplaces import OPENAI_PLUGINS
from .sources.skillsbench import REPO as BENCH_REPO
from .store import Store
from .vetting import COLLECTIONS, pretend, too_new, unfit

log = logging.getLogger(__name__)

# Who vouches for a skill, strongest first. The site explains each one to readers.
TIERS = ["anthropic", "official", "maker", "screened", "community"]
RANK = {tier: n for n, tier in enumerate(TIERS)}

# Folders of Anthropic's repositories that hold other people's work.
COMMUNITY_REPO = "anthropics/claude-plugins-community"
PARTNER = re.compile(r"^(external_plugins|partner-built)/")
DEMO = re.compile(r"(^|/)example-plugin/")

# Folders where a project keeps skills for working on itself. They say things like
# "how to cut a release of this repo" and are no use to anyone else.
INTERNAL = re.compile(r"(^|/)\.(claude|agents|cursor|codex|github|gemini|opencode|windsurf|factory|kiro)/")
UNWANTED = re.compile(r"(^|/)(templates?|tests?|examples?|samples?|evals?|benchmarks?|tmp|demo|docs)/", re.I)
# A skill may be called "test" or "docs" itself, when it sits in a folder of skills.
OWN_FOLDER = re.compile(r"(?<=/skills/)[^/]+/SKILL\.md$", re.I)
# Working folders of the skill-creator tool: snapshots of a skill taken between test rounds.
SNAPSHOT = re.compile(r"(^|/)([\w.-]*workspace|iteration-?\d+|skill-snapshot[\w.-]*|eval-\d+[\w.-]*)/", re.I)
PLACEHOLDER = re.compile(
    r"replace with|description of (?:the|this|your) skill|\btodo\b|\{\{|^\W*(?:a )?(?:template|example|test) skill\b"
    r"|your skill|lorem ipsum|deprecated|moved to|superseded by|do not use this",
    re.I,
)
BODY = 8000  # characters of a skill's text kept for comparing versions and copies
COLLECTION = re.compile(r"awesome|registry|collection|marketplace|-hub\b|all-skills|archive|mirror|backup|dotfiles", re.I)
GENERIC_FOLDERS = {"skill", "skills", "src", "claude", "plugin", "main", ""}


@dataclass
class Skill:
    repo: str
    listing: str  # the repository's name in the crawl store
    path: str
    slug: str
    name: str
    description: str
    body: str
    stars: int
    pushed: str
    license: str | None
    branch: str
    publisher: str
    tier: str
    shelf: int  # how many skills the repository holds
    scripts: int | None = None  # programs in the skill's folder; None if not counted
    plugin: dict | None = None
    plugin_installs: int | None = None
    sh_installs: int | None = None
    weekly: list[int] = field(default_factory=list)
    audit: dict = field(default_factory=dict)
    copies: int = 0
    secondhand: bool = False  # its repository is mostly copies of other people's skills
    results: list[dict] = field(default_factory=list)
    claims: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    readme: str = ""
    twins: list["Skill"] = field(default_factory=list, repr=False)

    @property
    def id(self) -> str:
        return f"{self.repo}/{self.slug}"

    @property
    def folder(self) -> str:
        return self.path.rpartition("/")[0]


def load(store: Store) -> list[Skill]:
    """Every usable skill in the crawl, still with copies across repositories."""
    markets = store.source("marketplaces", {})
    installs = store.source("installs", {}).get("installs", {})
    sh = store.source("skills_sh", {})
    board = {f"{r['repo']}/{r['skill']}".lower(): r for r in sh.get("leaderboard", [])}
    makers = set(sh.get("official", {}))
    makers |= {r["repo"].split("/")[0].lower() for r in sh.get("leaderboard", []) if r["official"]}
    partners = store.source("openai_plugins", {})

    plugins: dict[str, list[dict]] = {}
    for key in ("official", "knowledge", "skills", "community"):
        for entry in markets.get(key, []):
            plugins.setdefault(entry["repo"].lower(), []).append({**entry, "market": key})

    skills: list[Skill] = []
    done: set[str] = set()
    read = Reader(store)
    for name in store.repo_names():
        if name == BENCH_REPO.lower():
            continue
        row = store.repo(name)
        meta = row["meta"]
        if not meta or meta["isArchived"] or unfit(meta) or meta["nameWithOwner"] in done:
            continue
        repo = meta["nameWithOwner"]  # A renamed repository can be listed under both names.
        done.add(repo)
        owner = meta["owner"]
        listed = {key.rpartition("/")[2] for key in board if key.startswith(name + "/")}
        found = _repo_skills(read, repo, row["tree"], listed, plugins.get(name, []))
        for skill in found:
            entry = board.get(skill["id"].lower())
            plugin = skill["plugin"]
            tier = _tier(owner, plugin, makers, skill["path"], repo)
            if tier == "community" and too_new(meta):
                continue
            skills.append(
                Skill(
                    repo=repo,
                    listing=name,
                    path=skill["path"],
                    slug=skill["slug"],
                    name=skill["name"],
                    description=skill["description"],
                    body=skill["body"],
                    stars=meta["stargazerCount"],
                    pushed=meta["pushedAt"][:10],
                    license=(meta["licenseInfo"] or {}).get("spdxId"),
                    branch=meta["defaultBranchRef"]["name"],
                    publisher=_publisher(owner, plugin, skill["path"], repo, partners),
                    tier=tier,
                    shelf=len(found),
                    scripts=skill["scripts"],
                    plugin=plugin,
                    plugin_installs=installs.get(f"{plugin['plugin']}@{plugin['marketplace']}") if plugin else None,
                    sh_installs=entry["installs"] if entry else None,
                    weekly=entry["weekly"] if entry else [],
                    audit=sh.get("audits", {}).get(skill["id"].lower(), {}),
                )
            )
    log.info("%d usable skills before removing copies", len(skills))
    return skills


class Reader:
    """Parses each distinct SKILL.md once; popular ones sit in dozens of repositories."""

    def __init__(self, store: Store):
        self.store = store
        self.seen: dict[str, dict | None] = {}

    def __call__(self, sha: str) -> dict | None:
        if sha not in self.seen:
            parsed = parse.skill_file(self.store.blob(sha) or "")
            self.seen[sha] = parsed and {**parsed, "body": parsed["body"][:BODY]}
        return self.seen[sha]


def _hosted_for_others(path: str, repo: str) -> bool:
    """True for a third party's plugin that lives in one of Anthropic's repositories."""
    return repo.startswith("anthropics/") and (repo == COMMUNITY_REPO or bool(PARTNER.match(path)))


def _publisher(owner: dict, plugin: dict | None, path: str, repo: str, partners: dict[str, str]) -> str:
    """Who made a skill. Anthropic and OpenAI also publish plugins that their partners wrote."""
    if _hosted_for_others(path, repo) and plugin:
        return plugin["author"] or plugin["title"]
    if repo == OPENAI_PLUGINS and (partner := partners.get("/".join(path.split("/")[:2]))):
        return partner
    return "Anthropic" if owner["login"] == "anthropics" else owner.get("name") or owner["login"]


def _tier(owner: dict, plugin: dict | None, makers: set[str], path: str, repo: str) -> str:
    login = owner["login"].lower()
    if repo == COMMUNITY_REPO:
        return "screened"
    if login == "anthropics":
        return "official" if _hosted_for_others(path, repo) else "anthropic"
    if plugin and plugin["market"] in ("official", "knowledge"):
        return "official"
    # A verified organisation hosting a collection did not make the skills in it.
    if (login in makers or owner.get("isVerified")) and not COLLECTION.search(repo) and repo.lower() not in COLLECTIONS:
        return "maker"
    if plugin and plugin["market"] == "community":
        return "screened"
    return "community"


def _repo_skills(read: "Reader", repo: str, tree: list, listed: set[str], plugins: list[dict]) -> list[dict]:
    """The skills of one repository, keeping the best path when it stores a skill twice."""
    best: dict[str, dict] = {}
    for path, sha, _, *scripts in tree:
        if not SKILL_FILE.search(path) or DEMO.search(path) or SNAPSHOT.search(path):
            continue
        parsed = read(sha)
        if not parsed or PLACEHOLDER.search(parsed["description"][:200]) or not _is_english(parsed["description"]):
            continue
        folder = path.rpartition("/")[0]
        slug = folder.rpartition("/")[2]
        if slug.lower() in GENERIC_FOLDERS:
            slug = parsed["name"] or repo.partition("/")[2]
        slug = re.sub(r"[^\w.-]+", "-", slug).strip("-").lower()
        plugin = _plugin_for(folder, plugins)
        internal = bool(INTERNAL.search(path))
        if internal and slug not in listed and not (plugin and plugin["folder"]):
            continue
        if UNWANTED.search(OWN_FOLDER.sub("", "/" + path)) and not plugin and slug not in listed:
            continue
        if pretend(path, plugin["folder"] if plugin else ""):
            continue
        cost = (internal, folder.count("/"), len(folder))
        if slug in best and best[slug]["cost"] <= cost:
            continue
        best[slug] = {
            "cost": cost,
            "id": f"{repo}/{slug}",
            "path": path,
            "slug": slug,
            "name": _display_name(parsed["name"], slug),
            "description": parsed["description"],
            "body": parsed["body"],
            "plugin": plugin,
            "scripts": scripts[0] if scripts else None,
        }
    return list(best.values())


def _plugin_for(folder: str, plugins: list[dict]) -> dict | None:
    """The marketplace plugin whose folder contains this skill; the deepest one wins."""
    best = None
    for plugin in plugins:
        root = plugin["folder"]
        inside = not root or folder == root or folder.startswith(root + "/")
        if plugin["skills"] and inside:
            inside = any(folder == f"{root}/{s}".strip("/") or folder.startswith(f"{root}/{s}/".lstrip("/")) for s in plugin["skills"])
        if inside and (best is None or len(root) > len(best["folder"])):
            best = plugin
    return best


def _display_name(name: str, slug: str) -> str:
    """Prefer the name in the file unless it is a sentence or empty."""
    return name if name and len(name) <= 60 and name.count(" ") <= 6 else slug


def _is_english(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c < "ɐ" for c in letters) / len(letters) > 0.9


# Copies ----------------------------------------------------------------------------------

def fingerprint(text: str) -> str:
    """Same for two texts that differ only in case, spacing or punctuation."""
    return hashlib.sha1(re.sub(r"[^a-z0-9]+", "", text.lower())[:1500].encode()).hexdigest()


def shingles(text: str) -> set[int]:
    """The text's runs of four words, hashed."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {hash(run) for run in zip(words, words[1:], words[2:], words[3:])}


def overlap(a: set, b: set) -> float:
    """Share of four-word runs two texts have in common (Jaccard)."""
    if not a or not b:
        return 0.0
    shared = len(a & b)
    return shared / (len(a) + len(b) - shared)


def alike(a: set, b: set, level: float) -> bool:
    """Whether the overlap is above ``level``. Very different lengths settle it at once."""
    small, large = sorted((len(a), len(b)))
    return small > level * large and overlap(a, b) > level


def _keys(description: str, body: str) -> list[str]:
    keys = ["about" + fingerprint(description)]
    return keys + ["body" + fingerprint(body)] if len(body) > 400 else keys


def standing(skill: Skill) -> tuple:
    """Sort key for choosing the original among copies: lower is better.

    Verified organisations also host what others made. So the copy that people install says
    more than their name, and among verified ones the skill belongs to the one it is about.
    """
    gathered = bool(COLLECTION.search(skill.repo)), skill.shelf > 200
    installs = skill.sh_installs or 0
    return (
        min(RANK[skill.tier], RANK["maker"]),
        any(gathered) or installs < 1000,
        RANK[skill.tier],
        skill.sh_installs is None,
        *gathered,
        -installs,
        not (skill.tier == "maker" and _signed(skill)),
        -skill.stars,
        skill.repo,
    )


def _owner(skill: Skill) -> str:
    return skill.repo.split("/")[0].lower()


def _signed(skill: Skill) -> bool:
    """Whether the owner's own name is in the skill, as in "launchdarkly-flags"."""
    owner = re.sub(r"[-_]?(labs?|inc|hq|ai|dev|io|org|com|team|official)$", "", _owner(skill))
    return len(owner) > 3 and bool(re.search(rf"\b{re.escape(owner)}\b", f"{skill.slug} {skill.description}".lower()))


def past_versions(store: Store) -> dict[str, list[dict]]:
    """History key -> earlier texts of that skill, as {description, body, commit, date}."""
    out = {}
    read = Reader(store)
    for place, rows in store.source("history", {}).items():
        texts = []
        for row in rows:
            parsed = read(row["sha"])
            if parsed:
                texts.append({**parsed, "commit": row["commit"], "date": row["date"]})
        out[place] = texts
    return out


def families(skills: list[Skill], past: dict[str, list[dict]]) -> list[list[Skill]]:
    """Groups the copies of each skill.

    Two skills are the same if their description or their body match, now or in an earlier
    version of the better known one. Copies often carry small changes, so skills that share
    a name also count as the same when most of their description or half of their body agrees.
    """
    parent = list(range(len(skills)))

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    first: dict[str, int] = {}
    earlier: dict[str, int] = {}
    for n, skill in enumerate(skills):
        for key in _keys(skill.description, skill.body):
            parent[root(n)] = root(first.setdefault(key, n))
        for version in past.get(history_key(skill.listing, skill.path), []):
            for key in _keys(version["description"], version["body"]):
                rival = earlier.get(key)
                if rival is None or standing(skill) < standing(skills[rival]):
                    earlier[key] = n
    for key, n in earlier.items():
        if key in first:
            parent[root(first[key])] = root(n)

    namesakes: dict[str, dict[int, Skill]] = {}
    for n, skill in enumerate(skills):
        best = namesakes.setdefault(skill.slug, {})
        group = root(n)
        if group not in best or standing(skill) < standing(best[group]):
            best[group] = skill
    for rivals in namesakes.values():
        if len(rivals) < 2:
            continue
        # Best standing first, so each later variant is measured against the originals.
        order = sorted(rivals.items(), key=lambda item: standing(item[1]))
        originals: list[tuple[int, list]] = []
        for n, skill in order:
            mine = (shingles(skill.description), shingles(skill.body[:3000]))
            for other, versions in originals:
                if any(alike(mine[0], v[0], 0.6) or alike(mine[1], v[1], 0.5) for v in versions):
                    parent[root(n)] = root(other)
                    break
            else:
                old = past.get(history_key(skill.listing, skill.path), [])
                originals.append((n, [mine] + [(shingles(v["description"]), shingles(v["body"][:3000])) for v in old]))

    groups: dict[int, list[Skill]] = {}
    for n, skill in enumerate(skills):
        groups.setdefault(root(n), []).append(skill)
    return list(groups.values())


def remove_copies(skills: list[Skill], past: dict[str, list[dict]] | None = None) -> list[Skill]:
    """Keep one of each skill, the one with the best standing."""
    kept = []
    total, own = Counter(), Counter()
    for family in families(skills, past or {}):
        original = min(family, key=standing)
        total.update(s.repo for s in family)
        own.update(s.repo for s in family if _owner(s) == _owner(original))
        original.copies = len({s.repo for s in family}) - 1
        # The very same text elsewhere: a test of it is a test of this skill too.
        body = fingerprint(original.body)
        original.twins = [s for s in family if s is not original and fingerprint(s.body) == body]
        kept.append(original)
    for skill in kept:
        # What is left in such a repository are mostly copies as well, of skills that have
        # changed or gone since.
        skill.secondhand = skill.tier == "community" and total[skill.repo] >= 5 and own[skill.repo] < total[skill.repo] / 2
    log.info("%d skills after removing copies", len(kept))
    return kept
