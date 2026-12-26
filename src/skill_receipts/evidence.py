"""Attaches evidence of impact to skills: tests, benchmarks and authors' claims."""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict

from . import benchmarks, parse
from .catalog import Reader, Skill, overlap, shingles, standing
from .crawl import BENCHMARK, PROMPTS, README
from .sources import history, skillsbench
from .store import Store

log = logging.getLogger(__name__)

NOISE = re.compile(
    r"^(skills?|plugins?|evals?|evaluations?|benchmarks?|results?|workspaces?|baselines?|tests?|runs?|"
    r"iterations?-?\d*|v\d+|docs|\.[\w-]+)$"
)


def attach(store: Store, skills: list[Skill]) -> None:
    """Add the authors' own evidence. A test of an identical copy counts for the original."""
    by_repo: dict[str, list[Skill]] = defaultdict(list)
    for skill in skills:
        for each in (skill, *skill.twins):
            by_repo[each.listing].append(each)
    tested = 0
    for name, shelf in by_repo.items():
        tree = store.repo(name)["tree"]
        tested += _author_tests(store, tree, shelf)
        _readmes_and_prompts(store, tree, shelf)
    for skill in skills:
        for twin in skill.twins:
            if twin.results and not skill.results:
                skill.results = [{**r, "repo": twin.repo} for r in twin.results]
            skill.prompts = skill.prompts or twin.prompts
    log.info("%d skills have the author's own with/without test", tested)


# The author's own tests ------------------------------------------------------------------


def _author_tests(store: Store, tree: list, shelf: list[Skill]) -> int:
    newest: dict[str, tuple] = {}
    for path, sha, *_ in tree:
        if not BENCHMARK.search(path):
            continue
        text = store.blob(sha)
        try:
            result = benchmarks.parse(json.loads(text)) if text else None
        except (json.JSONDecodeError, RecursionError):
            continue
        if not result:
            continue
        skill = owner_of(path, result.pop("skill"), shelf)
        if not skill:
            continue
        rounds = [int(n) for n in re.findall(r"iteration-?(\d+)", path)]
        key = (max(rounds, default=0), result["date"] or "", result["runs"] or 0)
        if skill.id not in newest or key > newest[skill.id][0]:
            newest[skill.id] = (key, skill, {"by": "author", "path": path, **result})
    for _, skill, result in newest.values():
        skill.results.append(result)
    return len(newest)


def owner_of(path: str, named: str, shelf: list[Skill]) -> Skill | None:
    """The skill a benchmark file belongs to, judged by its name and by where it sits."""
    slugs = {s.slug: s for s in shelf} | {_slug(s.name): s for s in shelf}
    if _slug(named) in slugs:
        return slugs[_slug(named)]
    inside = [s for s in shelf if s.folder and path.startswith(s.folder + "/")]
    if inside:
        return max(inside, key=lambda s: len(s.folder))
    if named:
        return None  # It names a skill this repository no longer has.
    for part in reversed(path.lower().split("/")[:-1]):
        part = re.sub(r"-(workspace|evals?|benchmarks?|v\d+)$", "", part)
        if not NOISE.match(part) and part in slugs:
            return slugs[part]
    return shelf[0] if len(shelf) == 1 else None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# README claims and example prompts -------------------------------------------------------


def _readmes_and_prompts(store: Store, tree: list, shelf: list[Skill]) -> None:
    readmes = {p.rpartition("/")[0]: (p, sha) for p, sha, *_ in tree if README.search(p)}
    prompts = {p: sha for p, sha, *_ in tree if PROMPTS.search(p)}
    for skill in shelf:
        for home in _own_folders(skill, len(shelf)):
            if home in readmes and not skill.claims:
                path, sha = readmes[home]
                skill.claims = parse.claims(store.blob(sha) or "")
                skill.readme = path
        for path, sha in prompts.items():
            if skill.folder and path.startswith(skill.folder + "/") or len(shelf) == 1:
                skill.prompts = parse.prompts(store.blob(sha) or "")
                break


def _own_folders(skill: Skill, shelf: int) -> list[str]:
    """Folders whose README is about this one skill, not about a whole collection."""
    homes = [skill.folder]
    if shelf == 1:
        homes.append("")
    return homes


# SkillsBench -----------------------------------------------------------------------------

SAME_TEXT = 0.6  # overlap above which a tested text counts as a version of a published skill


def attach_bench(store: Store, skills: list[Skill], past: dict[str, list[dict]]) -> list[Skill]:
    """Give SkillsBench results to the skills it tested.

    A shared name proves nothing (its ``docx`` is not Anthropic's ``docx``), so the tested
    text is compared with each candidate's current and past versions. Tested skills that
    nobody else publishes are returned as new entries that point at SkillsBench itself.
    """
    by_name: dict[str, list[Skill]] = defaultdict(list)
    for skill in sorted(skills, key=standing):
        for name in {skill.slug, _slug(skill.name)}:
            by_name[name].append(skill)
    extra, matched = [], 0
    for slug, versions in bench_skills(store).items():
        for version in versions:
            wanted = shingles(version["body"])
            home = None
            for skill in (by_name[slug] + [s for s in by_name[_slug(version["name"])] if s.slug != slug])[:12]:
                if overlap(wanted, shingles(skill.body)) > SAME_TEXT:
                    home, tested = skill, None
                    break
                older = [
                    (overlap(wanted, shingles(v["body"])), v)
                    for v in past.get(history.key(skill.listing, skill.path), [])
                ]
                score, best = max(older, key=lambda item: item[0], default=(0, None))
                if score > SAME_TEXT:
                    home, tested = skill, best
                    break
            if home:
                matched += 1
                if not any(r["by"] == "SkillsBench" for r in home.results):
                    home.results.append(bench_result(version["tasks"], tested))
            else:
                extra.append(_bench_only(store, slug, version))
    log.info("SkillsBench: %d tested skills matched, %d listed from the benchmark itself", matched, len(extra))
    return extra


def _bench_only(store: Store, slug: str, version: dict) -> Skill:
    meta = store.repo(skillsbench.REPO)["meta"]
    return Skill(
        repo=meta["nameWithOwner"],
        listing=skillsbench.REPO.lower(),
        path=version["path"],
        slug=slug,
        name=version["name"] or slug,
        description=version["description"],
        body=version["body"],
        stars=meta["stargazerCount"],
        pushed=meta["pushedAt"][:10],
        license=(meta["licenseInfo"] or {}).get("spdxId"),
        branch=meta["defaultBranchRef"]["name"],
        publisher="SkillsBench contributors",
        tier="community",
        shelf=1,
        results=[bench_result(version["tasks"], None)],
    )


def bench_skills(store: Store) -> dict[str, list[dict]]:
    """slug -> the versions SkillsBench tested, each with the tasks that used it."""
    row = store.repo(skillsbench.REPO)
    tasks = store.source("skillsbench", {}).get("tasks", {})
    titles = {t["title"]: t for t in store.source("skillsbench", {}).get("about") or []}
    used: dict[str, list[str]] = defaultdict(list)
    files = []
    for path, sha, *_ in row["tree"] if row else []:
        found = skillsbench.SKILL_PATH.match(path)
        if found:
            used[found[1]].append(found[2])
            files.append((found[1], found[2], path, sha))
    out: dict[str, list[dict]] = defaultdict(list)
    read = Reader(store)
    for task, slug, path, sha in files:
        parsed = read(sha)
        if task not in tasks or not parsed:
            continue
        entry = {
            "task": task,
            "about": parse.plain(titles.get(task, {}).get("description", ""))[:240],
            "together": len(used[task]),
            **tasks[task],
        }
        for version in out[slug.lower()]:
            if overlap(shingles(version["body"]), shingles(parsed["body"])) > 0.9:
                version["tasks"].append(entry)
                break
        else:
            out[slug.lower()].append({**parsed, "path": path, "sha": sha, "tasks": [entry]})
    return out


def bench_result(tasks: list[dict], tested: dict | None) -> dict:
    """Average over tasks, each task weighing the same.

    ``tested`` is the past version that was tested, or None if it is the current one.
    """
    count = len(tasks)
    return {
        "by": "SkillsBench",
        "with": round(sum(t["with"] for t in tasks) / count, 4),
        "without": round(sum(t["without"] for t in tasks) / count, 4),
        "runs": sum(t["runs"] for t in tasks),
        "setups": max(t["setups"] for t in tasks),
        "scenarios": count,
        "together": max(t["together"] for t in tasks),
        "version": {"date": tested["date"], "commit": tested["commit"]} if tested else None,
        "tasks": sorted(tasks, key=lambda t: t["without"] - t["with"]),
    }
