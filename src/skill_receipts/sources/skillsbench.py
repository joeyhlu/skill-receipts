"""SkillsBench: an independent benchmark that runs the same tasks with and without skills.

Data: https://huggingface.co/datasets/benchflow/skillsbench-leaderboard (Apache-2.0)
Paper: https://arxiv.org/abs/2602.12670
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict

from ..net import GitHub, Web

REPO = "benchflow-ai/skillsbench"
TRIALS = (
    "https://huggingface.co/datasets/benchflow/skillsbench-leaderboard/"
    "resolve/main/analysis/pr8_pr2_pr3_selected/selected_trials.csv"
)
TASK_PAGE = "https://www.skillsbench.ai/tasks/{task}"
SKILL_PATH = re.compile(r"^tasks/([^/]+)/environment/skills/([^/]+)/SKILL\.md$")


def paired_rates(text: str) -> dict[str, dict]:
    """Pass rates per task, comparing like with like.

    Some model setups ran more often with skills than without. Pooling all runs would
    let that imbalance pose as a skill effect, so each setup is compared with itself
    first, and the setups are then averaged. Timeouts count as failures.
    """
    runs: dict[str, dict[tuple, dict[str, list[int]]]] = defaultdict(
        lambda: defaultdict(lambda: {"with-skills": [], "without-skills": []})
    )
    for row in csv.DictReader(io.StringIO(text)):
        passed = int(row["status_for_analysis"] == "pass")
        runs[row["task"]][(row["harness"], row["model"])][row["mode"]].append(passed)

    out = {}
    for task, setups in runs.items():
        paired = [s for s in setups.values() if s["with-skills"] and s["without-skills"]]
        if not paired:
            continue

        def mean_of(mode: str) -> float:
            return sum(sum(s[mode]) / len(s[mode]) for s in paired) / len(paired)

        out[task] = {
            "with": round(mean_of("with-skills"), 4),
            "without": round(mean_of("without-skills"), 4),
            "runs": sum(len(s["with-skills"]) + len(s["without-skills"]) for s in paired),
            "setups": len(paired),
        }
    return out


async def fetch(web: Web, github: GitHub) -> dict:
    return {
        "tasks": paired_rates(await web.get(TRIALS)),
        "about": await github.file_json(REPO, "website/src/data/tasks-registry.json"),
    }
