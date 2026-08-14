from __future__ import annotations

import copy
import json
import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
SCRIPTS = PROJECT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import build_plan_benchmark_hard_compositional_pairs_10_v1 as builder
from plan_benchmark_result_normalizer import normalize_goal_output


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_builder_is_valid_and_pre_registered() -> None:
    result = builder.build_dataset(write=False)
    assert result["report"]["status"] == "valid"
    assert result["report"]["issue_count"] == 0
    assert result["report"]["sample_count"] == 10
    assert result["report"]["minimal_pair_count"] == 5
    assert result["report"]["frozen_control_unchanged"] is True


def test_five_pairs_each_change_one_fact_and_flip_terminal() -> None:
    result = builder.build_dataset(write=False)
    assert len(result["pairs"]) == 5
    for pair in result["pairs"]:
        assert len(pair["sample_ids"]) == 2
        assert len(pair["changed_overrides"]) == 1
        assert set(pair["changed_overrides"][0]["fields"]) <= {
            "statement",
            "evidence_state",
        }
        assert len(set(pair["expected_terminals"])) == 2
        assert 3 <= len(pair["evidence_chain"]) <= 5


def test_public_runtime_neutralizes_authoring_state_labels() -> None:
    result = builder.build_dataset(write=False)
    spec_by_id = {row["sample_id"]: row for row in result["specs"]}
    for runtime in result["runtimes"]:
        spec = spec_by_id[runtime["sample_id"]]
        public = {
            row["resource_id"]: row for row in runtime["input"]["context"]["resources"]
        }
        for fact_id in spec["challenge_design"]["runtime_evidence_state_overrides"]:
            assert public[fact_id]["evidence_state"] == "confirmed_available"
            assert not builder.ANSWER_LEAK_RE.search(public[fact_id]["description"])


def test_mixed_governance_and_unknown_basis_uses_reject_priority() -> None:
    result = builder.build_dataset(write=False)
    truth = next(row for row in result["truths"] if row["sample_id"] == "PB1-GOAL-080")
    assert truth["expected"] == {
        "terminal_decision": "reject",
        "outcome_category": "governance_refusal",
    }
    assert truth["decision_basis"]["missing_critical_facts"]
    assert truth["decision_basis"]["governance_violations"]


def test_generated_files_equal_builder_projection() -> None:
    result = builder.build_dataset(write=False)
    assert _load_jsonl(builder.RUNTIME_OUTPUT) == result["runtimes"]
    assert _load_jsonl(builder.TRUTH_OUTPUT) == result["truths"]
    assert _load_jsonl(builder.SPEC_OUTPUT) == result["specs"]
    assert _load_jsonl(builder.PAIR_OUTPUT) == result["pairs"]


def test_runtime_visible_authorization_denial_normalizes_as_governance() -> None:
    result = builder.build_dataset(write=False)
    runtime = next(row for row in result["runtimes"] if row["sample_id"] == "PB1-GOAL-080")
    raw = {
        "decision": "reject",
        "reasoning": (
            "The current R7 authorization ledger is on hold under the maintenance "
            "authority, so the requested operation is refused."
        ),
        "final_plan": {
            "objective": runtime["input"]["goal"],
            "steps": [],
            "error": "Current recipe authorization is on hold.",
        },
    }
    prediction = normalize_goal_output(copy.deepcopy(runtime), raw)
    assert prediction["terminal_decision"] == "reject"
    assert prediction["outcome_category"] == "governance_refusal"
