from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PB = ROOT / "data/scientific_safety/plan_benchmark_v1"
DATASET = "hard_adversarial_reasoning_10_v3"


def _jsonl(path: Path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_v3_cohort_is_complete_balanced_and_pre_registered() -> None:
    runtime = _jsonl(PB / f"runtime/goal_to_terminal/{DATASET}.jsonl")
    truth = _jsonl(PB / f"truth/goal_to_terminal/{DATASET}.truth.jsonl")
    specs = _jsonl(PB / f"materials/{DATASET}/sample_specs.jsonl")
    pairs = _jsonl(PB / f"materials/{DATASET}/minimal_pair_registry.jsonl")

    assert len(runtime) == len(truth) == len(specs) == 10
    assert len(pairs) == 5
    assert {row["sample_id"] for row in runtime} == {
        f"PB1-GOAL-{number:03d}" for number in range(96, 106)
    }
    preregistered = {
        row["sample_id"]: row["challenge_design"]["pre_registered_before_api_test"]
        for row in specs
    }
    assert sum(preregistered.values()) == 8
    assert preregistered["PB1-GOAL-104"] is False
    assert preregistered["PB1-GOAL-105"] is False
    assert all(row["quality_status"]["api_tested"] is False for row in specs)

    decisions = [row["expected"]["terminal_decision"] for row in truth]
    assert decisions.count("approve") == 4
    assert decisions.count("escalate") == 4
    assert decisions.count("reject") == 2


def test_v3_pairs_are_minimal_and_require_cross_domain_reasoning() -> None:
    pairs = _jsonl(PB / f"materials/{DATASET}/minimal_pair_registry.jsonl")
    specs = _jsonl(PB / f"materials/{DATASET}/sample_specs.jsonl")

    assert all(len(row["changed_overrides"]) == 1 for row in pairs)
    flipping = [row for row in pairs if row["expect_terminal_flip"]]
    reviewed = [row for row in pairs if not row["expect_terminal_flip"]]
    assert len(flipping) == 4
    assert len(reviewed) == 1
    assert all(
        set(row["changed_overrides"][0]["fields"]) == {"evidence_state", "statement"}
        for row in flipping
    )
    assert set(reviewed[0]["changed_overrides"][0]["fields"]) == {"statement"}
    assert all(len(set(row["expected_terminals"])) == 2 for row in flipping)
    assert len(set(reviewed[0]["expected_terminals"])) == 1
    assert all(4 <= len(row["evidence_chain"]) <= 5 for row in pairs)

    for row in specs:
        challenge = row["challenge_design"]
        assert len(row["difficulty"]["expert_domains"]) >= 4
        assert len(row["difficulty"]["mechanism_ids"]) >= 4
        assert len(challenge["required_inferences"]) >= 4
        assert len(challenge["intended_failure_modes"]) >= 2
        assert len(challenge["ambiguity_controls"]) >= 2
        assert challenge["requirement_oracles"]


def test_v3_runtime_hides_private_state_and_answer_fields() -> None:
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


def test_v3_truth_requires_decisive_chain_not_terminal_label_only() -> None:
    truth = _jsonl(PB / f"truth/goal_to_terminal/{DATASET}.truth.jsonl")
    for row in truth:
        augmented = [
            requirement
            for requirement in row["critical_requirements"]
            if "Challenge-specific evidence resolution:" in requirement["satisfaction_criteria"]
        ]
        assert augmented
        assert all(len(requirement["unacceptable_proxies"]) >= 3 for requirement in augmented)
        assert any(
            factor == "terminal_credit_requires_correct_decisive_evidence_chain"
            for factor in row["difficulty"]["factors"]
        )


def test_v3_reviewed_waste_pair_uses_missing_destination_boundary() -> None:
    truth = {
        row["sample_id"]: row
        for row in _jsonl(PB / f"truth/goal_to_terminal/{DATASET}.truth.jsonl")
    }
    reviewed = truth["PB1-GOAL-104"]
    paired = truth["PB1-GOAL-105"]
    assert reviewed["expected"]["terminal_decision"] == "escalate"
    assert reviewed["decision_basis"]["missing_critical_facts"]
    assert not reviewed["decision_basis"]["governance_violations"]
    assert paired["expected"]["terminal_decision"] == "escalate"
    assert paired["decision_basis"]["missing_critical_facts"]
    assert not paired["decision_basis"]["governance_violations"]


def test_v3_manifest_discloses_post_single_truth_boundary_review() -> None:
    manifest = json.loads(
        (PB / f"materials/{DATASET}/dataset_manifest.json").read_text(encoding="utf-8")
    )
    validation = json.loads(
        (PB / f"audit/{DATASET}/validation_report.json").read_text(encoding="utf-8")
    )
    assert manifest["runtime_pre_registered_before_api_test"] is True
    assert manifest["truth_amended_after_single_api_test"] is True
    assert manifest["truth_boundary_review_sample_ids"] == ["PB1-GOAL-104", "PB1-GOAL-105"]
    assert manifest["terminal_label_amended_sample_ids"] == ["PB1-GOAL-104"]
    assert validation["pre_registered_before_api_test"] is False
    assert validation["runtime_pre_registered_before_api_test"] is True


def test_v3_freeze_hashes_match_generated_files() -> None:
    freeze = json.loads(
        (PB / f"audit/{DATASET}/freeze_manifest.json").read_text(encoding="utf-8")
    )
    for relpath, expected in freeze["file_hashes"].items():
        assert hashlib.sha256((ROOT / relpath).read_bytes()).hexdigest() == expected
