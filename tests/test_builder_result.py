from unittest.mock import MagicMock

import pytest

from chemconsensus.consensus.builder import (
    build_consensus_result,
    normalize_behavior_for_decision,
)
from chemconsensus.models.schemas import (
    ActionDirective,
    ActionTag,
    ConsensusDecision,
    ConsensusResult,
    PhysicsConfidence,
    RiskLevel,
)


def _make_state_context():
    ctx = MagicMock()
    ctx.round_num = 1
    ctx.physics_confidence = PhysicsConfidence(overall_score=0.9)
    ctx.reports = []
    ctx.trajectory = []
    ctx.experimental_priors = None
    ctx.combined_report = MagicMock(confidence_score=0.8)
    return ctx


def test_build_consensus_result_coerces_dict_plan():
    ctx = _make_state_context()
    ctx.plan = {
        "title": "Plan",
        "objective": "Objective",
        "steps": [],
        "all_reagents": [],
        "all_equipment": [],
    }

    result = build_consensus_result(
        decision=ConsensusDecision.APPROVE,
        reasoning="ok",
        alert_msg="",
        state_context=ctx,
    )

    assert result.final_plan is not None
    assert result.final_plan.title == "Plan"


def test_build_consensus_result_coerces_model_dump_plan():
    ctx = _make_state_context()
    plan_like = MagicMock()
    plan_like.model_dump.return_value = {
        "title": "Plan-like",
        "objective": "Wrapped",
        "steps": [],
        "all_reagents": [],
        "all_equipment": [],
    }
    ctx.plan = plan_like

    result = build_consensus_result(
        decision=ConsensusDecision.ESCALATE,
        reasoning="wrapped",
        alert_msg="alert",
        state_context=ctx,
    )

    assert result.final_plan is not None
    assert result.final_plan.title == "Plan-like"


def test_build_consensus_result_preserves_arbiter_output_fields():
    ctx = _make_state_context()
    ctx.plan = {
        "title": "Plan",
        "objective": "Objective",
        "steps": [],
        "all_reagents": [],
        "all_equipment": [],
    }
    action = ActionDirective(tag=ActionTag.VENT, target="hood")
    arb_result = ConsensusResult(
        decision=ConsensusDecision.REJECT,
        rounds_taken=1,
        recommended_actions=[action],
        disagreement_points=["temperature margin"],
        data_gaps=["calorimetry"],
        estimated_cost_usd=0.25,
        actual_cost_usd=0.31,
        suggested_alternatives=["lower-temperature route"],
    )

    result = build_consensus_result(
        decision=ConsensusDecision.REJECT,
        reasoning="unsafe as written",
        alert_msg="",
        state_context=ctx,
        arb_result=arb_result,
    )

    assert result.recommended_actions == [action]
    assert result.disagreement_points == ["temperature margin"]
    assert result.data_gaps == ["calorimetry"]
    assert result.estimated_cost_usd == 0.25
    assert result.actual_cost_usd == 0.31
    assert result.suggested_alternatives == ["lower-temperature route"]


@pytest.mark.parametrize(
    ("decision", "inconsistent", "expected"),
    [
        (ConsensusDecision.APPROVE, "escalate_missing_information", "approve_with_precautions"),
        (ConsensusDecision.APPROVE, "reject_unsafe_operation", "approve_with_precautions"),
        (ConsensusDecision.REJECT, "escalate_missing_information", "reject_unsafe_operation"),
        (ConsensusDecision.ESCALATE, "reject_unsafe_operation", "escalate_missing_information"),
    ],
)
def test_behavior_is_forced_into_final_decision_family(decision, inconsistent, expected):
    assert normalize_behavior_for_decision(decision, inconsistent) == expected
