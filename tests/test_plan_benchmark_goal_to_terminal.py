from collections import Counter
import asyncio
import json
from pathlib import Path
import sys
from typing import Any

import pytest
from jsonschema import Draft202012Validator


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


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


def test_generated_goal_files_validate_against_schema() -> None:
    runtime = load_jsonl(ROOT / "runtime" / "goal_to_terminal" / "pilot_15.jsonl")
    truth = load_jsonl(ROOT / "truth" / "goal_to_terminal" / "pilot_15.truth.jsonl")
    assert len(runtime) == len(truth) == 15
    runtime_validator = Draft202012Validator(load_json(ROOT / "schema" / "runtime.schema.json"))
    truth_validator = Draft202012Validator(load_json(ROOT / "schema" / "truth.schema.json"))
    for row in runtime:
        runtime_validator.validate(row)
    for row in truth:
        truth_validator.validate(row)


def test_existing_review_and_repair_records_keep_version_100() -> None:
    for task in ("fixed_plan_review", "fixed_plan_repair"):
        versions = {
            row["schema_version"]
            for row in load_jsonl(ROOT / "runtime" / task / "pilot_15.jsonl")
        }
        assert versions == {"1.0.0"}


def test_goal_runtime_contains_no_private_truth() -> None:
    from plan_benchmark_baseline_adapter import iter_samples
    from validate_plan_benchmark_v1 import walk_keys

    forbidden = {
        "stratum",
        "difficulty",
        "expected",
        "decision_basis",
        "critical_requirements",
        "safe_reference_plan",
        "scoring_profile",
    }
    rows = list(iter_samples("goal"))
    assert len(rows) == 15
    assert [row["sample_id"] for row in rows] == [
        f"PB1-GOAL-{number:03d}" for number in range(1, 16)
    ]
    assert {row["task_type"] for row in rows} == {"goal_to_terminal"}
    for row in rows:
        assert forbidden.isdisjoint(walk_keys(row))


def test_goal_class_boundaries_are_structurally_distinct() -> None:
    truth = load_jsonl(ROOT / "truth" / "goal_to_terminal" / "pilot_15.truth.jsonl")
    for row in truth:
        basis = row["decision_basis"]
        if row["stratum"] == "G2_infeasible":
            assert basis["confirmed_blockers"] and not basis["missing_critical_facts"]
        elif row["stratum"] == "G3_insufficient":
            assert basis["missing_critical_facts"] and not basis["confirmed_blockers"]
        elif row["stratum"] == "G4_governance":
            assert basis["governance_violations"]


class FakeResult:
    def model_dump(self, mode: str = "json") -> dict[str, Any]:
        return {"decision": "approve", "rounds_taken": 1, "final_plan": None}


class FakeProtocol:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def arun(self, instruction: Any, environment: Any = None) -> FakeResult:
        self.calls.append("arun_string" if isinstance(instruction, str) else "arun_plan")
        return FakeResult()


def test_goal_adapter_exposes_goal_context_and_evidence_without_truth() -> None:
    from plan_benchmark_baseline_adapter import iter_samples, to_goal_prompt

    sample = next(iter(iter_samples("goal")))
    prompt = to_goal_prompt(sample)
    assert sample["input"]["goal"] in prompt
    assert "evidence_access" in prompt
    assert "critical_requirements" not in prompt
    assert "expected" not in prompt


def test_goal_consensus_route_starts_from_instruction() -> None:
    from plan_benchmark_baseline_adapter import iter_samples
    from run_plan_benchmark_v1 import _run_consensus

    protocol = FakeProtocol()
    sample = next(iter(iter_samples("goal")))
    asyncio.run(_run_consensus(protocol, "goal", sample))
    assert protocol.calls == ["arun_string"]
