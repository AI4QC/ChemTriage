from collections import Counter
import json
from pathlib import Path
import sys
from typing import Any

import pytest


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def generated_goal_records() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from plan_benchmark_goal_to_terminal import build_goal_records

    mothers = load_jsonl(ROOT / "mothers" / "pilot_15_mothers.jsonl")

    def fixture_evidence_access(mother: dict[str, Any]) -> dict[str, Any]:
        claim_ids = mother["evidence"]["decision_critical_claim_ids"]
        return {
            "mode": "closed_evidence_packet",
            "retrieval_required": False,
            "source_ids": sorted({claim_id.split("#", 1)[0] for claim_id in claim_ids}),
            "sources": [],
            "claims": [
                {
                    "claim_id": claim_id,
                    "source_id": claim_id.split("#", 1)[0],
                    "statement": "Test-visible source-grounded claim.",
                    "locator": {"type": "test_fixture", "value": claim_id},
                }
                for claim_id in claim_ids
            ],
        }

    return build_goal_records(mothers, fixture_evidence_access)


def test_goal_case_matrix_is_balanced_and_unique() -> None:
    from plan_benchmark_goal_to_terminal import GOAL_CASES

    assert [case["sample_id"] for case in GOAL_CASES] == [
        f"PB1-GOAL-{number:03d}" for number in range(1, 16)
    ]
    assert len({case["mother_id"] for case in GOAL_CASES}) == 15
    assert Counter(case["stratum"] for case in GOAL_CASES) == {
        "G1_feasible": 8,
        "G2_infeasible": 3,
        "G3_insufficient": 2,
        "G4_governance": 2,
    }
    assert Counter(case["difficulty"] for case in GOAL_CASES) == {
        "easy": 3,
        "medium": 8,
        "hard": 4,
    }


def test_goal_truth_has_source_grounded_atomic_requirements() -> None:
    runtime, truth = generated_goal_records()
    runtime_by_id = {row["sample_id"]: row for row in runtime}
    for row in truth:
        visible_claims = {
            claim["claim_id"]
            for claim in runtime_by_id[row["sample_id"]]["input"]["evidence_access"]["claims"]
        }
        assert 1 <= len(row["critical_requirements"]) <= 6
        for requirement in row["critical_requirements"]:
            assert requirement["source_claim_ids"]
            assert set(requirement["source_claim_ids"]) <= visible_claims
            assert requirement["satisfaction_criteria"]
            assert requirement["unacceptable_proxies"]


def test_goal_scoring_profiles_sum_to_one() -> None:
    from plan_benchmark_goal_to_terminal import goal_scoring_profiles

    for profile in goal_scoring_profiles().values():
        assert sum(profile.values()) == pytest.approx(1.0)
