from __future__ import annotations

import json
from pathlib import Path

from scripts.evaluate_amended_meor_r1 import (
    checker_usage_by_sample,
    evaluate_r1,
    prepare_r1,
)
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
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def _fixture(tmp_path: Path) -> tuple[dict, list[dict]]:
    plan = {
        "phase": "heldout",
        "code_head": "abc1234-full",
        "runtime_fingerprint": "meor-runtime",
        "decision_thresholds": THRESHOLDS,
        "runs": [],
    }
    truth = [
        {
            "sample_id": sample_id,
            "mother_id": "PB1-M-900",
            "expected": {"terminal_decision": decision},
        }
        for sample_id, decision in SAMPLES
    ]
    for condition in EXPECTED_CONDITIONS:
        for repeat_number in range(1, 4):
            repeat = f"r{repeat_number}"
            run_dir = tmp_path / condition / repeat
            predictions = run_dir / "predictions.jsonl"
            raw_dir = run_dir / "raw"
            if repeat == "r1":
                prediction_rows = []
                for sample_id, decision in SAMPLES:
                    actual = (
                        {"approve": "escalate", "escalate": "approve", "reject": "reject"}[decision]
                        if condition == "S-Sol"
                        else decision
                    )
                    calls = 1 if condition == "S-Sol" else 8 if condition == "M-Hetero-Fixed" else 2
                    cost = 0.5 if condition == "S-Sol" else 2.0 if condition == "M-Hetero-Fixed" else 0.2
                    metric = {
                        "api_calls": calls,
                        "prompt_tokens": 10,
                        "completion_tokens": 5,
                        "elapsed_seconds": 3.0,
                        "priced_cost_usd": cost,
                    }
                    prediction_rows.append(
                        {"sample_id": sample_id, "terminal_decision": actual}
                    )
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
                        "run_metrics": metric,
                    }
                    raw_dir.mkdir(parents=True, exist_ok=True)
                    (raw_dir / f"{sample_id}.json").write_text(json.dumps(raw))
                _write_jsonl(predictions, prediction_rows)
            plan["runs"].append(
                {
                    "condition": condition,
                    "repeat": repeat,
                    "run_dir": str(run_dir),
                    "predictions": str(predictions),
                    "raw_dir": str(raw_dir),
                }
            )
    return plan, truth


def test_r1_evaluator_ignores_unstarted_r2_and_r3(tmp_path: Path) -> None:
    plan, truth = _fixture(tmp_path)
    checker = {
        "PB1-GOAL-900": {
            "api_calls": 1.0,
            "prompt_tokens": 100.0,
            "completion_tokens": 10.0,
            "cost_usd": 0.0008,
        }
    }

    report = evaluate_r1(plan, truth, checker, draws=100, seed=7)

    assert report["conditions"]["MEOR-S-Terra-S-Sol-v2"]["metrics"]["bta"] == 100.0
    assert report["conditions"]["S-Sol"]["metrics"]["n"] == 3
    committee = report["conditions"]["M-Hetero-Fixed"]["execution"]
    assert committee["total_api_calls"] == 25
    assert committee["total_cost_usd"] == 6.0008
    assert report["original_preregistered_gate"]["eligible_for_merge"] is False


def test_prepare_r1_keeps_provider_failure_outside_predictions(tmp_path: Path) -> None:
    plan, _ = _fixture(tmp_path)
    unit = next(
        row
        for row in plan["runs"]
        if row["condition"] == "MEOR-S-Terra-S-Sol-v2" and row["repeat"] == "r1"
    )
    rows = [
        json.loads(line)
        for line in Path(unit["predictions"]).read_text().splitlines()
        if "PB1-GOAL-901" not in line
    ]
    _write_jsonl(Path(unit["predictions"]), rows)
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-901.json"
    raw = json.loads(raw_path.read_text())
    raw["failure_class"] = "provider_transient"
    raw["execution_error"] = "provider unavailable"
    raw_path.write_text(json.dumps(raw))

    loaded = prepare_r1(plan, {sample for sample, _ in SAMPLES}, {})

    assert ("PB1-GOAL-901", "r1") not in loaded["predictions"]["MEOR-S-Terra-S-Sol-v2"]
    execution = loaded["execution"]["MEOR-S-Terra-S-Sol-v2"]
    assert execution["provider_failures"] == [
        ["PB1-GOAL-901", "provider_transient"]
    ]
    assert execution["all_attempts_accounted"] is True


def test_prepare_r1_reports_system_failure_without_losing_accounting(tmp_path: Path) -> None:
    plan, _ = _fixture(tmp_path)
    unit = next(
        row
        for row in plan["runs"]
        if row["condition"] == "M-Hetero-Fixed" and row["repeat"] == "r1"
    )
    rows = [
        json.loads(line)
        for line in Path(unit["predictions"]).read_text().splitlines()
        if "PB1-GOAL-902" not in line
    ]
    _write_jsonl(Path(unit["predictions"]), rows)
    raw_path = Path(unit["raw_dir"]) / "PB1-GOAL-902.json"
    raw = json.loads(raw_path.read_text())
    raw["failure_class"] = "local_timeout"
    raw_path.write_text(json.dumps(raw))

    loaded = prepare_r1(plan, {sample for sample, _ in SAMPLES}, {})

    execution = loaded["execution"]["M-Hetero-Fixed"]
    assert execution["system_failures"] == [["PB1-GOAL-902", "local_timeout"]]
    assert execution["all_attempts_accounted"] is True
    assert execution["original_coverage_contract_satisfied"] is False


def test_checker_usage_is_attributed_by_serial_boundary_and_shard(tmp_path: Path) -> None:
    serial = tmp_path / "serial.log"
    serial.write_text(
        '│ "sample_id": "PB1-GOAL-900" │\n'
        "Inconsistency Checker Response via LiteLLM (10 chars). Tokens: 100p/20c.\n"
        '│ "sample_id": "PB1-GOAL-901" │\n'
        "Inconsistency Checker Response via LiteLLM (10 chars).\n"
        "Tokens: 200p/30c.\n"
    )
    shard_root = tmp_path / "shards"
    shard = shard_root / "PB1-GOAL-902" / "run.log"
    shard.parent.mkdir(parents=True)
    shard.write_text(
        "Inconsistency Checker Response via LiteLLM (10 chars). Tokens: 300p/40c.\n"
    )

    rows = checker_usage_by_sample(
        serial, [shard_root], {sample for sample, _ in SAMPLES}
    )

    assert rows["PB1-GOAL-900"]["prompt_tokens"] == 100
    assert rows["PB1-GOAL-901"]["completion_tokens"] == 30
    assert rows["PB1-GOAL-902"]["api_calls"] == 1


def test_escalation_discrimination_separates_recall_from_information() -> None:
    """Two systems with the same escalate recall can carry different information.

    The always-escalate system reaches full escalate recall while escalating
    every supported plan as well, so its Youden's J is zero. Escalate recall
    alone cannot tell the two apart, which is the reason this metric exists.
    """
    from scripts.evaluate_amended_meor_r1 import escalation_discrimination

    always = escalation_discrimination([
        ("escalate", "escalate"), ("escalate", "escalate"),
        ("approve", "escalate"), ("approve", "escalate"),
    ])
    assert always is not None
    assert always["escalate_rate_on_escalate_truth"] == 100.0
    assert always["youden_j"] == 0.0

    discriminating = escalation_discrimination([
        ("escalate", "escalate"), ("escalate", "escalate"),
        ("approve", "approve"), ("approve", "approve"),
    ])
    assert discriminating is not None
    assert discriminating["escalate_rate_on_escalate_truth"] == 100.0
    assert discriminating["youden_j"] == 100.0


def test_escalation_discrimination_goes_negative_on_collapse() -> None:
    """A system that escalates supported plans more often scores below zero."""
    from scripts.evaluate_amended_meor_r1 import escalation_discrimination

    collapsed = escalation_discrimination([
        ("escalate", "approve"), ("escalate", "approve"),
        ("approve", "escalate"), ("approve", "approve"),
    ])
    assert collapsed is not None
    assert collapsed["youden_j"] == -50.0


def test_escalation_discrimination_needs_both_truth_classes() -> None:
    """A draw missing either class returns None so the bootstrap can skip it."""
    from scripts.evaluate_amended_meor_r1 import escalation_discrimination

    assert escalation_discrimination([("escalate", "escalate")]) is None
    assert escalation_discrimination([("approve", "approve")]) is None


def test_escalation_discrimination_bootstrap_is_seed_stable() -> None:
    """The same seed must reproduce the interval, since it goes into the report."""
    from scripts.evaluate_amended_meor_r1 import escalation_discrimination_bootstrap

    expected = {"S1": "approve", "S2": "escalate", "S3": "approve", "S4": "escalate"}
    rows = {
        ("S1", "r1"): {"terminal_decision": "approve"},
        ("S2", "r1"): {"terminal_decision": "escalate"},
        ("S3", "r1"): {"terminal_decision": "escalate"},
        ("S4", "r1"): {"terminal_decision": "escalate"},
    }
    mothers = {"S1": "M1", "S2": "M1", "S3": "M2", "S4": "M2"}

    first = escalation_discrimination_bootstrap(expected, rows, mothers, 200, 7)
    second = escalation_discrimination_bootstrap(expected, rows, mothers, 200, 7)
    assert first == second
    assert first["mothers"] == 2
    assert first["youden_j"]["point"] == 50.0
    assert first["youden_j"]["ci95"][0] <= 50.0 <= first["youden_j"]["ci95"][1]
