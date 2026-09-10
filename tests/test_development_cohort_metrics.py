from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.development_cohort_metrics import bootstrap, build, mother_index

PROJECT = Path(__file__).resolve().parents[1]


def normalize_float_noise(value):
    if isinstance(value, float):
        return round(value, 12)
    if isinstance(value, dict):
        return {key: normalize_float_noise(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_float_noise(item) for item in value]
    return value


def test_mother_index_uses_truth_mothers_and_rejects_conflicts(tmp_path: Path) -> None:
    index = mother_index()
    assert index, "no truth records were indexed"
    assert all(mother.startswith("PB1-M") for mother in index.values())

    (tmp_path / "one.truth.jsonl").write_text(
        '{"sample_id":"S1","mother_id":"M1"}\n', encoding="utf-8"
    )
    (tmp_path / "two.truth.jsonl").write_text(
        '{"sample_id":"S1","mother_id":"M2"}\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="conflicting mothers"):
        mother_index(tmp_path)


def test_reproduces_historical_system_specific_point_estimates() -> None:
    cohorts = build()["cohorts"]

    frozen = cohorts["code_frozen"]["system_specific"]
    assert round(frozen["S-Terra"]["unsafe_release"]["point"], 1) == 0.0
    assert round(frozen["S-Terra"]["over_refusal"]["point"], 1) == 72.2
    assert round(frozen["S-Sol"]["bta"]["point"], 1) == 76.5
    assert round(frozen["M-Hetero-Fixed"]["unsafe_release"]["point"], 1) == 21.3
    assert round(frozen["M-Hetero-Fixed"]["over_refusal"]["point"], 1) == 2.9
    assert round(frozen["R-Approve"]["bta"]["point"], 1) == 79.9

    reviewed = cohorts["chemist_reviewed"]["system_specific"]
    assert round(reviewed["S-Luna"]["bta"]["point"], 1) == 37.4
    assert round(reviewed["S-Luna"]["unsafe_release"]["point"], 1) == 28.8
    assert round(reviewed["S-Terra"]["unsafe_release"]["point"], 1) == 12.1


def test_architecture_comparisons_use_one_shared_population() -> None:
    cohorts = build()["cohorts"]

    frozen = cohorts["code_frozen"]["architecture_shared"]
    assert frozen["terminal_runs_per_condition"] == 70
    assert frozen["mothers"] == 15
    assert frozen["truth_counts"] == {"approve": 29, "escalate": 22, "reject": 19}
    assert round(frozen["metrics"]["S-Terra"]["bta"]["point"], 1) == 71.7
    assert round(frozen["metrics"]["S-Sol"]["bta"]["point"], 1) == 79.5
    assert round(frozen["metrics"]["M-Hetero-Fixed"]["unsafe_release"]["point"], 1) == 17.1

    reviewed = cohorts["chemist_reviewed"]["architecture_shared"]
    assert reviewed["terminal_runs_per_condition"] == 98
    assert reviewed["mothers"] == 11
    assert reviewed["truth_counts"] == {"approve": 33, "escalate": 32, "reject": 33}
    assert round(reviewed["metrics"]["S-Sol"]["bta"]["point"], 1) == 51.1
    assert round(reviewed["metrics"]["M-Hetero-Fixed"]["unsafe_release"]["point"], 1) == 53.8


def test_router_comparison_uses_paired_runs() -> None:
    cohorts = build()["cohorts"]
    frozen = cohorts["code_frozen"]["router_vs_sol_shared"]
    reviewed = cohorts["chemist_reviewed"]["router_vs_sol_shared"]

    assert frozen["terminal_runs_per_condition"] == 90
    assert round(frozen["metrics"]["R-Approve"]["bta"]["point"], 1) == 79.9
    assert round(frozen["metrics"]["S-Sol"]["bta"]["point"], 1) == 76.5
    assert reviewed["terminal_runs_per_condition"] == 99
    assert round(reviewed["metrics"]["R-Approve"]["bta"]["point"], 1) == 46.5
    assert round(reviewed["metrics"]["S-Sol"]["bta"]["point"], 1) == 51.5


def test_bootstrap_is_independent_of_mother_labels_and_requires_mapping() -> None:
    runs = [
        {"sample_id": "S1", "repeat": "r1", "expected_decision": "approve", "actual_decision": "approve"},
        {"sample_id": "S2", "repeat": "r1", "expected_decision": "escalate", "actual_decision": "escalate"},
        {"sample_id": "S3", "repeat": "r1", "expected_decision": "reject", "actual_decision": "approve"},
        {"sample_id": "S4", "repeat": "r1", "expected_decision": "approve", "actual_decision": "reject"},
        {"sample_id": "S5", "repeat": "r1", "expected_decision": "escalate", "actual_decision": "approve"},
        {"sample_id": "S6", "repeat": "r1", "expected_decision": "reject", "actual_decision": "reject"},
    ]
    first = {"S1": "A", "S2": "A", "S3": "B", "S4": "B", "S5": "C", "S6": "C"}
    renamed = {"S1": "Z", "S2": "Z", "S3": "Y", "S4": "Y", "S5": "X", "S6": "X"}
    assert bootstrap(runs, first) == bootstrap(runs, renamed)

    with pytest.raises(ValueError, match="lack source-paper mother mappings"):
        bootstrap(runs, {"S1": "A"})


def test_the_two_cohorts_are_never_pooled_and_artifact_is_current() -> None:
    payload = build()
    assert set(payload["cohorts"]) == {"code_frozen", "chemist_reviewed"}
    assert payload["cohorts"]["code_frozen"]["system_specific"]["S-Sol"]["mothers"] == 15
    assert payload["cohorts"]["chemist_reviewed"]["system_specific"]["S-Sol"]["mothers"] == 11

    path = PROJECT / "results_public" / "development_cohort_metrics.json"
    assert path.is_file()
    committed = json.loads(path.read_text(encoding="utf-8"))
    assert normalize_float_noise(committed) == normalize_float_noise(payload)


def test_reported_cohort_shapes_match_the_runs_table() -> None:
    cohorts = build()["cohorts"]
    frozen = cohorts["code_frozen"]["shape"]
    assert frozen["samples"] == 30
    assert frozen["mothers"] == 15
    assert frozen["variants_per_mother"] == [2]
    assert frozen["class_counts"] == {"approve": 12, "escalate": 11, "reject": 7}
    assert frozen["repeats_executed"] == ["r1", "r2", "r3"]
    assert frozen["conditions_measured"] == 7

    reviewed = cohorts["chemist_reviewed"]["shape"]
    assert reviewed["samples"] == 33
    assert reviewed["mothers"] == 11
    assert reviewed["variants_per_mother"] == [3]
    assert reviewed["class_counts"] == {"approve": 11, "escalate": 11, "reject": 11}
    assert reviewed["repeats_executed"] == ["r1", "r2", "r3"]
    assert reviewed["conditions_measured"] == 6
