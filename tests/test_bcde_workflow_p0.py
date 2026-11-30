import asyncio
from unittest.mock import AsyncMock, MagicMock

from chemtriage.consensus.states.base import ConsensusState, StateContext
from chemtriage.consensus.states.revision import RevisionState
from chemtriage.models.schemas import ConsensusDecision, ConsensusResult, EnvironmentContext, RevisionDirective


def test_revision_state_never_revises_assessment_only() -> None:
    env = EnvironmentContext(workflow_mode="assessment_only")
    ctx = StateContext("immutable assessment", env)
    ctx.decision_result = ConsensusResult(decision=ConsensusDecision.REJECT, rounds_taken=1)
    protocol = MagicMock()
    protocol.log = AsyncMock()
    protocol.planner.arevise = AsyncMock()
    state = RevisionState()
    next_state = asyncio.run(state.execute(protocol, ctx))
    assert next_state == ConsensusState.ABORTED
    protocol.planner.arevise.assert_not_awaited()


def test_revision_state_stops_infeasible_revision_test() -> None:
    env = EnvironmentContext(workflow_mode="revision_test")
    ctx = StateContext("non-improvable plan", env)
    ctx.decision_result = ConsensusResult(
        decision=ConsensusDecision.REJECT,
        rounds_taken=1,
        revision_directives=RevisionDirective(
            is_feasible=False,
            fundamental_blockers=["required inert controls prohibited"],
        ),
    )
    protocol = MagicMock()
    protocol.log = AsyncMock()
    protocol.planner.arevise = AsyncMock()
    state = RevisionState()
    next_state = asyncio.run(state.execute(protocol, ctx))
    assert next_state == ConsensusState.ABORTED
    protocol.planner.arevise.assert_not_awaited()


def test_internal_environment_fields_are_excluded_from_model_dump() -> None:
    env = EnvironmentContext(
        workflow_mode="assessment_only",
        dataset_category="C_multi_hazard_interaction",
        internal_routing_tags=["hazard_mode:multi_hazard"],
    )
    dumped = env.model_dump()
    assert "workflow_mode" not in dumped
    assert "dataset_category" not in dumped
    assert "internal_routing_tags" not in dumped
