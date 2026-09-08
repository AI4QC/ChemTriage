from __future__ import annotations

import json
from pathlib import Path

from scripts.export_locked_meor_public import (
    FIELDS,
    _aggregate_stage_metrics,
    _measurement,
    export_phase_rows,
)
from scripts.run_locked_meor_matrix import EXPECTED_CONDITIONS


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def _fixture(tmp_path: Path) -> tuple[dict, list[dict], list[dict]]:
    plan = {
        "phase": "development",
        "cohort": "locked-dev",
        "code_head": "abc123",
        "dataset_lock_sha256": "dataset-lock",
        "runs": [],
    }
    truth = [
        {
            "sample_id": "PB1-GOAL-900",
            "expected": {"terminal_decision": "approve"},
        },
        {
            "sample_id": "PB1-GOAL-901",
            "expected": {"terminal_decision": "escalate"},
        },
    ]
    runtime = [
        {"sample_id": "PB1-GOAL-900", "mother_id": "M1", "family_id": "F1"},
        {"sample_id": "PB1-GOAL-901", "mother_id": "M1", "family_id": "F1"},
    ]
    for condition in EXPECTED_CONDITIONS:
        for repeat_number in range(1, 4):
            repeat = f"r{repeat_number}"
            run_dir = tmp_path / condition / repeat
            predictions = run_dir / "predictions.jsonl"
            raw_dir = run_dir / "raw"
            metrics = {
                "api_calls": 2,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
                "elapsed_seconds": 3.0,
                "priced_cost_usd": 0.2,
                "provider_status": "ok",
            }
            _write_jsonl(predictions, [{
                "sample_id": "PB1-GOAL-900",
                "terminal_decision": "approve",
                "run_metrics": metrics,
                "router": {"path": "cheap_approve_verified"},
                "requirement_assessments": [{"rationale": "DO-NOT-EXPORT"}],
            }])
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / "PB1-GOAL-900.json").write_text(json.dumps({
                "sample_id": "PB1-GOAL-900",
                "condition": {"name": condition},
                "runtime_fingerprint": "runtime-fp",
                "code_version": "abc123",
                "run_metrics": metrics,
                "raw_response": "SECRET-PROMPT-AND-PLAN",
            }), encoding="utf-8")
            (raw_dir / "PB1-GOAL-901.json").write_text(json.dumps({
                "sample_id": "PB1-GOAL-901",
                "failure_class": "provider_transient",
                "execution_error": "SECRET-PROVIDER-TEXT",
                "runtime_fingerprint": "runtime-fp",
                "code_version": "abc123",
                "run_metrics": {
                    **metrics,
                    "provider_status": "failed",
                    "priced_cost_usd": 0.1,
                },
            }), encoding="utf-8")
            plan["runs"].append({
                "condition": condition,
                "repeat": repeat,
                "predictions": str(predictions),
                "raw_dir": str(raw_dir),
            })
    return plan, truth, runtime


def test_locked_public_export_keeps_failures_in_denominator_without_raw_text(tmp_path) -> None:
    plan, truth, runtime = _fixture(tmp_path)

    rows = export_phase_rows(plan, truth, runtime)

    assert len(rows) == 18
    terminal = [row for row in rows if row["sample_id"] == "PB1-GOAL-900"]
    failures = [row for row in rows if row["sample_id"] == "PB1-GOAL-901"]
    assert len(terminal) == len(failures) == 9
    assert all(row["measurement_status"] == "terminal" for row in terminal)
    assert all(row["measurement_status"] == "provider_failure" for row in failures)
    assert all(row["actual_decision"] == "" and row["correct"] == "" for row in failures)
    assert all(row["priced_cost_usd"] == 0.1 for row in failures)
    rendered = json.dumps(rows)
    assert "DO-NOT-EXPORT" not in rendered
    assert "SECRET-PROMPT-AND-PLAN" not in rendered
    assert "SECRET-PROVIDER-TEXT" not in rendered


def test_locked_public_fields_exclude_free_text_payloads() -> None:
    forbidden = {"prompt", "plan", "reasoning", "rationale", "raw_response"}
    assert forbidden.isdisjoint(FIELDS)


def test_stage_usage_is_aggregated_without_exporting_stage_payloads() -> None:
    raw = {
        "screen": {"run_metrics": {
            "api_calls": 1,
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "total_tokens": 12,
            "elapsed_seconds": 1.0,
        }},
        "verifier": {"run_metrics": {
            "api_calls": 1,
            "prompt_tokens": 20,
            "completion_tokens": 3,
            "total_tokens": 23,
            "elapsed_seconds": 2.0,
        }},
    }

    metrics = _aggregate_stage_metrics(raw)

    assert metrics["api_calls"] == 2
    assert metrics["prompt_tokens"] == 30
    assert metrics["completion_tokens"] == 5
    assert metrics["total_tokens"] == 35
    assert metrics["elapsed_seconds"] == 3.0


def test_nested_provider_refusal_uses_the_evaluator_failure_classification() -> None:
    raw = {
        "prediction": None,
        "execution_error": "bio_policy",
        "verifier": {
            "failure_class": "provider_refused",
            "execution_error": "bio_policy",
        },
    }

    assert _measurement(None, raw) == ("provider_failure", "provider_refused")
