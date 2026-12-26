from types import SimpleNamespace

import numpy as np

from skill_receipts import topics
from test_build import Stub
from skill_receipts.embed import to_bytes


def test_keywords_point_to_a_topic():
    assert topics.hint("godot-levels", "Design game levels in Godot.")[0] == "games"
    assert topics.hint("invoice-helper", "Send an invoice and track taxes.")[0] == "finance"
    assert topics.hint("thing", "Does it.") == (None, 0)


def test_learns_from_the_examples_and_keeps_what_was_filed_by_hand():
    about = {
        "godot": "Build game levels, sprites and npcs in Godot for a game.",
        "unity": "Unity game physics, tilemaps, sprites and player characters.",
        "tax": "Prepare a tax return, invoices and accounting for a budget.",
        "books": "Bookkeeping, invoices, tax and accounting for a small firm.",
        "arena": "Shape an arena where players of a game meet.",
        "frontend-design": "Invoices, tax, accounting.",
    }
    skills = [SimpleNamespace(id=f"a/b/{slug}", slug=slug, description=text) for slug, text in about.items()]
    skills[-1].id = "anthropics/skills/frontend-design"
    situations = [
        {"cat": "games", "find": ["game level design"], "says": ["my game is boring"]},
        {"cat": "finance", "find": ["invoice and tax"], "says": ["i hate taxes"]},
    ]
    said = [t for s in situations for t in (*s["find"], *s["says"])]
    rows = to_bytes(Stub().encode([*about.values(), *said]))
    filed = topics.assign(skills, list(about.values()), rows[: len(about)], situations, dict(zip(said, rows[len(about) :])))
    assert [first for first, _ in filed[:5]] == ["games", "games", "finance", "finance", "games"]
    assert filed[5] == ("design", "web"), "data/topics.json settles this one, whatever its words are"


def test_every_topic_the_site_names_has_keywords():
    from pathlib import Path
    import re

    source = (Path(__file__).parents[1] / "site" / "js" / "receipt.js").read_text(encoding="utf-8")
    block = re.search(r"TOPICS = \{(.*?)\};", source, re.S).group(1)
    assert set(re.findall(r"(\w+):", block)) == set(topics.HINTS)
