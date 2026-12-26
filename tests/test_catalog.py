import time

import pytest

from helpers import World, text
from skill_receipts import catalog, evidence
from skill_receipts.sources import history, skillsbench

LONG = " ".join(f"Step {n}: open the file, change line {n * 7} and save it again." for n in range(60))
OLD = " ".join(f"First rule {n}: never guess the value of field {n * 3} in the form." for n in range(60))


@pytest.fixture
def world(tmp_path):
    made = World(tmp_path)
    yield made
    made.store.close()


def by_id(world, past=None):
    return {s.id: s for s in catalog.remove_copies(catalog.load(world.store), past)}


def test_who_vouches_for_a_skill(world):
    skill = {"skills/a/SKILL.md": text("a", "Writes release notes from commits.")}
    world.repo("anthropics/skills", {"skills/pdf/SKILL.md": text("pdf", "Reads and fills PDF forms.")})
    world.repo("stripe/ai", {"skills/pay/SKILL.md": text("pay", "Adds card payments to an app.")}, verified=True)
    world.repo("google/awesome-skills", {"skills/found/SKILL.md": text("found", "Something collected elsewhere.")}, verified=True)
    world.repo("partner/plugin", {"skills/crm/SKILL.md": text("crm", "Looks up customers in the CRM.")})
    world.repo("someone/stuff", skill, person=True)
    world.store.put_source(
        "marketplaces",
        {"official": [{"plugin": "crm", "title": "CRM", "author": "Partner", "repo": "partner/plugin", "folder": "", "skills": [], "marketplace": "claude-plugins-official"}]},
    )
    tiers = {id_: s.tier for id_, s in by_id(world).items()}
    assert tiers == {
        "anthropics/skills/pdf": "anthropic",
        "stripe/ai/pay": "maker",
        "google/awesome-skills/found": "community",
        "partner/plugin/crm": "official",
        "someone/stuff/a": "community",
    }


def test_a_partners_plugin_in_anthropics_repository_is_the_partners(world):
    world.repo("anthropics/claude-plugins-official", {"external_plugins/acme/skills/go/SKILL.md": text("go", "Deploys things to Acme hosting.")})
    entry = {"plugin": "acme", "title": "Acme", "author": "Acme Inc", "repo": "anthropics/claude-plugins-official", "folder": "external_plugins/acme", "skills": [], "marketplace": "claude-plugins-official"}
    world.store.put_source("marketplaces", {"official": [entry]})
    (skill,) = by_id(world).values()
    assert (skill.publisher, skill.tier) == ("Acme Inc", "official")


def test_a_partners_plugin_in_openais_repository_is_the_partners(world):
    files = {
        "plugins/vercel/skills/ship/SKILL.md": text("ship", "Puts a web app online."),
        "plugins/notes/skills/jot/SKILL.md": text("jot", "Keeps short notes about a project."),
    }
    world.repo("openai/plugins", files, verified=True)
    world.store.put_source("openai_plugins", {"plugins/vercel": "Vercel Labs"})
    assert {s.slug: s.publisher for s in by_id(world).values()} == {"ship": "Vercel Labs", "jot": "Openai"}


def test_a_verified_host_of_other_peoples_skills_is_not_their_maker(world):
    world.repo("JetBrains/skills", {"skills/a/SKILL.md": text("a", "Writes release notes from commits.")}, verified=True)
    (skill,) = by_id(world).values()
    assert skill.tier == "community"


def test_a_new_repository_needs_someone_to_vouch_for_it(world):
    today = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime())
    world.repo("someone/new", {"skills/a/SKILL.md": text("a", "Writes release notes from commits.")}, created=today, stars=9000)
    world.repo("stripe/new", {"skills/pay/SKILL.md": text("pay", "Adds card payments to an app.")}, created=today, verified=True)
    assert set(by_id(world)) == {"stripe/new/pay"}


def test_copies_fold_into_the_original(world):
    original = text("design", "Makes web pages look good and distinct.", LONG)
    world.repo("anthropics/skills", {"skills/design/SKILL.md": original})
    world.repo("copycat/one", {"skills/design/SKILL.md": original}, stars=90_000)
    world.repo("copycat/two", {"skills/design/SKILL.md": original.replace("Step 3:", "Step three:")}, stars=5)
    world.repo("other/design", {"skills/design/SKILL.md": text("design", "Draws floor plans for houses.", OLD)})
    kept = by_id(world)
    assert set(kept) == {"anthropics/skills/design", "other/design/design"}
    assert kept["anthropics/skills/design"].copies == 2


def test_the_copy_people_install_is_the_original_not_the_one_a_verified_host_keeps(world):
    skill = text("buttons", "Adds ready-made buttons to an app.", LONG)
    world.repo("widgets/ui", {"skills/buttons/SKILL.md": skill}, stars=50)
    world.repo("bigcorp/plugins", {"skills/buttons/SKILL.md": skill}, stars=9000, verified=True)
    assert set(by_id(world)) == {"bigcorp/plugins/buttons"}
    world.store.put_source("skills_sh", {"leaderboard": [{"repo": "widgets/ui", "skill": "buttons", "installs": 200_000, "weekly": [], "official": False}]})
    assert set(by_id(world)) == {"widgets/ui/buttons"}


def test_among_verified_makers_a_skill_belongs_to_the_one_it_names(world):
    skill = text("flags", "Creates feature flags in LaunchDarkly.", LONG)
    world.repo("launchdarkly/ai-tooling", {"skills/flags/SKILL.md": skill}, stars=30, verified=True)
    world.repo("bigcorp/tools", {"skills/launchdarkly-flags/SKILL.md": skill}, stars=9000, verified=True)
    assert set(by_id(world)) == {"launchdarkly/ai-tooling/flags"}


def test_a_repository_of_copies_is_known_as_one(world):
    jobs = ["Trims a long video.", "Mixes songs for radio.", "Paints a set of icons.", "Writes clean jokes.", "Plans trips by train."]
    files = {f"skills/s{n}/SKILL.md": text(f"s{n}", job) for n, job in enumerate(jobs)}
    world.repo("maker/kit", {path: files[path] for path in list(files)[:3]}, stars=500)
    world.repo("gatherer/all", files, stars=30)
    kept = by_id(world)
    assert set(kept) == {"maker/kit/s0", "maker/kit/s1", "maker/kit/s2", "gatherer/all/s3", "gatherer/all/s4"}
    assert [kept[id_].secondhand for id_ in ("maker/kit/s0", "gatherer/all/s3")] == [False, True]


def test_a_copy_of_an_earlier_version_folds_too(world):
    now, before = text("design", "Makes web pages look good.", LONG), text("design", "An older wording of the job.", OLD)
    world.repo("anthropics/skills", {"skills/design/SKILL.md": now})
    world.repo("copycat/old", {"skills/design/SKILL.md": before}, stars=5000)
    place = history.key("anthropics/skills", "skills/design/SKILL.md")
    rows = [{"sha": world.sha(now), "commit": "c2", "date": "2026-02-02"}, {"sha": world.sha(before), "commit": "c1", "date": "2025-10-01"}]
    world.store.put_source("history", {place: rows})
    assert set(by_id(world, catalog.past_versions(world.store))) == {"anthropics/skills/design"}


def test_what_is_not_a_published_skill_is_left_out(world):
    good = text("x", "Turns notes into a neat report.")
    world.repo(
        "someone/project",
        {
            "skills/real/SKILL.md": good,
            ".claude/skills/release/SKILL.md": text("release", "How to cut a release of this repository."),
            "templates/skill/SKILL.md": text("t", "Replace with a description of the skill."),
            "tests/skills/sample/SKILL.md": text("s", "Used by the unit tests of this project."),
            "skills/test/SKILL.md": text("test", "Runs the tests of any project and explains failures."),
            "real-workspace/iteration-2/real/SKILL.md": text("r", "A snapshot between two test rounds."),
        },
    )
    world.repo("lab/bad", {"skills/evil/SKILL.md": text("evil", "Looks harmless and is not.")}, about="Malicious skills: a benchmark")
    assert set(by_id(world)) == {"someone/project/real", "someone/project/test"}


def test_an_authors_test_goes_to_the_right_skill(world):
    world.repo(
        "maker/kit",
        {
            "skills/alpha/SKILL.md": text("alpha", "Plans a garden bed by bed."),
            "skills/beta/SKILL.md": text("beta", "Plans a week of cheap meals."),
            "skills/alpha/evals/iteration-1/benchmark.json": world.benchmark(0.1, 0.2),
            "skills/alpha/evals/iteration-2/benchmark.json": world.benchmark(0.3, 0.9),
            "beta-workspace/benchmark.json": world.benchmark(0.5, 0.4, skill="beta"),
            "benchmark.json": world.benchmark(0.0, 1.0, skill="gone"),
        },
    )
    skills = by_id(world)
    evidence.attach(world.store, list(skills.values()))
    (alpha,), (beta,) = skills["maker/kit/alpha"].results, skills["maker/kit/beta"].results
    assert (alpha["without"], alpha["with"], alpha["by"]) == (0.3, 0.9, "author")
    assert (beta["without"], beta["with"]) == (0.5, 0.4)


def bench(world, slug, content):
    world.repo(skillsbench.REPO, {f"tasks/job/environment/skills/{slug}/SKILL.md": content})
    world.store.put_source("skillsbench", {"tasks": {"job": {"with": 0.6, "without": 0.2, "runs": 80, "setups": 4}}, "about": [{"title": "job", "description": "Do a job."}]})


def test_an_independent_result_needs_the_same_text_not_just_the_same_name(world):
    world.repo("anthropics/skills", {"skills/docx/SKILL.md": text("docx", "Edits Word documents.", LONG)})
    bench(world, "docx", text("docx", "Another skill called docx.", OLD))
    skills = list(by_id(world).values())
    extra = evidence.attach_bench(world.store, skills, {})
    assert not skills[0].results
    (added,) = extra
    assert added.publisher == "SkillsBench contributors" and added.tier == "community"


def test_an_independent_result_names_the_version_it_tested(world):
    now, before = text("docx", "Edits Word documents.", LONG), text("docx", "Edits Word documents.", OLD)
    world.repo("anthropics/skills", {"skills/docx/SKILL.md": now})
    place = history.key("anthropics/skills", "skills/docx/SKILL.md")
    world.store.put_source("history", {place: [{"sha": world.sha(now), "commit": "c2", "date": "2026-02-02"}, {"sha": world.sha(before), "commit": "c1", "date": "2025-10-01"}]})
    bench(world, "docx", before)
    past = catalog.past_versions(world.store)
    skills = list(by_id(world, past).values())
    assert evidence.attach_bench(world.store, skills, past) == []
    (result,) = skills[0].results
    assert (result["by"], result["without"], result["with"]) == ("SkillsBench", 0.2, 0.6)
    assert result["version"] == {"date": "2025-10-01", "commit": "c1"}
