"""GitHub searches that find skills no directory lists, and benchmark files."""

from __future__ import annotations

from functools import partial
from typing import Awaitable, Callable

from ..net import GitHub

REPO_TOPICS = [
    "claude-skills", "claude-code-skills", "agent-skills", "claude-skill", "agent-skill",
    "claude-code-skill", "skills-sh", "claude-code-plugin", "claude-plugin", "skill-md",
]

# One search per kind of help a person might ask for. Without these the catalog would
# cover little beyond software development.
SUBJECTS = [
    # games
    '"game design"', '"open world" game', '"level design" game', '"game feel"', '"game balance"',
    "godot", "unity gameplay", "unreal engine", "roblox", "phaser game", "threejs game",
    '"procedural generation"', '"pixel art"', '"game economy"', '"playtest"', "minecraft mod",
    # web, mobile, back end
    "react components", "nextjs", "vue composables", "svelte", "tailwind", "accessibility wcag",
    '"landing page"', '"core web vitals"', "swiftui", "jetpack compose", "flutter", '"react native"',
    "fastapi", "django", "rails", '"spring boot"', "golang", "rust", "graphql", "postgres",
    '"api design"', "laravel", "wordpress", "shopify", "browser extension",
    # quality and operations
    '"code review"', "debugging root cause", '"test driven"', "playwright", "refactoring",
    '"legacy code"', '"git worktree"', "docker", "kubernetes", "terraform", '"github actions"',
    '"incident response"', "observability", '"penetration testing"', '"threat model"', '"smart contract"',
    # data, AI, science
    "pandas", '"data visualization"', "sql query optimization", "dashboard metrics", '"machine learning"',
    '"prompt engineering"', '"mcp server"', '"rag" retrieval', "bioinformatics", '"literature review"',
    '"academic paper"', "statistics hypothesis", "chemistry", "latex",
    # writing, marketing, business
    "copywriting", '"blog post"', '"social media"', "newsletter", '"youtube script"', "screenplay",
    '"novel" fiction writing', "humanize writing", "translation localization", '"technical writing"',
    '"seo audit"', '"email marketing"', '"brand voice"', '"pitch deck"', '"financial model"', "bookkeeping",
    '"contract review"', '"cold email"', '"customer support"', '"product requirements"', '"user research"',
    '"meeting notes"', '"project management"', '"job interview"', "resume", '"competitive analysis"',
    # learning, life, media, hardware
    '"lesson plan"', "flashcards", "tutor student", '"language learning"', '"meal plan"', "recipe",
    "workout", '"travel itinerary"', '"personal finance"', '"wedding"', "obsidian", "notion",
    '"email triage"', "ffmpeg", "remotion", "podcast", '"music production"', '"image generation"',
    "blender", "cad openscad", "arduino", '"home assistant"', "excel spreadsheet", "powerpoint slides",
    '"logo design"', '"interior design"', "photography",
]

# GitHub returns at most 1,000 results per query, so benchmark files are searched in
# slices by file size. A slice that is still too big is split in half.
BENCHMARK_QUERY = '"without_skill" "with_skill" "pass_rate" filename:benchmark.json'
SIZES = [0, 1500, 3000, 5000, 6500, 8000, 10_000, 12_000, 15_000, 18_000, 23_000, 30_000, 60_000, 384_000]

# What the answers to code searches are stored under, followed by a colon and the search.
BENCHMARKS = "benchmarks"
SUBJECT = "subject"


async def fetch_topics(github: GitHub) -> list[str]:
    found: dict[str, None] = {}
    for topic in REPO_TOPICS:
        _, items = await github.search("repositories", f"topic:{topic}", pages=5, sort="stars")
        found.update(dict.fromkeys(i["full_name"] for i in items))
    return list(found)


def code_searches(github: GitHub) -> dict[str, Callable[[], Awaitable[list[str]]]]:
    """Every code search by the name its answer is stored under."""
    slices = {f"{BENCHMARKS}:{low + 1}-{high}": (low + 1, high) for low, high in zip(SIZES, SIZES[1:])}
    return {name: partial(repos_with_benchmarks, github, *sizes) for name, sizes in slices.items()} | {
        f"{SUBJECT}:{subject}": partial(repos_about, github, subject) for subject in SUBJECTS
    }


async def repos_about(github: GitHub, subject: str) -> list[str]:
    _, items = await github.search("code", f"{subject} filename:SKILL.md")
    return _repos(items)


async def repos_with_benchmarks(github: GitHub, low: int, high: int) -> list[str]:
    """Repositories holding pass rates measured with and without a skill, in files of this size."""
    total, items = await github.search("code", f"{BENCHMARK_QUERY} size:{low}..{high}", pages=10)
    if total > 1000 and high - low > 50:
        middle = (low + high) // 2
        halves = [await repos_with_benchmarks(github, *half) for half in ((low, middle), (middle + 1, high))]
        return list(dict.fromkeys(halves[0] + halves[1]))
    return _repos(items)


def _repos(items: list[dict]) -> list[str]:
    return list(dict.fromkeys(item["repository"]["full_name"] for item in items))
