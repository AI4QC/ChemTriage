from __future__ import annotations

import json
from pathlib import Path

from scripts.export_amended_meor_r1_public import (
    PUBLIC_FIELDS,
    build_r1_rows,
    verify_against_evaluation,
)
from scripts.run_locked_meor_matrix import EXPECTED_CONDITIONS


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def _fixture(tmp_path: Path) -> tuple[dict, list[dict], list[dict], dict, dict]:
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
    plan = {
        "phase": "heldout",
        "cohort": "heldout-test",
        "code_head": "abc123",
        "dataset_lock_sha256": "dataset-lock",
        "runs": [],
    }
    checker_rows = {
        "PB1-GOAL-900": {
            "api_calls": 1.0,
            "prompt_tokens": 7.0,
            "completion_tokens": 3.0,
            "cost_usd": 0.000125,
        }
    }
    evaluation = {
        "requested_samples_per_condition": 2,
        "conditions": {},
    }
    for condition in EXPECTED_CONDITIONS:
        run_dir = tmp_path / condition / "r1"
        predictions = run_dir / "predictions.jsonl"
        raw_dir = run_dir / "raw"
        metrics = {
            "api_calls": 1,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "elapsed_seconds": 3.0,
            "priced_cost_usd": 0.2,
            "provider_status": "ok",
        }
        _write_jsonl(
            predictions,
            [
                {
                    "sample_id": "PB1-GOAL-900",
                    "terminal_decision": "approve",
                    "run_metrics": metrics,
                    "router": {"path": "cheap_approve_verified"},
                    "requirement_assessments": [{"rationale": "DO-NOT-EXPORT"}],
                }
            ],
        )
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "PB1-GOAL-900.json").write_text(
            json.dumps(
                {
                    "sample_id": "PB1-GOAL-900",
                    "condition": {"name": condition},
                    "runtime_fingerprint": "runtime-fp",
                    "code_version": "abc123",
                    "run_metrics": metrics,
                    "raw_response": "SECRET-PROMPT-AND-PLAN",
                }
            ),
            encoding="utf-8",
        )
        (raw_dir / "PB1-GOAL-901.json").write_text(
            json.dumps(
                {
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
                }
            ),
            encoding="utf-8",
        )
        plan["runs"].append(
            {
                "condition": condition,
                "repeat": "r1",
                "predictions": str(predictions),
                "raw_dir": str(raw_dir),
            }
        )
        checker_calls = 1 if condition == "M-Hetero-Fixed" else 0
        checker_cost = 0.000125 if checker_calls else 0.0
        evaluation["conditions"][condition] = {
            "execution": {
                "terminal_runs": 1,
                "provider_failures": [["PB1-GOAL-901", "provider_transient"]],
                "system_failures": [],
                "total_api_calls": 2 + checker_calls,
                "total_cost_usd": round(0.3 + checker_cost, 6),
                "total_elapsed_seconds": 6.0,
            }
        }
    return plan, truth, runtime, checker_rows, evaluation


def test_r1_export_has_one_safe_row_per_requested_system_sample(tmp_path) -> None:
    plan, truth, runtime, checker_rows, evaluation = _fixture(tmp_path)

    rows = build_r1_rows(plan, truth, runtime, checker_rows)

    assert len(rows) == 6
    assert {row["condition"] for row in rows} == set(EXPECTED_CONDITIONS)
    committee = [
        row
        for row in rows
        if row["condition"] == "M-Hetero-Fixed"
        and row["sample_id"] == "PB1-GOAL-900"
    ][0]
    assert committee["api_calls"] == 2
    assert committee["prompt_tokens"] == 17
    assert committee["completion_tokens"] == 8
    assert committee["checker_api_calls"] == 1
    verify_against_evaluation(rows, evaluation)

    rendered = json.dumps(rows)
    assert "DO-NOT-EXPORT" not in rendered
    assert "SECRET-PROMPT-AND-PLAN" not in rendered
    assert "SECRET-PROVIDER-TEXT" not in rendered


def test_r1_public_fields_exclude_free_text_and_local_paths() -> None:
    forbidden = {
        "prompt",
        "plan",
        "reasoning",
        "rationale",
        "raw_response",
        "provider_error_text",
        "raw_dir",
        "predictions",
    }
    assert forbidden.isdisjoint(PUBLIC_FIELDS)
