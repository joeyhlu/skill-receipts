"""Reads SKILL.md files, README files and example prompts."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml

YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
FRONT = re.compile(r"\A﻿?\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


def skill_file(text: str) -> dict | None:
    """Name and description from a SKILL.md, or None if it has no usable frontmatter."""
    found = FRONT.match(text)
    if not found:
        return None
    fields = _frontmatter(found[1])
    description = plain(fields.get("description"))
    if len(description) < 15:
        return None
    return {
        "name": plain(fields.get("name"))[:80],
        "description": description,
        "body": text[found.end() :],
    }


def _frontmatter(block: str) -> dict:
    """Parse YAML. Many authors leave a colon unquoted, so fall back to reading lines."""
    try:
        data = yaml.load(block, Loader=YAML_LOADER)
        if isinstance(data, dict):
            return data
    except yaml.YAMLError:
        pass
    fields: dict[str, str] = {}
    key = None
    for line in block.splitlines():
        top = re.match(r"([A-Za-z][\w-]*):\s?(.*)$", line)
        if top:
            key = top[1].lower()
            fields[key] = "" if top[2].strip() in (">", "|", ">-", "|-", ">+", "|+") else top[2]
        elif key and line.strip():
            fields[key] += " " + line.strip()
    return {k: v.strip().strip("\"'") for k, v in fields.items()}


def plain(value: Any) -> str:
    """One line of readable text: no HTML tags, Markdown marks or runs of whitespace."""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"<[^>]{1,80}>", " ", value)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text) if re.search(r"[*`]", text) else text
    return re.sub(r"\s+", " ", text).strip()


# Claims --------------------------------------------------------------------------------
#
# A claim is a sentence in a README that reports what the skill changed. Wrongly calling
# something a result is worse than missing one, so a sentence has to show three things:
# a figure, an effect on the assistant's work, and what the figure is compared with.

FIGURE = re.compile(
    r"(?!0\s?%)\b\d+(?:\.\d+)?\s?(?:%|percent\b|pp\b|points\b|percentage points)"
    r"|\d+(?:\.\d+)?\s?[x×](?!\w)"
    r"|\bfrom \d[\d,.]*\s?\w* to \d[\d,.]*",
    re.I,
)
EFFECT = re.compile(
    r"\b(tokens?|accuracy|pass(?:es|ed)?|pass[- ]rate|score[sd]?|success|time|faster|quicker|costs?|cheaper|"
    r"tool calls|context|errors?|mistakes|win rate|won|reward|correct|completed?|quality)\b",
    re.I,
)
CONTRAST = re.compile(
    r"\b(?:with(?:out)? (?:the |this |any )?skills?\b|with(?:out)? it\b|without \w[\w-]* (?:skill|installed)|"
    r"no[- ]skill\b|skill[- ]off\b|baseline\b(?! file)|unguided\b|unaided\b|"
    r"(?:versus|vs\.?|than|compared (?:to|with)|against|over) (?:a |an |the )?"
    r"(?:plain|vanilla|stock|bare|raw|default|baseline|control|unassisted|no)\b)",
    re.I,
)
NOT_A_RESULT = re.compile(
    r"\b(must|should|aim for|target\w*|at least|at most|no more than|goal|threshold|coverage|estimat\w+|"
    r"expect\w*|projected|pending|hypothe\w+|would|could|might|if you|e\.g\.|et al|paper|not claiming|"
    r"v\d+\.\d+(?:\.\d+)?|previous version|typically|roughly speaking)\b|\?$",
    re.I,
)


def claims(readme: str, limit: int = 2) -> list[str]:
    """Sentences in which the author reports what using the skill changed."""
    text = re.sub(r"```.*?```|~~~.*?~~~", "\n\n", readme, flags=re.S)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)|\[!\[.*?\]\(.*?\)\]\([^)]*\)", " ", text)
    found: list[str] = []
    for paragraph in _paragraphs(text):
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9*\"“])", paragraph):
            sentence = plain(sentence)
            if (
                40 <= len(sentence) <= 300
                and sentence[0].isupper()
                and re.search(r"[.!)”\"]$", sentence)
                and not sentence.endswith("vs.")
                and all(pattern.search(sentence) for pattern in (FIGURE, EFFECT, CONTRAST))
                and not NOT_A_RESULT.search(sentence)
                and sentence not in found
            ):
                found.append(sentence)
    return found[:limit]


def _paragraphs(text: str) -> list[str]:
    """Join wrapped lines. A heading, list item, quote or table row starts afresh."""
    out: list[str] = []
    fresh = True
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("|", "#", "http", "---", "===")):
            fresh = True
            continue
        item = re.match(r"(?:[-*+>]|\d+[.)])\s+", line)
        if fresh or item:
            out.append(line[item.end() :] if item else line)
        else:
            out[-1] += " " + line
        fresh = False
    return out


# Example prompts -------------------------------------------------------------------------


def prompts(text: str, limit: int = 3) -> list[str]:
    """Requests the author tests the skill with, from an evals.json file."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    rows = data.get("evals") if isinstance(data, dict) else data
    out: list[str] = []
    for row in rows if isinstance(rows, list) else []:
        prompt = plain(row.get("prompt") or row.get("query")) if isinstance(row, dict) else ""
        if 20 <= len(prompt) <= 320 and prompt not in out:
            out.append(prompt)
    return sorted(out, key=len)[:limit]
