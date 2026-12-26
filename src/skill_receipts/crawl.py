"""Collects everything the catalog is built from into the crawl store.

Order of work: read the sources, list the repositories they mention, then read each
repository's file list and the few files that matter. Nothing is interpreted here;
that happens in ``build``, which can be rerun offline.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from bisect import bisect_left
from typing import Awaitable, Callable, Iterable

from .net import BudgetSpent, GitHub, Refused, Web, find_token, open_session
from .sources import discovery, history, marketplaces, skills_sh, skillsbench
from .store import Store
from .vetting import unfit

log = logging.getLogger(__name__)
Progress = Callable[[str, int, int], None]

DAY = 86_400
MAX_SKILL_FILES = 700  # per repository
SKILL_FILE = re.compile(r"(^|/)SKILL\.md$", re.I)
README = re.compile(r"(^|/)README\.md$", re.I)
BENCHMARK = re.compile(r"(^|/)[\w.-]*benchmark[\w.-]*\.json$", re.I)
PROMPTS = re.compile(r"(^|/)evals\.json$", re.I)
SCRIPT = re.compile(r"\.(sh|bash|zsh|py|js|mjs|cjs|ts|rb|pl|php|lua|ps1|bat|cmd|exe|dll|so|jar|wasm)$", re.I)
SKIP = re.compile(
    r"(^|/)(node_modules|vendor|third_party|fixtures?|testdata|__tests__|\.archive|archived?|"
    r"deprecated|dist|build|site-packages)(/|$)",
    re.I,
)

META_FIELDS = """
  nameWithOwner stargazerCount isArchived isFork isPrivate pushedAt createdAt description homepageUrl
  licenseInfo { spdxId }
  repositoryTopics(first: 12) { nodes { topic { name } } }
  owner { __typename login ... on Organization { name isVerified } ... on User { name } }
  defaultBranchRef { name target { oid } }
"""


async def refresh_sources(store: Store, web: Web, github: GitHub, *, deep: bool, max_age: float) -> None:
    """Fetch each source that is older than ``max_age``. One failing source stops only itself."""
    jobs: dict[str, Callable[[], Awaitable]] = {
        "marketplaces": lambda: marketplaces.fetch(github),
        "installs": lambda: marketplaces.fetch_installs(github),
        "openai_plugins": lambda: marketplaces.fetch_partners(github),
        "skills_sh": lambda: skills_sh.fetch(web),
        "skillsbench": lambda: skillsbench.fetch(web, github),
    }
    if deep:
        jobs["topics"] = lambda: discovery.fetch_topics(github)
    for key, job in jobs.items():
        if store.source_age(key) < max_age:
            continue
        try:
            body = await job()
        except BudgetSpent:
            raise
        except Exception as error:  # A broken source must not take the others down.
            log.warning("source %s failed, keeping the last copy: %s", key, error)
            continue
        if body:
            store.put_source(key, body)
            log.info("source %s refreshed", key)


async def refresh_searches(store: Store, github: GitHub, *, max_age: float, minutes: float | None, progress: Progress) -> None:
    """Ask GitHub's code search again, starting with what was asked longest ago.

    It answers few questions. With the token of GitHub Actions it even refuses most of
    them, whoever asks. So each answer is stored by itself, a refused search is left out,
    and the next run starts with those that are missing.
    """
    searches = discovery.code_searches(github)
    due = sorted((name for name in searches if store.source_age(name) >= max_age), key=store.source_age, reverse=True)
    done = refused = 0
    try:
        async with asyncio.timeout(minutes * 60 if minutes is not None else None):
            for name in due:
                progress("Searching GitHub", done, len(due))
                try:
                    store.put_source(name, await searches[name]())
                    done, refused = done + 1, 0
                except Refused:
                    refused += 1
                    if refused == 3:
                        break
    except TimeoutError:
        pass
    if done < len(due):
        log.warning("%d of %d code searches wait for the next run", len(due) - done, len(due))


def wanted_repos(store: Store) -> list[str]:
    """Every repository the sources mention, most trustworthy source first."""
    seen: dict[str, str] = {}

    def add(names: Iterable[str]) -> None:
        for name in names:
            if name and name.count("/") == 1:
                seen.setdefault(name.lower(), name)

    markets = store.source("marketplaces", {})
    sh = store.source("skills_sh", {})
    add(repo for repo, _ in marketplaces.MARKETPLACES.values())
    for key in ("official", "knowledge", "skills"):
        add(entry["repo"] for entry in markets.get(key, []))
    add([skillsbench.REPO])
    add(row["repo"] for row in sh.get("leaderboard", []))
    for repos in store.sources(discovery.BENCHMARKS):
        add(repos)
    for repos in sh.get("official", {}).values():
        add(repos)
    add(store.source("topics", []))
    add(entry["repo"] for entry in markets.get("community", []))
    add(sh.get("listed", []))
    for repos in store.sources(discovery.SUBJECT):
        add(repos)
    add(store.source("known", []))
    return list(seen.values())


async def refresh_meta(store: Store, github: GitHub, repos: list[str], *, max_age: float, progress: Progress) -> None:
    """Stars, license, owner and latest commit, 50 repositories per request."""
    now = asyncio.get_running_loop().time
    stale = [r for r in repos if not (row := store.repo(r)) or _age(row["meta_at"]) > max_age]
    batches = [stale[i : i + 50] for i in range(0, len(stale), 50)]
    done = 0
    started = now()

    async def one(batch: list[str]) -> None:
        nonlocal done
        parts = []
        for n, name in enumerate(batch):
            owner, repo = name.split("/")
            parts.append(f'r{n}: repository(owner: {json.dumps(owner)}, name: {json.dumps(repo)}) {{{META_FIELDS}}}')
        data = await github.graphql("query {" + "\n".join(parts) + "}")
        if data:
            for n, name in enumerate(batch):
                store.put_meta(name, data.get(f"r{n}"))
        done += len(batch)
        progress("Reading repository details", done, len(stale))

    await asyncio.gather(*(one(b) for b in batches))
    log.info("details for %d repositories in %.0fs", len(stale), now() - started)


def _age(moment: float) -> float:
    return time.time() - moment


def worth_reading(store: Store, name: str, trusted: set[str]) -> bool:
    """Skip what must not be shown, archives and, where nobody vouches for them, forks and tiny ones."""
    row = store.repo(name)
    meta = row and row["meta"]
    if not meta or meta["isArchived"] or meta["isPrivate"] or not meta["defaultBranchRef"] or unfit(meta):
        return False
    if name.lower() in trusted:
        return True
    return not meta["isFork"] and meta["stargazerCount"] >= 15


def trusted_repos(store: Store) -> set[str]:
    """Repositories read whatever their star count.

    Those of an earlier scan are among them. Most small ones hold benchmarks, and the
    search that finds these does not return the same files every time.
    """
    markets = store.source("marketplaces", {})
    names = {e["repo"] for key in ("official", "knowledge", "skills") for e in markets.get(key, [])}
    names |= {row["repo"] for row in store.source("skills_sh", {}).get("leaderboard", [])}
    names |= {repo for repos in store.sources(discovery.BENCHMARKS) for repo in repos}
    names |= set(store.source("known", []))
    names |= {repo for repo, _ in marketplaces.MARKETPLACES.values()} | {skillsbench.REPO}
    return {n.lower() for n in names}


async def refresh_trees(store: Store, github: GitHub, repos: list[str], progress: Progress) -> None:
    """List the files of every repository whose latest commit changed since last time.

    Those read longest ago go first, so a run with a small budget still gets round to all.
    """
    found = []
    for name in repos:
        row = store.repo(name)
        head = row["meta"]["defaultBranchRef"]["target"]["oid"]
        if row["tree"] is None or row["head"] != head:
            found.append((row["tree_at"], name, head))
    changed = [(name, head) for _, name, head in sorted(found, key=lambda item: item[0])]
    done = 0

    async def one(name: str, head: str) -> None:
        nonlocal done
        body = await github.rest(f"/repos/{name}/git/trees/{head}", {"recursive": "1"})
        store.put_tree(name, head, relevant_files((body or {}).get("tree", [])))
        done += 1
        if done % 25 == 0:
            progress("Listing files", done, len(changed))

    results = await asyncio.gather(*(one(*c) for c in changed), return_exceptions=True)
    spent = sum(isinstance(r, BudgetSpent) for r in results)
    failed = [r for r in results if isinstance(r, Exception) and not isinstance(r, BudgetSpent)]
    if spent:
        log.warning("call budget reached: %d repositories keep their previous file list", spent)
    if failed:
        log.warning("%d file lists failed, first error: %s", len(failed), failed[0])


def relevant_files(tree: list[dict]) -> list[list]:
    """[path, hash, size, scripts] for the files that matter.

    ``scripts`` is how many programs sit in a skill's folder, which Claude may run.
    """
    blobs = [item for item in tree if item["type"] == "blob"]
    scripts = sorted(item["path"] for item in blobs if SCRIPT.search(item["path"]))
    rows = []
    for item in blobs:
        path = item["path"]
        if SKIP.search(path) or not any(p.search(path) for p in (SKILL_FILE, README, BENCHMARK, PROMPTS)):
            continue
        count = 0
        if SKILL_FILE.search(path) and "/" in path:
            folder = path.rpartition("/")[0] + "/"
            count = bisect_left(scripts, folder + "\U0010ffff") - bisect_left(scripts, folder)
        rows.append([path, item["sha"], item.get("size", 0), count])
    return rows


def files_to_read(tree: list) -> list[tuple[str, int]]:
    """Hash and size of the files worth downloading from one repository."""
    skills = [f for f in tree if SKILL_FILE.search(f[0]) and f[2] < 200_000][:MAX_SKILL_FILES]
    folders = {f[0].rpartition("/")[0] for f in skills}
    # A README is useful at the top level, beside a skill, or at the root of a plugin.
    homes = {""} | folders | {re.sub(r"/skills/[^/]+$", "", f) for f in folders}
    readmes = [f for f in tree if README.search(f[0]) and f[2] < 400_000 and f[0].rpartition("/")[0] in homes]
    benchmarks = [f for f in tree if BENCHMARK.search(f[0]) and f[2] < 2_000_000][:150]
    prompts = [f for f in tree if PROMPTS.search(f[0]) and f[2] < 400_000][:MAX_SKILL_FILES]
    return [(sha, size) for _, sha, size, *_ in skills + readmes[:MAX_SKILL_FILES] + benchmarks + prompts]


async def refresh_blobs(store: Store, github: GitHub, repos: list[str], progress: Progress) -> None:
    """Download the contents of files not seen before, many per request."""
    wanted: dict[str, tuple[str, int]] = {}
    for name in repos:
        tree = (store.repo(name) or {}).get("tree")
        if tree:
            for sha, size in files_to_read(tree):
                wanted.setdefault(sha, (name, size))
    missing = store.missing_blobs(wanted)
    batches: list[list[str]] = [[]]
    weight = 0
    for sha in sorted(missing, key=lambda s: wanted[s][0]):
        size = wanted[sha][1]
        if len(batches[-1]) >= 60 or weight + size > 900_000:
            batches.append([])
            weight = 0
        batches[-1].append(sha)
        weight += size
    done = 0

    async def one(batch: list[str]) -> None:
        nonlocal done
        by_repo: dict[str, list[str]] = {}
        for sha in batch:
            by_repo.setdefault(wanted[sha][0], []).append(sha)
        parts = []
        for n, (name, shas) in enumerate(by_repo.items()):
            owner, repo = name.split("/")
            objects = " ".join(
                f'b{sha}: object(oid: "{sha}") {{ ... on Blob {{ text isTruncated }} }}' for sha in shas
            )
            parts.append(f"r{n}: repository(owner: {json.dumps(owner)}, name: {json.dumps(repo)}) {{ {objects} }}")
        data = await github.graphql("query {" + "\n".join(parts) + "}")
        rows = []
        for repo_data in (data or {}).values():
            for key, blob in (repo_data or {}).items():
                if blob and blob.get("text") is not None and not blob["isTruncated"]:
                    rows.append((key[1:], blob["text"]))
        store.put_blobs(rows)
        done += len(batch)
        progress("Reading skills", done, len(missing))

    await asyncio.gather(*(one(b) for b in batches if b))


def widely_copied(store: Store, repos: list[str]) -> dict[str, tuple[str, str, str]]:
    """Skills whose past versions are worth knowing: history key -> (repository, path, hash).

    These are the well-known skills whose name turns up in several other repositories,
    and those that share a name with a skill SkillsBench tested.
    """
    listed = {(r["repo"].lower(), r["skill"].lower()) for r in store.source("skills_sh", {}).get("leaderboard", [])}
    markets = store.source("marketplaces", {})
    known = {e["repo"].lower() for key in ("official", "knowledge", "skills") for e in markets.get(key, [])}
    spread: dict[str, set[str]] = {}
    places: dict[str, tuple[str, str, str]] = {}
    tested: set[str] = set()
    for name in repos:
        for path, sha, *_ in (store.repo(name) or {}).get("tree") or []:
            if not SKILL_FILE.search(path):
                continue
            slug = path.lower().split("/")[-2] if "/" in path else ""
            if name.lower() == skillsbench.REPO.lower():
                tested.add(slug)
                continue
            spread.setdefault(slug, set()).add(name.lower())
            if name.lower() in known or (name.lower(), slug) in listed:
                places[history.key(name, path)] = (name, path, sha)

    def wanted(path: str) -> bool:
        slug = path.lower().split("/")[-2] if "/" in path else ""
        return len(spread.get(slug, ())) >= 6 or slug in tested

    return {key: place for key, place in places.items() if wanted(place[1])}


async def refresh_history(store: Store, github: GitHub, repos: list[str], progress: Progress) -> None:
    """Read past versions of widely copied skills that changed since last time."""
    places = widely_copied(store, repos)
    known = {key: rows for key, rows in store.source("history", {}).items() if key in places}
    stale = [(repo, path) for key, (repo, path, sha) in places.items() if key not in known or known[key][0]["sha"] != sha]
    progress("Reading past versions", 0, len(stale))
    for start in range(0, len(stale), 25):
        versions, texts = await history.fetch(github, stale[start : start + 25])
        store.put_blobs(texts.items())
        known |= versions
        store.put_source("history", known)
        progress("Reading past versions", min(start + 25, len(stale)), len(stale))


async def crawl(
    store: Store,
    *,
    deep: bool = True,
    budget: int | None = None,
    max_age: float = 6 * 3600,
    search_minutes: float | None = None,
    known: list[str] = (),
    progress: Progress = lambda stage, done, total: None,
    token: str | None = None,
) -> None:
    """Renew the store. ``known`` names repositories an earlier scan found, so that an empty
    store does not depend on the searches finding them again. ``search_minutes`` limits the
    time spent on code searches, which is mostly waiting."""
    if known:
        store.put_source("known", list(known))
    async with open_session() as session:
        token = token or find_token()
        github = GitHub(session, token, budget=budget)
        web = Web(session)
        if not github.authenticated:
            raise RuntimeError(
                "Scanning needs a GitHub sign-in. Run `gh auth login`, or set GITHUB_TOKEN to a "
                "token with no scopes (public data only)."
            )
        progress("Reading sources", 0, 1)
        await refresh_sources(store, web, github, deep=deep, max_age=max_age)
        if deep:
            await refresh_searches(store, github, max_age=max_age, minutes=search_minutes, progress=progress)
        repos = wanted_repos(store)
        await refresh_meta(store, github, repos, max_age=max_age, progress=progress)
        trusted = trusted_repos(store)
        chosen = [r for r in repos if worth_reading(store, r, trusted)]
        log.info("%d repositories mentioned, %d worth reading", len(repos), len(chosen))
        await refresh_trees(store, github, chosen, progress)
        await refresh_blobs(store, github, chosen, progress)
        store.put_source("chosen", chosen)
        try:
            await refresh_history(store, github, chosen, progress)
        except BudgetSpent:
            log.warning("call budget reached while reading past versions; the next run continues")
        log.info("crawl finished with %d GitHub calls", github.calls)
