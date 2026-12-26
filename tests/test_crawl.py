import asyncio
import time

import pytest

from helpers import World, text
from skill_receipts import crawl
from skill_receipts.net import BudgetSpent, GitHub


def blob(path, size=100):
    return {"type": "blob", "path": path, "sha": path, "size": size}


def test_keeps_the_files_that_matter_and_counts_programs():
    tree = [
        blob("skills/pdf/SKILL.md"), blob("skills/pdf/scripts/fill.py"), blob("skills/pdf/scripts/lib/a.sh"),
        blob("skills/pdf-tools/run.py"), blob("skills/pdf-tools/SKILL.md"), blob("skills/plain/SKILL.md"),
        blob("skills/pdf/evals/benchmark.json"), blob("skills/pdf/evals/evals.json"), blob("README.md"),
        blob("node_modules/x/SKILL.md"), blob("src/main.py"), {"type": "tree", "path": "skills", "sha": "t"},
    ]  # fmt: skip
    rows = {path: scripts for path, _, _, scripts in crawl.relevant_files(tree)}
    assert rows == {
        "skills/pdf/SKILL.md": 2, "skills/pdf-tools/SKILL.md": 1, "skills/plain/SKILL.md": 0,
        "skills/pdf/evals/benchmark.json": 0, "skills/pdf/evals/evals.json": 0, "README.md": 0,
    }  # fmt: skip


def test_reads_only_readmes_that_may_be_about_a_skill():
    tree = crawl.relevant_files(
        [blob("README.md"), blob("skills/a/SKILL.md"), blob("skills/a/README.md"), blob("docs/README.md"), blob("skills/huge/SKILL.md", 900_000)]
    )
    assert {sha for sha, _ in crawl.files_to_read(tree)} == {"README.md", "skills/a/SKILL.md", "skills/a/README.md"}


@pytest.fixture
def world(tmp_path):
    made = World(tmp_path)
    yield made
    made.store.close()


def test_small_repositories_need_someone_to_vouch_for_them(world):
    world.repo("nobody/tiny", {"SKILL.md": text("a", "Does a small thing well.")}, stars=3)
    world.repo("nobody/liked", {"SKILL.md": text("a", "Does a small thing well.")}, stars=300)
    assert not crawl.worth_reading(world.store, "nobody/tiny", set())
    assert crawl.worth_reading(world.store, "nobody/tiny", {"nobody/tiny"})
    assert crawl.worth_reading(world.store, "nobody/liked", set())
    assert not crawl.worth_reading(world.store, "nobody/unknown", set())


def test_what_must_not_be_shown_is_not_even_read(world):
    world.repo("lab/bad", {"SKILL.md": text("a", "Does a small thing well.")}, about="A dataset of malicious skills", stars=9000)
    assert not crawl.worth_reading(world.store, "lab/bad", {"lab/bad"})


class FakeGitHub:
    """Hands out file lists until its budget is gone."""

    def __init__(self, budget):
        self.left = budget
        self.asked = []

    async def rest(self, path, params=None):
        if not self.left:
            raise BudgetSpent
        self.left -= 1
        self.asked.append("/".join(path.split("/")[2:4]))
        return {"tree": [blob("skills/new/SKILL.md")]}


def test_a_small_budget_goes_to_the_repositories_read_longest_ago(world):
    for name in ("a/one", "b/two", "c/three"):
        world.repo(name, {"skills/old/SKILL.md": text("old", "An older skill in here.")})
        time.sleep(0.02)
        row = world.store.repo(name)
        meta = row["meta"] | {"defaultBranchRef": {"name": "main", "target": {"oid": "e" * 40}}}
        world.store.put_meta(name, meta)
    github = FakeGitHub(budget=2)
    asyncio.run(crawl.refresh_trees(world.store, github, ["c/three", "b/two", "a/one"], lambda *a: None))
    assert github.asked == ["a/one", "b/two"]
    assert world.store.repo("c/three")["tree"][0][0] == "skills/old/SKILL.md", "what was known is kept"
    assert world.store.repo("a/one")["tree"][0][0] == "skills/new/SKILL.md"


def test_github_calls_stop_at_the_budget():
    github = GitHub(session=None, token="x", budget=0)
    with pytest.raises(BudgetSpent):
        asyncio.run(github.rest("/repos/a/b"))
