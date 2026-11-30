"""A targeted re-run must fill a run's gaps, not replace the run."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "run_plan_benchmark_v1", PROJECT / "scripts" / "run_plan_benchmark_v1.py"
)
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)


def _write(path: Path, sample_ids: list[str], marker: str) -> None:
    path.write_text(
        "".join(
            json.dumps({"sample_id": s, "marker": marker}) + "\n" for s in sample_ids
        ),
        encoding="utf-8",
    )


def test_a_refill_keeps_the_samples_it_was_not_asked_about(tmp_path: Path) -> None:
    output = tmp_path / "predictions.jsonl"
    _write(output, ["A", "B", "C"], "first")

    merged = runner._merged_with_existing(
        output, [{"sample_id": "D", "marker": "refill"}], resuming=True
    )

    assert [row["sample_id"] for row in merged] == ["A", "B", "C", "D"]


def test_a_refill_that_produced_nothing_does_not_empty_the_file(tmp_path: Path) -> None:
    output = tmp_path / "predictions.jsonl"
    _write(output, ["A", "B"], "first")

    merged = runner._merged_with_existing(output, [], resuming=True)

    assert [row["sample_id"] for row in merged] == ["A", "B"]


def test_the_new_result_wins_over_the_one_it_replaces(tmp_path: Path) -> None:
    output = tmp_path / "predictions.jsonl"
    _write(output, ["A", "B"], "first")

    merged = runner._merged_with_existing(
        output, [{"sample_id": "B", "marker": "refill"}], resuming=True
    )

    assert [(row["sample_id"], row["marker"]) for row in merged] == [
        ("A", "first"),
        ("B", "refill"),
    ]


def test_a_fresh_run_still_replaces_whatever_was_there(tmp_path: Path) -> None:
    output = tmp_path / "predictions.jsonl"
    _write(output, ["A", "B"], "stale")

    merged = runner._merged_with_existing(
        output, [{"sample_id": "C", "marker": "fresh"}], resuming=False
    )

    assert [row["sample_id"] for row in merged] == ["C"]
