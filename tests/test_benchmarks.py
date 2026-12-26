from skill_receipts import benchmarks


def run(scenario, side, rate, checks=()):
    return {
        "eval_id": scenario,
        "configuration": side,
        "result": {"pass_rate": rate},
        "expectations": [{"text": text, "passed": passed} for text, passed in checks],
    }


def test_the_common_format():
    result = benchmarks.parse(
        {
            "metadata": {"skill_name": "pdf", "executor_model": "claude-sonnet", "timestamp": "2026-03-04T10:00:00Z"},
            "runs": [
                run(1, "with_skill", 1.0, [("A1: Fills every field", True), ("Keeps the layout", True)]),
                run(1, "without_skill", 0.5, [("A1: Fills every field", False), ("Keeps the layout", True)]),
                run(2, "with_skill", 0.8),
                run(2, "without_skill", 0.6),
            ],
            # The runs above disagree with this summary, and the runs win.
            "run_summary": {"with_skill": {"pass_rate": {"mean": 1.0}}, "without_skill": {"pass_rate": {"mean": 0.0}}},
        }
    )
    assert (result["with"], result["without"]) == (0.9, 0.55)
    assert (result["scenarios"], result["runs"]) == (2, 4)
    assert (result["skill"], result["model"], result["date"]) == ("pdf", "claude-sonnet", "2026-03-04")
    assert result["checks"] == ["Fills every field"]


def test_repeats_do_not_count_twice_and_unpaired_scenarios_do_not_count():
    result = benchmarks.parse(
        {
            "runs": [
                run(1, "with_skill", 1.0), run(1, "with_skill", 1.0), run(1, "with_skill", 1.0), run(1, "without_skill", 0.0),
                run(2, "with_skill", 0.0), run(2, "without_skill", 0.0),
                run(3, "with_skill", 1.0),
            ]
        }
    )  # fmt: skip
    assert (result["with"], result["without"]) == (0.5, 0.0)


def test_other_layouts_authors_use():
    paired = {"evals": [{"name": "a", "with_skill": {"passed": 3, "total": 4}, "without_skill": {"passed": 1, "total": 4}}]}
    assert (benchmarks.parse(paired)["with"], benchmarks.parse(paired)["without"]) == (0.75, 0.25)
    summary = {"summary": {"with_skill": {"pass_rate": "95%"}, "without_skill": {"pass_rate": 40}}}
    assert (benchmarks.parse(summary)["with"], benchmarks.parse(summary)["without"]) == (0.95, 0.4)


def test_a_drop_is_kept():
    result = benchmarks.parse({"runs": [run(1, "with_skill", 0.2), run(1, "without_skill", 0.7)]})
    assert result["with"] < result["without"]


def test_what_is_not_a_comparison_is_refused():
    assert benchmarks.parse([]) is None
    assert benchmarks.parse({"runs": [run(1, "with_skill", 1.0)]}) is None
    assert benchmarks.parse({"runs": [{"name": "speed", "ms": 12}]}) is None
    assert benchmarks.parse({"summary": {"with_skill": {"pass_rate": 4000}, "without_skill": {"pass_rate": 1}}}) is None


def test_the_templates_placeholder_is_not_a_model():
    data = {"metadata": {"executor_model": "<model-name>"}, "runs": [run(1, "with_skill", 1), run(1, "without_skill", 0)]}
    assert benchmarks.parse(data)["model"] is None
