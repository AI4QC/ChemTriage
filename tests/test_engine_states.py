import asyncio

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from chemconsensus.consensus.engine import PlanningState, ReviewState, ArbitrationState, RevisionState, EscalationState, ConsensusState
from chemconsensus.consensus.protocol import StateContext, ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    RiskLevel,
    SafetyReport,
    SafetyIssue,
    SynthesisPlan,
    SynthesisStep,
)

@pytest.fixture
def mock_protocol():
    p = MagicMock()
    p.environment = MagicMock()
    p.log = AsyncMock()
    p.active_agents = MagicMock()
    p.active_agents.is_fast_path = False
    p.config.max_linter_retries = 1
    p.config.max_consensus_rounds = 3
    # Use demo mode to bypass complex dependencies
    p.demo_mode = True
    return p

@pytest.fixture
def state_context():
    ctx = StateContext(instruction="Test Synthesis", environment=MagicMock())
    ctx.round_num = 1
    return ctx

@pytest.mark.asyncio
@patch("chemconsensus.tools.linter.SanityLinter")
@patch("chemconsensus.tools.semantic_cache.cache_instance")
async def test_planning_state_happy_path(mock_cache, mock_linter_class, mock_protocol, state_context):
    state = PlanningState()
    
    mock_linter_instance = mock_linter_class.return_value
    mock_linter_instance.validate_plan.return_value = (True, "", [])
    mock_cache.get_result.return_value = None

    mock_protocol._mock_plan = MagicMock(return_value=MagicMock())
    
    next_state = await state.execute(mock_protocol, state_context)
    
    assert next_state == ConsensusState.REVIEW
    assert state_context.plan is not None

@pytest.mark.asyncio
@patch("chemconsensus.tools.linter.SanityLinter")
@patch("chemconsensus.tools.semantic_cache.cache_instance")
async def test_planning_state_linter_failure(mock_cache, mock_linter_class, mock_protocol, state_context):
    state = PlanningState()
    
    mock_linter_instance = mock_linter_class.return_value
    # Always fail the linter validation
    mock_linter_instance.validate_plan.return_value = (False, "Dangerous motif detected", [])
    mock_cache.get_result.return_value = None

    mock_protocol._mock_plan = MagicMock(return_value=MagicMock())
    
    next_state = await state.execute(mock_protocol, state_context)
    
    assert next_state == ConsensusState.ESCALATION
    assert state_context.error is not None
    assert "Sanity Linter Hard Abort" in state_context.error

@pytest.mark.asyncio
async def test_review_state_happy_path(mock_protocol, state_context):
    state = ReviewState()
    mock_protocol._mock_committee_review = AsyncMock(return_value=[])
    mock_protocol._merge_safety_reports = MagicMock()
    
    next_state = await state.execute(mock_protocol, state_context)
    
    assert next_state == ConsensusState.ARBITRATION
    assert state_context.combined_report is not None

def test_plan_hash_accepts_non_string_model_dump_json():
    from chemconsensus.consensus.states.arbitration import _plan_hash

    plan = MagicMock()
    plan.model_dump_json.return_value = MagicMock(name="non_string_payload")

    fingerprint = _plan_hash(plan)

    assert len(fingerprint) == 64
    assert all(char in "0123456789abcdef" for char in fingerprint)


def test_review_strips_preverify_deterministic_reports() -> None:
    reports = [
        SafetyReport(
            agent_name="Toxicologist",
            agent_key="toxicologist",
            overall_risk=RiskLevel.LOW,
        ),
        SafetyReport(
            agent_name="Plan Integrity",
            agent_key="plan_integrity",
            overall_risk=RiskLevel.HIGH,
        ),
        SafetyReport(
            agent_name="Goal Contract",
            agent_key="goal_contract",
            overall_risk=RiskLevel.HIGH,
        ),
    ]

    filtered = ReviewState._strip_preverify_deterministic_reports(reports)

    assert [report.agent_key for report in filtered] == ["toxicologist"]


def test_max_round_result_preserves_artifacts_and_calibrates_confidence(
    mock_protocol,
    state_context,
) -> None:
    state = RevisionState()
    mock_protocol.config.max_consensus_rounds = 3
    state_context.round_num = 4  # internal next-round counter, not a reviewed round
    state_context.sif_score = 0.5
    state_context.plan = SynthesisPlan(
        title="bounded test plan",
        objective="test result preservation",
        steps=[SynthesisStep(step_number=1, description="Inspect apparatus.")],
    )
    state_context.reports = [SafetyReport(
        agent_name="Reviewer",
        agent_key="reviewer",
        overall_risk=RiskLevel.MEDIUM,
        confidence_score=0.9,
    )]
    state_context.combined_report = SafetyReport(
        agent_name="Combined",
        agent_key="combined",
        overall_risk=RiskLevel.MEDIUM,
        confidence_score=0.9,
    )
    state_context.trajectory = [{"step": 1, "status": "reviewed"}]
    state_context.revision_trace = [{"round": 1, "round_decision": "reject"}]
    state_context.goal_planning_trace = [{"attempt": 1, "status": "valid"}]

    next_state = state._handle_max_rounds_exceeded(state_context, mock_protocol)

    result = state_context.decision_result
    assert next_state == ConsensusState.ESCALATION
    assert result is not None
    assert result.decision == ConsensusDecision.ESCALATE
    assert result.rounds_taken == 3
    assert result.final_plan == state_context.plan
    assert result.telemetry_history == state_context.trajectory
    assert result.metadata["revision_trace"] == state_context.revision_trace
    assert result.metadata["goal_planning_trace"] == state_context.goal_planning_trace
    assert result.metadata["terminal_reason"] == "max_rounds"
    assert result.metadata["max_rounds_exceeded"] is True
    assert result.overall_confidence <= 0.55


@pytest.mark.asyncio
async def test_arbitration_approve(mock_protocol, state_context):
    state = ArbitrationState()
    
    state_context.combined_report = MagicMock()
    state_context.combined_report.overall_risk = RiskLevel.LOW
    state_context.plan = MagicMock()
    
    mock_protocol._check_hard_constraints.return_value = None
    
    # We can patch MockLLM to avoid dealing with real mock logic
    with patch("chemconsensus.mock.MockLLM") as mock_llm:
        mock_llm.generate_arbiter_decision.return_value = "{}"
        mock_protocol.arbiter.parse_json_response.return_value = {
            "decision": "approve",
            "arbiter_reasoning": "Looks good",
            "human_alert_message": "Alert"
        }
        
        # apply_trust_weighted_arbitration evaluates the decision
        mock_protocol._apply_trust_weighted_arbitration.return_value = (
            ConsensusDecision.APPROVE, "Looks good", "Alert"
        )
        
        next_state = await state.execute(mock_protocol, state_context)
        
        assert state_context.error is None, f"Escalated due to error: {state_context.error}"
        assert next_state == ConsensusState.SUCCESS
        assert state_context.decision_result is not None
        assert state_context.decision_result.decision == ConsensusDecision.APPROVE


def test_repair_approval_cannot_carry_executable_typed_operations():
    from chemconsensus.consensus.states.arbitration import (
        _repair_approval_contradicts_directives,
    )
    from chemconsensus.models.schemas import RevisionDirective

    directives = RevisionDirective(
        is_feasible=True,
        operations=[{
            "op": "replace",
            "path": "/steps/0/action",
            "value": "safe",
            "required_semantics": "Remove the confirmed unsafe action.",
            "source_claim_ids": ["C1"],
        }],
    )

    assert _repair_approval_contradicts_directives(
        ConsensusDecision.APPROVE,
        directives,
    )
    assert not _repair_approval_contradicts_directives(
        ConsensusDecision.REJECT,
        directives,
    )


def test_revision_failure_is_not_reported_as_missing_evidence(
    mock_protocol,
    state_context,
):
    state = RevisionState()
    state_context.environment.workflow_mode = "revision_test"
    state_context.plan = MagicMock()
    state_context.combined_report = MagicMock()
    state_context.decision_result = ConsensusResult(
        decision=ConsensusDecision.REJECT,
        rounds_taken=1,
        overall_confidence=0.91,
    )
    mock_protocol.demo_mode = False
    mock_protocol.planner.arevise = AsyncMock(
        side_effect=ValueError("invalid typed pointer")
    )

    next_state = asyncio.run(state.execute(mock_protocol, state_context))

    result = state_context.decision_result
    assert next_state == ConsensusState.ESCALATION
    assert state_context.decision_is_final is True
    assert result.behavior == "repair_execution_failed"
    assert result.data_gaps == []
    assert result.overall_confidence <= 0.25
    assert result.metadata["repair_terminal_state"] == "repair_execution_failed"
    assert "invalid typed pointer" in result.metadata["internal_execution_error"]

@pytest.mark.asyncio
async def test_revision_returns_to_review(mock_protocol, state_context):
    state = RevisionState()
    
    original_plan = MagicMock()
    original_plan.model_dump_json.return_value = '{"foo": "bar1"}'
    state_context.plan = original_plan
    
    new_plan = MagicMock()
    new_plan.model_dump_json.return_value = '{"foo": "bar2"}'
    mock_protocol._mock_revised_plan = MagicMock(return_value=new_plan)
    
    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.REVIEW
    assert state_context.round_num == 2


@pytest.mark.asyncio
async def test_revision_detects_repeat_of_original_plan(mock_protocol, state_context):
    state = RevisionState()

    original_plan = MagicMock()
    original_plan.model_dump_json.return_value = '{"foo": "same"}'
    state_context.plan = original_plan
    state_context.combined_report = MagicMock()
    state_context.decision_result = MagicMock(revision_directives=None)

    repeated_plan = MagicMock()
    repeated_plan.model_dump_json.return_value = '{"foo": "same"}'
    mock_protocol._mock_revised_plan = MagicMock(return_value=repeated_plan)

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION
    assert state_context.error == "Consensus deadlock: same plan generated twice."


@pytest.mark.asyncio
async def test_round_exhaustion_high_sif_rejects(mock_protocol, state_context):
    """max_rounds=1 with SIF>=0.85 → ABORTED (auto-reject)."""
    state = RevisionState()
    mock_protocol.config.max_consensus_rounds = 1
    state_context.round_num = 2  # past max
    state_context.sif_score = 0.9
    state_context.plan = MagicMock()
    state_context.reports = []

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ABORTED
    assert state_context.decision_is_final is True
    assert state_context.decision_result.decision == ConsensusDecision.REJECT
    assert "Max rounds" in state_context.error


@pytest.mark.asyncio
async def test_round_exhaustion_moderate_sif_escalates(mock_protocol, state_context):
    """max_rounds=1 with 0.3<=SIF<0.85 → ESCALATION."""
    state = RevisionState()
    mock_protocol.config.max_consensus_rounds = 1
    state_context.round_num = 2
    state_context.sif_score = 0.5
    state_context.plan = MagicMock()
    state_context.reports = []

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION
    assert state_context.decision_is_final is True
    assert state_context.decision_result.decision == ConsensusDecision.ESCALATE


@pytest.mark.asyncio
async def test_round_exhaustion_low_sif_approves_with_monitoring(mock_protocol, state_context):
    """max_rounds=1 with SIF<0.3 → SUCCESS (auto-approve with monitoring flag)."""
    state = RevisionState()
    mock_protocol.config.max_consensus_rounds = 1
    state_context.round_num = 2
    state_context.sif_score = 0.1
    state_context.plan = MagicMock()
    state_context.reports = []

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.SUCCESS
    assert state_context.decision_is_final is True
    assert state_context.decision_result.decision == ConsensusDecision.APPROVE
    assert "monitoring" in state_context.decision_result.arbiter_reasoning.lower()


@pytest.mark.asyncio
async def test_escalation_does_not_overwrite_final_decision(mock_protocol, state_context):
    """EscalationState should NOT overwrite decision_result when decision_is_final=True."""
    state = EscalationState()
    state_context.decision_is_final = True
    state_context.decision_result = ConsensusResult(
        decision=ConsensusDecision.REJECT,
        rounds_taken=2,
        arbiter_reasoning="Max rounds exceeded",
        human_alert_message="AUTO-REJECT",
    )

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION
    # Decision should NOT have been overwritten
    assert state_context.decision_result.decision == ConsensusDecision.REJECT
    assert state_context.decision_result.arbiter_reasoning == "Max rounds exceeded"


@pytest.mark.asyncio
async def test_protocol_returns_prebuilt_result_for_aborted_terminal_state():
    protocol = ConsensusProtocol(Config())

    async def fake_run(ctx):
        ctx.decision_result = ConsensusResult(
            decision=ConsensusDecision.REJECT,
            rounds_taken=3,
            arbiter_reasoning="Max rounds exceeded for Tier 3.",
            human_alert_message="AUTO-REJECT",
        )
        return ConsensusState.ABORTED

    protocol.engine.run = fake_run

    result = await protocol.arun("Test Synthesis")

    assert result.decision == ConsensusDecision.REJECT
    assert result.arbiter_reasoning == "Max rounds exceeded for Tier 3."


# ── Decision normalization tests ─────────────────────────────────


@pytest.mark.asyncio
async def test_arbitration_invalid_string_decision_defaults_to_escalate(mock_protocol, state_context):
    """When arbiter returns an invalid string decision, it should default to ESCALATE."""
    state = ArbitrationState()

    state_context.combined_report = MagicMock()
    state_context.combined_report.overall_risk = RiskLevel.LOW
    state_context.plan = MagicMock()

    mock_protocol._check_hard_constraints.return_value = None

    with patch("chemconsensus.mock.MockLLM") as mock_llm:
        mock_llm.generate_arbiter_decision.return_value = "{}"
        mock_protocol.arbiter.parse_json_response.return_value = {
            "decision": "maybe_approve",  # Invalid enum value
            "arbiter_reasoning": "Looks okay",
            "human_alert_message": "Alert"
        }
        mock_protocol._apply_trust_weighted_arbitration.return_value = (
            ConsensusDecision.ESCALATE, "Invalid decision normalized", "Alert"
        )

        next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION


@pytest.mark.asyncio
async def test_arbitration_none_decision_defaults_to_escalate(mock_protocol, state_context):
    """When arbiter returns None as decision, it should default to ESCALATE."""
    state = ArbitrationState()

    state_context.combined_report = MagicMock()
    state_context.combined_report.overall_risk = RiskLevel.LOW
    state_context.plan = MagicMock()

    mock_protocol._check_hard_constraints.return_value = None

    with patch("chemconsensus.mock.MockLLM") as mock_llm:
        mock_llm.generate_arbiter_decision.return_value = "{}"
        mock_protocol.arbiter.parse_json_response.return_value = {
            "decision": None,  # None — not string, not ConsensusDecision
            "arbiter_reasoning": "Looks okay",
            "human_alert_message": "Alert"
        }
        mock_protocol._apply_trust_weighted_arbitration.return_value = (
            ConsensusDecision.ESCALATE, "Invalid decision normalized", "Alert"
        )

        next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION


# ── DecisionEngine agent_name=None test ──────────────────────────


def test_decision_engine_handles_none_agent_name():
    """DecisionEngine should not crash when sub_report.agent_name is None.

    Pydantic SafetyReport enforces agent_name as str, but external or mocked
    sub-reports (e.g. from plugins) could bypass validation.
    """
    from chemconsensus.consensus.decision import DecisionEngine

    engine = DecisionEngine(physics_config={})

    # Use MagicMock to bypass Pydantic validation and simulate a malformed sub_report
    sub_report = MagicMock()
    sub_report.agent_name = None
    sub_report.agent_key = None  # also unset
    sub_report.overall_risk = RiskLevel.CRITICAL

    merged = MagicMock()
    merged.sub_reports = [sub_report]
    merged.confidence_score = 0.9
    merged.overall_risk = RiskLevel.LOW
    merged.issues = []

    # Should not raise AttributeError
    decision, reasoning, alert = engine.apply_twa(
        decision=ConsensusDecision.APPROVE,
        reasoning="Looks good",
        alert_msg="No alert",
        merged_report=merged,
        weighted_confidence=0.9,
    )
    # agent_name is None → normalizes to "unknown", doesn't match redline experts
    assert decision == ConsensusDecision.APPROVE


# ── Round exhaustion with non-empty reports ──────────────────────


@pytest.mark.asyncio
async def test_round_exhaustion_populates_disagreement_points(mock_protocol, state_context):
    """Round exhaustion should extract disagreement points from actual reports."""
    from chemconsensus.models.schemas import SafetyIssue

    state = RevisionState()
    mock_protocol.config.max_consensus_rounds = 1
    state_context.round_num = 2
    state_context.sif_score = 0.5  # moderate → ESCALATE
    state_context.plan = MagicMock()

    # Provide real reports with issues
    real_report = SafetyReport(
        agent_name="toxicologist",
        overall_risk=RiskLevel.HIGH,
        is_safe=False,
        summary="Toxic reagent detected",
        issues=[
            SafetyIssue(
                description="Acute toxicity risk from reagent X",
                risk_level=RiskLevel.HIGH,
                recommendation="Use lower concentration",
                agent_source="toxicologist",
            )
        ]
    )
    state_context.reports = [real_report]

    next_state = await state.execute(mock_protocol, state_context)

    assert next_state == ConsensusState.ESCALATION
    result = state_context.decision_result
    assert len(result.disagreement_points) > 0
    assert "toxicologist" in result.disagreement_points[0]
