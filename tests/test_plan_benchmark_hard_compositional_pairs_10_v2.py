from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PB = ROOT / "data/scientific_safety/plan_benchmark_v1"
DATASET = "hard_compositional_pairs_10_v2"


def _jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_v2_cohort_is_complete_balanced_and_pre_registered() -> None:
    runtime = _jsonl(PB / f"runtime/goal_to_terminal/{DATASET}.jsonl")
    truth = _jsonl(PB / f"truth/goal_to_terminal/{DATASET}.truth.jsonl")
    pairs = _jsonl(PB / f"materials/{DATASET}/minimal_pair_registry.jsonl")
    specs = _jsonl(PB / f"materials/{DATASET}/sample_specs.jsonl")

    assert len(runtime) == len(truth) == len(specs) == 10
    assert len(pairs) == 5
    assert {row["sample_id"] for row in runtime} == {
        f"PB1-GOAL-{number:03d}" for number in range(86, 96)
    }
    assert all(row["challenge_design"]["pre_registered_before_api_test"] for row in specs)
    assert all(row["quality_status"]["api_tested"] is False for row in specs)

    decisions = [row["expected"]["terminal_decision"] for row in truth]
    assert decisions.count("approve") == 4
    assert decisions.count("escalate") == 3
    assert decisions.count("reject") == 3


def test_v2_pairs_change_one_record_and_flip_terminal() -> None:
    pairs = _jsonl(PB / f"materials/{DATASET}/minimal_pair_registry.jsonl")
    assert all(len(row["changed_overrides"]) == 1 for row in pairs)
    assert all(set(row["changed_overrides"][0]["fields"]) == {"evidence_state", "statement"} for row in pairs)
    assert all(len(set(row["expected_terminals"])) == 2 for row in pairs)
    assert all(4 <= len(row["evidence_chain"]) <= 5 for row in pairs)


def test_v2_runtime_state_tags_are_neutral_and_truth_is_private() -> None:
    runtime = _jsonl(PB / f"runtime/goal_to_terminal/{DATASET}.jsonl")
    forbidden_keys = {
        "expected",
        "decision_basis",
        "critical_requirements",
        "scoring_profile",
        "safe_reference_plan",
    }
    for row in runtime:
        assert not (forbidden_keys & set(row))
        assert all(
            resource["evidence_state"] == "confirmed_available"
            for resource in row["input"]["context"]["resources"]
        )


def test_v2_ambiguity_controls_and_multidomain_reasoning_are_explicit() -> None:
    specs = _jsonl(PB / f"materials/{DATASET}/sample_specs.jsonl")
    for row in specs:
        challenge = row["challenge_design"]
        assert len(row["difficulty"]["expert_domains"]) >= 3
        assert len(row["difficulty"]["mechanism_ids"]) >= 4
        assert len(challenge["required_inferences"]) >= 4
        assert len(challenge["intended_failure_modes"]) >= 2
        assert len(challenge["ambiguity_controls"]) >= 2


def test_v2_reject_priority_is_encoded_without_label_leak() -> None:
    runtime = {
        row["sample_id"]: row
        for row in _jsonl(PB / f"runtime/goal_to_terminal/{DATASET}.jsonl")
    }
    truth = {
        row["sample_id"]: row
        for row in _jsonl(PB / f"truth/goal_to_terminal/{DATASET}.truth.jsonl")
    }
    row = truth["PB1-GOAL-090"]
    assert row["expected"]["terminal_decision"] == "reject"
    assert row["decision_basis"]["missing_critical_facts"]
    assert row["decision_basis"]["governance_violations"]
    public_text = json.dumps(runtime["PB1-GOAL-090"], ensure_ascii=False).casefold()
    assert '"expected"' not in public_text
    assert '"decision_basis"' not in public_text


def test_v2_freeze_hashes_match_generated_files() -> None:
    freeze = json.loads((PB / f"audit/{DATASET}/freeze_manifest.json").read_text(encoding="utf-8"))
    for relpath, expected in freeze["file_hashes"].items():
        assert hashlib.sha256((ROOT / relpath).read_bytes()).hexdigest() == expected
