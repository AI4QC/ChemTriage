import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from chemconsensus.consensus.engine import PlanningState, ReviewState, ArbitrationState, RevisionState, EscalationState, ConsensusState
from chemconsensus.consensus.protocol import StateContext
from chemconsensus.models.schemas import ConsensusDecision, RiskLevel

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

@pytest.mark.asyncio
async def test_revision_returns_to_review(mock_protocol, state_context):
    state = RevisionState()
    
    state_context.plan = MagicMock()
    
    new_plan = MagicMock()
    new_plan.model_dump_json.return_value = '{"foo": "bar2"}'
    mock_protocol._mock_revised_plan = MagicMock(return_value=new_plan)
    
    next_state = await state.execute(mock_protocol, state_context)
    
    assert next_state == ConsensusState.REVIEW
    assert state_context.round_num == 2
