import asyncio
import time

import pytest

from helpers import World, text
from skill_receipts import crawl
from skill_receipts.net import BudgetSpent, GitHub, Refused
from skill_receipts.sources import discovery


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


class FakeSearch:
    """Answers a number of code searches, then refuses, or takes forever."""

    def __init__(self, answers, then="refuse", refuse=()):
        self.left = answers
        self.then = then
        self.refuse = refuse
        self.tried = 0
        self.asked = []

    async def search(self, kind, query, *, pages=1):
        self.tried += 1
        if self.tried in self.refuse or (not self.left and self.then == "refuse"):
            raise Refused("GitHub kept refusing /search/code")
        if not self.left:
            await asyncio.sleep(60)
        self.left -= 1
        self.asked.append(query)
        return 1, [{"repository": {"full_name": f"someone/found-{len(self.asked)}"}}]


def search(world, github, **limits):
    options = {"max_age": 3600, "minutes": None, "progress": lambda *a: None} | limits
    asyncio.run(crawl.refresh_searches(world.store, github, **options))


def test_when_github_stops_answering_the_next_run_goes_on_there(world):
    first, second = FakeSearch(answers=3), FakeSearch(answers=1000)
    search(world, first)
    assert first.tried == 6, "three refusals in a row are enough"
    assert crawl.wanted_repos(world.store)[-3:] == ["someone/found-1", "someone/found-2", "someone/found-3"]
    search(world, second)
    everything = len(discovery.code_searches(None))
    assert len(second.asked) == everything - 3
    assert len({*first.asked, *second.asked}) == everything, "every search was answered once"


def test_a_refused_search_does_not_stop_the_others(world):
    first, second = FakeSearch(answers=1000, refuse=(1, 2, 7)), FakeSearch(answers=1000)
    search(world, first)
    assert len(first.asked) == len(discovery.code_searches(None)) - 3
    search(world, second)
    assert len(second.asked) == 3, "only those are asked again"


def test_code_searches_stop_when_the_time_is_up(world):
    started = time.monotonic()
    search(world, FakeSearch(answers=2, then="wait"), minutes=0.005)
    assert time.monotonic() - started < 10
    assert len(world.store.sources(discovery.BENCHMARKS)) == 2


def test_what_was_asked_longest_ago_is_asked_first(world):
    first, second = FakeSearch(answers=1000), FakeSearch(answers=1000)
    search(world, first)
    names = list(discovery.code_searches(None))
    query = dict(zip(names, first.asked))
    renewed = [names[2], names[0], names[1]]
    for name in renewed:
        time.sleep(0.02)
        world.store.put_source(name, [])
    search(world, second, max_age=0)
    assert second.asked[-3:] == [query[name] for name in renewed]


def test_a_search_with_too_many_answers_is_split():
    class Many:
        async def search(self, kind, query, *, pages=1):
            low, high = (int(n) for n in query.rpartition("size:")[2].split(".."))
            return (high - low) * 10, [{"repository": {"full_name": f"a/{low}"}}, {"repository": {"full_name": "a/same"}}]

    assert asyncio.run(discovery.repos_with_benchmarks(Many(), 1, 200)) == ["a/1", "a/same", "a/101"]


def test_small_repositories_with_benchmarks_and_those_read_before_are_read(world):
    world.store.put_source(f"{discovery.BENCHMARKS}:1-1500", ["Some/Tested"])
    world.store.put_source(f"{discovery.SUBJECT}:godot", ["some/other"])
    world.store.put_source("known", ["some/Known"])
    trusted = crawl.trusted_repos(world.store)
    assert {"some/tested", "some/known"} <= trusted and "some/other" not in trusted


def test_github_calls_stop_at_the_budget():
    github = GitHub(session=None, token="x", budget=0)
    with pytest.raises(BudgetSpent):
        asyncio.run(github.rest("/repos/a/b"))
