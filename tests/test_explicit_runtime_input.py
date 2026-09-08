from __future__ import annotations

import json
import sys
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from run_plan_benchmark_v1 import _select_samples  # noqa: E402


def test_runner_can_read_quarantined_runtime_without_cohort_registration(
    tmp_path: Path,
) -> None:
    path = tmp_path / "draft.jsonl"
    path.write_text(
        json.dumps({"sample_id": "S1", "task_type": "goal_to_terminal"}) + "\n",
        encoding="utf-8",
    )

    rows = _select_samples(
        "goal", [], None, cohort="not_registered", runtime_jsonl=path
    )

    assert [row["sample_id"] for row in rows] == ["S1"]
