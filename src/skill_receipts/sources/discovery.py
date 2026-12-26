"""GitHub searches that find skills no directory lists, and benchmark files."""

from __future__ import annotations

import logging

from ..net import GitHub

log = logging.getLogger(__name__)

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
SIZE_LIMIT = 384_000


async def fetch_topics(github: GitHub) -> list[str]:
    found: dict[str, None] = {}
    for topic in REPO_TOPICS:
        _, items = await github.search("repositories", f"topic:{topic}", pages=5, sort="stars")
        found.update(dict.fromkeys(i["full_name"] for i in items))
    return list(found)


async def fetch_subjects(github: GitHub) -> dict[str, list[str]]:
    out = {}
    for subject in SUBJECTS:
        _, items = await github.search("code", f"{subject} filename:SKILL.md")
        out[subject] = list(dict.fromkeys(i["repository"]["full_name"] for i in items))
        log.info("subject %s: %d repositories", subject, len(out[subject]))
    return out


async def fetch_benchmark_repos(github: GitHub) -> list[str]:
    """Repositories holding pass rates measured with and without a skill."""
    found: dict[str, None] = {}

    async def scan(low: int, high: int) -> None:
        query = f"{BENCHMARK_QUERY} size:{low}..{high}"
        total, items = await github.search("code", query, pages=1)
        if total > 1000 and high - low > 50:
            middle = (low + high) // 2
            await scan(low, middle)
            await scan(middle + 1, high)
            return
        if total > 100:
            _, items = await github.search("code", query, pages=10)
        found.update(dict.fromkeys(i["repository"]["full_name"] for i in items))
        log.info("benchmark files of %d to %d bytes: %d", low, high, total)

    edges = [0, 1500, 3000, 5000, 8000, 12000, 18000, 30000, SIZE_LIMIT]
    for low, high in zip(edges, edges[1:]):
        await scan(low + 1, high)
    return list(found)
