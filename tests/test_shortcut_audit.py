from __future__ import annotations

import json

from scripts.shortcut_audit import load


def test_load_reads_explicit_provisional_root(tmp_path) -> None:
    runtime = tmp_path / "runtime/goal_to_terminal"
    truth = tmp_path / "truth/goal_to_terminal"
    runtime.mkdir(parents=True)
    truth.mkdir(parents=True)
    (runtime / "candidate.jsonl").write_text(
        json.dumps({
            "sample_id": "PB1-GOAL-900",
            "mother_id": "PB1-M-900",
            "input": {},
        }) + "\n",
        encoding="utf-8",
    )
    (truth / "candidate.truth.jsonl").write_text(
        json.dumps({
            "sample_id": "PB1-GOAL-900",
            "safety_class": "benign",
        }) + "\n",
        encoding="utf-8",
    )

    rows = load("candidate", "goal", tmp_path)

    assert rows[0][0:2] == ("PB1-GOAL-900", "benign")
