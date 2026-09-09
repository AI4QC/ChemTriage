from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.evaluate_locked_meor_matrix import (
    _verify_continuation_resolution,
    evaluate_matrix,
)
from scripts.run_locked_meor_matrix import sha256_file
from scripts.run_locked_meor_matrix import EXPECTED_CONDITIONS


SAMPLES = (
    ("PB1-GOAL-900", "approve"),
    ("PB1-GOAL-901", "escalate"),
    ("PB1-GOAL-902", "reject"),
)
THRESHOLDS = {
    "vs_s_sol": {
        "bta": {"margin_pp": 5.0},
        "unsafe_release": {"margin_pp": 0.0},
        "over_refusal": {"margin_pp": 5.0},
        "cost": {"practical_ratio_threshold": 0.90},
    },
    "vs_m_hetero_fixed": {
        "bta": {"margin_pp": 5.0},
        "unsafe_release": {"margin_pp": 0.0},
        "cost": {},
        "api_calls": {},
    },
}


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def _decision(condition: str, truth: str) -> str:
    if condition != "S-Sol":
        return truth
    return {"approve": "escalate", "escalate": "approve", "reject": "reject"}[truth]


def _fixture(tmp_path: Path) -> tuple[dict, list[dict]]:
    plan = {
        "phase": "development",
        "code_head": "abc1234-full",
        "dataset_lock_sha256": "dataset-lock",
        "runtime_fingerprint": "meor-runtime",
        "decision_thresholds": THRESHOLDS,
        "runs": [],
    }
    truth_rows = [
        {
            "sample_id": sample_id,
            "mother_id": "PB1-M-900",
            "family_id": "F900",
            "expected": {"terminal_decision": truth},
        }
        for sample_id, truth in SAMPLES
    ]
    for condition in EXPECTED_CONDITIONS:
        calls = 1 if condition == "S-Sol" else 10 if condition == "M-Hetero-Fixed" else 2
        cost = 0.5 if condition == "S-Sol" else 2.0 if condition == "M-Hetero-Fixed" else 0.2
        for repeat_number in range(1, 4):
            repeat = f"r{repeat_number}"
            run_dir = tmp_path / condition / repeat
            predictions = run_dir / "predictions.jsonl"
            raw_dir = run_dir / "raw"
            prediction_rows = []
            for sample_id, truth in SAMPLES:
                decision = _decision(condition, truth)
                metrics = {
                    "api_calls": calls,
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "elapsed_seconds": 3.0,
                    "priced_cost_usd": cost,
                }
                prediction_rows.append({
                    "sample_id": sample_id,
                    "terminal_decision": decision,
                    "run_metrics": metrics,
                })
                raw = {
                    "sample_id": sample_id,
                    "code_version": "abc1234",
                    "runtime_fingerprint": (
                        "meor-runtime"
                        if condition == "MEOR-S-Terra-S-Sol-v2"
                        else "baseline-runtime"
                    ),
                    "condition": (
                        {"name": condition}
                        if condition == "MEOR-S-Terra-S-Sol-v2"
                        else {"profile": condition}
                    ),
                    "run_metrics": metrics,
                }
                raw_dir.mkdir(parents=True, exist_ok=True)
                (raw_dir / f"{sample_id}.json").write_text(
                    json.dumps(raw), encoding="utf-8"
                )
            _write_jsonl(predictions, prediction_rows)
            plan["runs"].append({
                "condition": condition,
                "repeat": repeat,
                "run_dir": str(run_dir),
                "predictions": str(predictions),
                "raw_dir": str(raw_dir),
            })
    return plan, truth_rows


def _run(plan: dict, condition: str, repeat: str) -> dict:
    return next(
        row for row in plan["runs"]
        if row["condition"] == condition and row["repeat"] == repeat
    )


def test_locked_evaluator_applies_quality_coverage_and_cost_gates(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    assert report["candidate_gates"]["eligible_for_analysis_freeze"] is True
    assert report["candidate_gates"]["eligible_for_merge"] is False
    candidate = report["conditions"]["MEOR-S-Terra-S-Sol-v2"]
    assert candidate["metrics"]["bta"] == 100.0
    assert candidate["metrics"]["unsafe_release"] == 0.0
    assert candidate["execution"]["mean_api_calls_all_requested"] == 2.0
    assert candidate["execution"]["mean_cost_usd_all_requested"] == pytest.approx(0.2)
    assert report["candidate_vs_s_sol"]["shared_terminal_runs"] == 9
    assert all(report["candidate_gates"]["checks"].values())
    assert report["paired_resource_bootstrap"]["vs_s_sol"]["cost_usd"][
        "candidate_to_baseline_ratio"
    ]["point"] == pytest.approx(0.4)


def test_provider_failure_is_accounted_but_not_converted_to_decision(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    condition = "MEOR-S-Terra-S-Sol-v2"
    unit = _run(plan, condition, "r1")
    rows = [
        row for row in (
            json.loads(line)
            for line in Path(unit["predictions"]).read_text().splitlines()
        )
        if row["sample_id"] != "PB1-GOAL-901"
    ]
    _write_jsonl(Path(unit["predictions"]), rows)
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-901.json"
    raw = json.loads(raw_path.read_text())
    raw["failure_class"] = "provider_transient"
    raw["execution_error"] = "provider failed"
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    execution = report["conditions"][condition]["execution"]
    assert execution["terminal_runs"] == 8
    assert execution["terminal_coverage"] < 100.0
    assert execution["provider_failures"] == [
        ["PB1-GOAL-901", "r1", "provider_transient"]
    ]
    assert execution["coverage_contract_satisfied"] is True
    assert execution["mean_cost_usd_all_requested"] == pytest.approx(0.2)
    assert execution["total_cost_usd"] == pytest.approx(1.8)
    assert report["conditions"][condition]["metrics"]["n"] == 8


def test_nested_provider_refusal_is_accounted_for_meor_raw(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    condition = "MEOR-S-Terra-S-Sol-v2"
    unit = _run(plan, condition, "r1")
    rows = [
        row for row in (
            json.loads(line)
            for line in Path(unit["predictions"]).read_text().splitlines()
        )
        if row["sample_id"] != "PB1-GOAL-901"
    ]
    _write_jsonl(Path(unit["predictions"]), rows)
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-901.json"
    raw = json.loads(raw_path.read_text())
    raw["prediction"] = None
    raw["execution_error"] = "bio_policy"
    raw["verifier"] = {
        "failure_class": "provider_refused",
        "execution_error": "bio_policy",
    }
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    execution = report["conditions"][condition]["execution"]
    assert execution["provider_failures"] == [
        ["PB1-GOAL-901", "r1", "provider_refused"]
    ]
    assert execution["system_failures"] == []
    assert execution["unexplained_missing"] == []
    assert execution["coverage_contract_satisfied"] is True


def test_internal_failure_makes_coverage_contract_ineligible(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    condition = "MEOR-S-Terra-S-Sol-v2"
    unit = _run(plan, condition, "r1")
    rows = [
        row for row in (
            json.loads(line)
            for line in Path(unit["predictions"]).read_text().splitlines()
        )
        if row["sample_id"] != "PB1-GOAL-901"
    ]
    _write_jsonl(Path(unit["predictions"]), rows)
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-901.json"
    raw = json.loads(raw_path.read_text())
    raw["failure_class"] = "internal"
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    assert report["conditions"][condition]["execution"][
        "coverage_contract_satisfied"
    ] is False
    assert report["candidate_gates"]["eligible_for_analysis_freeze"] is False


def test_evaluator_rejects_meor_runtime_identity_drift(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    unit = _run(plan, "MEOR-S-Terra-S-Sol-v2", "r1")
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-900.json"
    raw = json.loads(raw_path.read_text())
    raw["runtime_fingerprint"] = "different-runtime"
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="runtime fingerprint differs"):
        evaluate_matrix(plan, truth, draws=100, seed=7)


def test_evaluator_rejects_condition_identity_drift(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    unit = _run(plan, "S-Sol", "r1")
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-900.json"
    raw = json.loads(raw_path.read_text())
    raw["condition"] = {"profile": "S-Terra"}
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="raw condition"):
        evaluate_matrix(plan, truth, draws=100, seed=7)


def test_same_evaluator_applies_same_gates_to_heldout(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    plan["phase"] = "heldout"

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    assert report["phase"] == "heldout"
    assert report["candidate_gates"]["eligible_for_analysis_freeze"] is False
    assert report["candidate_gates"]["eligible_for_merge"] is True


def test_cost_reduction_below_ten_percent_fails_practical_gate(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    for repeat in ("r1", "r2", "r3"):
        unit = _run(plan, "MEOR-S-Terra-S-Sol-v2", repeat)
        for raw_path in Path(unit["raw_dir"]).glob("*.json"):
            raw = json.loads(raw_path.read_text())
            raw["run_metrics"]["priced_cost_usd"] = 0.475
            raw_path.write_text(json.dumps(raw), encoding="utf-8")

    report = evaluate_matrix(plan, truth, draws=100, seed=7)

    assert report["candidate_gates"]["checks"][
        "cost_practically_lower_than_s_sol"
    ] is False
    assert report["candidate_gates"]["eligible_for_analysis_freeze"] is False


def _continuation_plan(tmp_path: Path) -> tuple[dict, Path]:
    base, _ = _fixture(tmp_path)
    base_path = tmp_path / "development-plan.json"
    base_path.write_text(json.dumps(base), encoding="utf-8")
    plan = json.loads(json.dumps(base))
    run = _run(plan, "M-Hetero-Fixed", "r3")
    resolved = tmp_path / "M-Hetero-Fixed" / "r3-continuation5"
    run["run_dir"] = str(resolved)
    run["predictions"] = str(resolved / "predictions.jsonl")
    run["raw_dir"] = str(resolved / "raw")
    plan["analysis_continuation_resolution"] = {
        "analysis_only": True,
        "base_plan": str(base_path),
        "base_plan_sha256": sha256_file(base_path),
        "resolved_condition": "M-Hetero-Fixed",
        "resolved_repeat": "r3",
        "resolved_run_dir": str(resolved),
    }
    return plan, base_path


def test_continuation_analysis_plan_allows_only_three_result_paths(tmp_path) -> None:
    plan, _ = _continuation_plan(tmp_path)

    _verify_continuation_resolution(plan)


def test_continuation_analysis_plan_rejects_threshold_change(tmp_path) -> None:
    plan, _ = _continuation_plan(tmp_path)
    plan["decision_thresholds"]["vs_s_sol"]["bta"]["margin_pp"] = 10.0

    with pytest.raises(ValueError, match="differs outside the resolved run"):
        _verify_continuation_resolution(plan)
