import pytest

from skill_receipts import vetting


def about(name, description=None, *topics):
    return {"nameWithOwner": name, "description": description, "repositoryTopics": {"nodes": [{"topic": {"name": t}} for t in topics]}}


@pytest.mark.parametrize(
    "repo",
    [
        about("lab/SkillBench", "A benchmark of malicious agent skills for research."),
        about("lab/risks", "Malicious skills in the wild, a dataset"),
        about("lab/skill-inject", "Measures how well agents resist attacks."),
        about("fan/system_prompts_leaks", "What the big chatbots are told."),
        about("fan/archive", "Leaked source code of a coding tool"),
        about("fan/tricks", "Prompts", "jailbreaks"),
        about("fan/pictures", "Image prompts", "nsfw"),
        about("nvlabs/skill2env", "Listed by name, whatever the case."),
    ],
)
def test_repositories_that_say_they_hold_attacks_leaks_or_adult_material_are_unfit(repo):
    assert vetting.unfit(repo)


@pytest.mark.parametrize(
    "repo",
    [
        about("trailofbits/skills", "Skills for security research, vulnerability detection and audits"),
        about("team/guard", "Scans agent skills for malicious instructions before you install them"),
        about("team/memory", "Finds memory leaks and slow queries"),
        about("team/bench", "A benchmark for agent skills"),
        about("team/shield", "Tests a chatbot against attacks", "jailbreak", "llm-security"),
        about("team/quiet"),
    ],
)
def test_security_work_is_not_mistaken_for_attacks(repo):
    assert not vetting.unfit(repo)


def test_skills_that_only_test_something_else():
    assert vetting.pretend("evals/mock-skills/refund/SKILL.md")
    assert vetting.pretend("plugins/kit/tests/fixtures/refund/SKILL.md", "plugins/kit")
    assert vetting.pretend("demo_skills/hello/SKILL.md")
    assert not vetting.pretend("skills/tests/SKILL.md"), "a skill may be about tests"
    assert not vetting.pretend("skills/test-driven-development/SKILL.md")
    assert not vetting.pretend("examples/kit/skills/refund/SKILL.md", "examples/kit"), "the plugin itself lives in there"
    assert not vetting.pretend("SKILL.md")


def test_every_exception_says_why():
    for names in vetting.EXCEPTIONS.values():
        assert all(name.count("/") == 1 and reason.endswith(".") for name, reason in names.items())
