"""Reads the benchmark files skill authors commit: pass rates with and without the skill.

The common format comes from Anthropic's skill-creator, but authors use several
variations. All of them are reduced to one shape here. Pass rates are recomputed from
the individual runs when a file lists them, so a wrong summary line is not repeated.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

WITH = {"with_skill", "with-skill", "with_skills"}
WITHOUT = {"without_skill", "without-skill", "without_skills", "no_skill", "baseline_no_skill"}


def parse(data: Any) -> dict | None:
    """Reduce a benchmark file to with/without pass rates, or None if it has no such pair."""
    if not isinstance(data, dict):
        return None
    runs = list(_runs(data))
    rates = _rates_from_runs(runs) or _rates_from_summary(data)
    if not rates:
        return None
    with_rate, without_rate = rates
    if not (0 <= with_rate <= 1 and 0 <= without_rate <= 1):
        return None
    scenarios = {r["scenario"] for r in runs}
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    return {
        "skill": _text(meta.get("skill_name") or data.get("skill_name") or data.get("skill")),
        "with": round(with_rate, 4),
        "without": round(without_rate, 4),
        "scenarios": len(scenarios) or _count(meta.get("evals_run")) or None,
        "runs": len(runs) or None,
        "model": _model(meta.get("executor_model") or data.get("model") or data.get("executor_model")),
        "date": _date(meta.get("timestamp") or data.get("generated_at") or data.get("timestamp")),
        "checks": _flipped_checks(runs),
    }


def _runs(data: dict):
    """Yield every run as {scenario, name, skill: bool, rate, checks: [(text, passed)]}."""
    for run in _dicts(data.get("runs")):
        side = _side(run.get("configuration") or run.get("config") or run.get("variant"))
        if side is not None:
            result = run.get("result") if isinstance(run.get("result"), dict) else run
            yield _run(run, side, result, run.get("expectations") or result.get("expectations"))
        else:
            yield from _paired(run)
    for block in _dicts(data.get("evals")) + _dicts(data.get("results")):
        yield from _paired(block)
    for block in _dicts(data.get("configurations")):
        side = _side(block.get("name") or block.get("configuration"))
        if side is not None:
            for result in _dicts(block.get("results")):
                yield _run(result, side, result, result.get("expectations"))


def _paired(block: dict):
    """A block that holds both sides under with_skill and without_skill keys."""
    for key, value in block.items():
        side = _side(key)
        if side is not None and isinstance(value, dict):
            checks = value.get("assertion_results") or value.get("expectations") or value.get("assertions")
            yield _run(block, side, value, checks)


def _run(run: dict, side: bool, result: dict, checks: Any) -> dict | None:
    name = _text(run.get("eval_name") or run.get("name"))
    rate = _rate(result)
    parsed = [
        (_text(c.get("text") or c.get("assertion") or c.get("name") or c.get("description")), c.get("passed"))
        for c in _dicts(checks)
    ]
    parsed = [(t, p) for t, p in parsed if t and isinstance(p, bool)]
    if rate is None and parsed:
        rate = sum(p for _, p in parsed) / len(parsed)
    scenario = run.get("eval_id") if run.get("eval_id") is not None else name
    return {"scenario": str(scenario), "name": name, "skill": side, "rate": rate, "checks": parsed}


def _rate(result: dict) -> float | None:
    value = result.get("pass_rate", result.get("mean_pass_rate"))
    if isinstance(value, dict):
        value = value.get("mean")
    if isinstance(value, str):
        found = re.fullmatch(r"\s*([\d.]+)\s*(%?)\s*", value)
        value = float(found[1]) / (100 if found[2] else 1) if found else None
    if value is None and _is_number(result.get("passed")) and _is_number(result.get("total")) and result["total"]:
        value = result["passed"] / result["total"]
    if not _is_number(value):
        return None
    return value / 100 if 1 < value <= 100 else float(value)


def _rates_from_runs(runs: list[dict]) -> tuple[float, float] | None:
    """Average each scenario first, so a scenario with more repeats does not weigh more.

    Only scenarios run both ways count.
    """
    table: dict[str, dict[bool, list[float]]] = defaultdict(lambda: {True: [], False: []})
    for run in runs:
        if run["rate"] is not None:
            table[run["scenario"]][run["skill"]].append(run["rate"])
    paired = [s for s in table.values() if s[True] and s[False]]
    if not paired:
        return None
    return tuple(
        sum(sum(s[side]) / len(s[side]) for s in paired) / len(paired) for side in (True, False)
    )


def _rates_from_summary(data: dict) -> tuple[float, float] | None:
    for holder in (data.get("run_summary"), data.get("summary"), data.get("aggregate"), data):
        if not isinstance(holder, dict):
            continue
        sides = {_side(k): _rate(v) for k, v in holder.items() if isinstance(v, dict) and _side(k) is not None}
        if sides.get(True) is not None and sides.get(False) is not None:
            return sides[True], sides[False]
    return None


def _flipped_checks(runs: list[dict], limit: int = 5) -> list[str]:
    """Checks that failed without the skill and passed with it, the clearest cases first."""
    seen: dict[tuple[str, str], dict] = {}
    for run in runs:
        for text, passed in run["checks"]:
            row = seen.setdefault(
                (run["scenario"], text), {"text": text, True: [], False: []}
            )
            row[run["skill"]].append(passed)
    flipped = []
    for row in seen.values():
        if row[True] and row[False]:
            gain = sum(row[True]) / len(row[True]) - sum(row[False]) / len(row[False])
            if gain >= 0.5 and sum(row[True]) / len(row[True]) > 0.5:
                flipped.append((gain, row))
    flipped.sort(key=lambda item: -item[0])
    # Authors number their checks ("B2: ...") and repeat them across scenarios.
    texts = dict.fromkeys(re.sub(r"^\W*[A-Z]{1,3}\d{0,2}[a-z]?[:.)]\s+", "", r["text"]) for _, r in flipped)
    return [t if len(t) <= 220 else t[:219].rsplit(" ", 1)[0] + " …" for t in texts if _is_english(t)][:limit]


def _is_english(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c < "\u0250" for c in letters) / len(letters) > 0.9


def _side(value: Any) -> bool | None:
    key = str(value or "").strip().lower().replace(" ", "_")
    return True if key in WITH else False if key in WITHOUT else None


def _dicts(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def _count(value: Any) -> int | None:
    return len(value) if isinstance(value, list) else None


def _model(value: Any) -> str | None:
    """The model that ran the test, unless the author left the template's placeholder in."""
    text = _text(value)
    return text if text and "<" not in text and len(text) < 60 else None


def _date(value: Any) -> str | None:
    found = re.match(r"20\d\d-\d\d-\d\d", _text(value))
    return found[0] if found else None
