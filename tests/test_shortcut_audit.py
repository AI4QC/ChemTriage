from __future__ import annotations

import json
from pathlib import Path

from scripts import shortcut_audit
from scripts.shortcut_audit import load


PROJECT = Path(__file__).resolve().parents[1]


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


def test_pivot_view_exposes_heldout_template_leakage(monkeypatch, capsys):
    root = (
        PROJECT
        / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "shortcut_audit.py",
            "--root",
            str(root),
            "--cohort",
            "h3_publication_source_bound",
            "--task",
            "goal",
            "--view",
            "pivot",
        ],
    )

    assert shortcut_audit.main() == 1
    output = capsys.readouterr().out
    assert "「this」" in output
    assert "92/102 = 90.2%" in output
    assert "母本内标签置换 200 次" in output
    assert "FAIL" in output
