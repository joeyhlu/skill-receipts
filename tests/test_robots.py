from skill_receipts.robots import Robots

SKILLS_SH = """User-Agent: *
Allow: /
Disallow: /internal/
Disallow: /search
Disallow: /api/
"""


def test_longest_rule_wins_even_when_allow_comes_first():
    robots = Robots(SKILLS_SH, "SkillCatalogBot")
    assert robots.allows("https://skills.sh/")
    assert robots.allows("https://skills.sh/official")
    assert not robots.allows("https://skills.sh/api/v1/skills")
    assert not robots.allows("https://skills.sh/search?q=pdf")


def test_named_group_beats_the_wildcard_group():
    text = "User-agent: *\nDisallow: /\n\nUser-agent: skillcatalogbot\nDisallow: /private"
    robots = Robots(text, "SkillCatalogBot")
    assert robots.allows("https://example.com/public")
    assert not robots.allows("https://example.com/private/page")
    assert not Robots(text, "OtherBot").allows("https://example.com/public")


def test_wildcards_and_end_anchor():
    robots = Robots("User-agent: *\nDisallow: /*.json$\nAllow: /open.json$", "x")
    assert not robots.allows("https://example.com/data/file.json")
    assert robots.allows("https://example.com/data/file.json.html")
    assert robots.allows("https://example.com/open.json")


def test_empty_file_and_empty_disallow_allow_everything():
    assert Robots("", "x").allows("https://example.com/anything")
    assert Robots("User-agent: *\nDisallow:", "x").allows("https://example.com/anything")
