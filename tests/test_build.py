"""From a crawl store to the files the site reads."""

import json
import zlib
from pathlib import Path

import numpy as np
import pytest

from helpers import World, text
from skill_receipts import build
from skill_receipts.catalog import Skill


class Stub:
    """Stands in for the language model: a text's vector depends on nothing but its words."""

    id, before_question, dims = "stub", "", 16

    def __init__(self, folder=None):
        pass

    def encode(self, texts):
        out = np.zeros((len(texts), self.dims), np.float32)
        for row, words in zip(out, (t.lower().split() for t in texts)):
            for word in words:
                row[zlib.crc32(word.encode()) % self.dims] += 1
            row /= np.linalg.norm(row) or 1
        return out * 0.4


def skill(id_, description="Builds a report from a folder of notes, and checks it.", **more):
    owner, repo, slug = id_.split("/")
    known = dict(
        repo=f"{owner}/{repo}", listing=f"{owner}/{repo}", path=f"skills/{slug}/SKILL.md", slug=slug, name=slug,
        description=description, body="", stars=100, pushed="2026-05-06", license="MIT", branch="main", publisher=owner,
        tier="community", shelf=1,
    )  # fmt: skip
    return Skill(**known | more)


@pytest.fixture
def built(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "Encoder", Stub)
    world = World(tmp_path)
    world.repo("anthropics/skills", {"skills/pdf/SKILL.md": text("pdf", "Reads PDF files and fills out PDF forms for you.")})
    world.repo("someone/games", {"skills/open-world/SKILL.md": text("Open World", "Lays out open game worlds that players want to explore, with landmarks.")}, stars=25)
    world.repo("nobody/things", {"skills/thing/SKILL.md": text("thing", "Does a thing that nobody in particular asked anyone for.")}, stars=1)
    summary = build.build(world.store, tmp_path / "data")
    world.store.close()
    return summary, tmp_path / "data"


def test_the_files_belong_together(built):
    summary, folder = built
    catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
    situations = json.loads((folder / "situations.json").read_text(encoding="utf-8"))
    assert summary["listed"] == len(catalog["skills"]) == 2
    assert (folder / "vectors.bin").stat().st_size == 2 * Stub.dims
    assert (folder / "phrases.bin").stat().st_size == Stub.dims * sum(len(s["says"]) + len(s["find"]) for s in situations)
    assert json.loads((folder / "version.json").read_text(encoding="utf-8")) == summary
    assert len(list((folder / "skills").iterdir())) == build.SHARDS


def test_a_little_known_skill_is_listed_if_people_ask_for_what_it_does(built):
    _, folder = built
    catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
    slugs = [row[catalog["fields"].index("slug")] for row in catalog["skills"]]
    assert "open-world" in slugs, "25 stars, but it fits a known need"
    assert "thing" not in slugs, "one star and nobody vouches for it"


def test_a_receipt_is_in_the_file_the_page_looks_in(built):
    _, folder = built
    key = "someone/games/open-world"
    shard = json.loads((folder / "skills" / f"{zlib.crc32(key.encode()) % 128}.json").read_text(encoding="utf-8"))
    assert shard[key]["path"] == "skills/open-world/SKILL.md"


def test_every_situation_is_complete():
    path = Path(build.__file__).parent / "data" / "situations.json"
    situations = json.loads(path.read_text(encoding="utf-8"))
    ids = [s["id"] for s in situations]
    said = [phrase for s in situations for phrase in s["says"]]
    assert len(set(ids)) == len(ids)
    assert len(set(said)) == len(said), "one phrase cannot mean two things"
    from skill_receipts.topics import HINTS

    for s in situations:
        assert s["means"] and s["says"] and s["find"], s["id"]
        assert s["cat"] in HINTS, s["id"]
        assert s.get("or", s["id"]) in ids, s["id"]


def test_what_a_skill_is_not_for_is_left_out():
    assert build.purpose("Designs arenas. NOT for puzzle or node.js games. Use it often.") == "Designs arenas.  . Use it often."
    assert build.purpose("Works well for notes.") == "Works well for notes."


def test_evidence_is_graded_by_who_measured_it():
    bench = {"by": "SkillsBench", "without": 0.2, "with": 0.5, "scenarios": 4}
    own = {"by": "author", "without": 0.2, "with": 0.9, "scenarios": 4}
    assert build.grade(skill("a/b/c", results=[own, bench])) == 4
    assert build.headline(skill("a/b/c", results=[own, bench])) is bench
    assert build.grade(skill("a/b/c", results=[own])) == 3
    assert build.grade(skill("a/b/c", claims=["Saves an hour."])) == 2
    assert build.grade(skill("a/b/c", sh_installs=20_000)) == 1
    assert build.grade(skill("a/b/c")) == 0


def test_a_test_that_shows_harm_counts_against_a_skill():
    def result(with_):
        return [{"by": "author", "without": 0.5, "with": with_, "scenarios": 5}]

    worse, plain, better = (build.prior(skill("a/b/c", tier="maker", results=r)) for r in (result(0.3), [], result(0.9)))
    assert worse < plain < better


def test_no_repository_fills_the_list():
    many = [skill(f"one/big/skill-{n}", stars=50_000, shelf=40) for n in range(40)]
    proven = skill("one/big/proven", stars=50_000, shelf=41, results=[{"by": "author", "without": 0.1, "with": 0.9, "scenarios": 3}])
    listed = build.select([*many, proven])
    assert proven in listed
    assert 0 < len(listed) < 20


def test_names_of_products_are_told_from_words():
    said = ["Works with Godot scenes.", "Exports from Godot quickly.", "A scene in Godot is a tree.", "Every scene has a Report in it.", "It writes a report. The report is short."]
    assert build.product_names([skill(f"a/b/s{n}", line) for n, line in enumerate(said)]) == ["Godot"]
