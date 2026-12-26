import json

import pytest

from skill_receipts.sources import marketplaces, skills_sh, skillsbench


def page(**values):
    """A page the way Next.js streams it: JSON inside string literals, cut anywhere."""
    text = json.dumps(values)
    parts = [text[:20], text[20:]]
    return "".join(f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>" for part in parts)


def test_leaderboard():
    rows = [
        {"source": "anthropics/skills", "skillId": "pdf", "installs": 9, "weeklyInstalls": [1, 2], "isOfficial": True},
        {"source": "not-on-github", "skillId": "x", "installs": 5},
    ]
    assert skills_sh.parse_leaderboard(page(initialSkills=rows)) == [
        {"repo": "anthropics/skills", "skill": "pdf", "installs": 9, "weekly": [1, 2], "official": True}
    ]


def test_official_makers_and_audits():
    html = page(owners=[{"owner": "Vercel", "repos": [{"repo": "vercel/skills"}]}])
    assert skills_sh.parse_official(html) == {"vercel": ["vercel/skills"]}
    rows = [
        {
            "source": "A/b",
            "skillId": "C",
            "snyk": {"result": {"overall_risk_level": "HIGH"}},
            "agentTrustHub": {"result": {"overall_risk_level": "<script>"}},
            "socket": {"result": {"alertCount": 2}},
        }
    ]
    assert skills_sh.parse_audits(page(initialRows=rows)) == {"a/b/c": {"Snyk": "high", "Socket": "2 alerts"}}


def test_a_changed_page_is_an_error_not_an_empty_list():
    with pytest.raises(ValueError, match="changed its pages"):
        skills_sh.parse_leaderboard("<html></html>")


def test_where_a_marketplace_entry_lives():
    assert marketplaces.locate("./plugins/pdf", "anthropics/x") == ("anthropics/x", "plugins/pdf")
    assert marketplaces.locate({"source": "github", "repo": "a/b"}, "z/z") == ("a/b", "")
    assert marketplaces.locate({"source": "url", "url": "https://github.com/a/b.git"}, "z/z") == ("a/b", "")
    assert marketplaces.locate({"source": "url", "url": "https://gitlab.com/a/b.git"}, "z/z") is None
    assert marketplaces.github_repo("https://github.com.evil.example/a/b") is None


def test_the_developer_named_in_a_plugin_manifest():
    assert marketplaces.developer('{"interface": {"developerName": " Vercel Labs "}}') == "Vercel Labs"
    for broken in (None, "", "{", "[]", "{}", '{"interface": null}', '{"interface": {"developerName": ""}}', '{"interface": {"developerName": 7}}'):
        assert marketplaces.developer(broken) is None


def test_benchmark_rates_compare_each_setup_with_itself():
    rows = ["task,harness,model,mode,status_for_analysis"]
    # A strong model ran often with skills, a weak one mostly without. Pooled, the skill
    # would look helpful. Compared like with like, it changes nothing.
    rows += ["t,h,strong,with-skills,pass"] * 4 + ["t,h,strong,without-skills,pass"]
    rows += ["t,h,weak,with-skills,fail"] + ["t,h,weak,without-skills,timeout"] * 4
    rows += ["t,h,alone,with-skills,pass"]
    assert skillsbench.paired_rates("\n".join(rows)) == {"t": {"with": 0.5, "without": 0.5, "runs": 10, "setups": 2}}
