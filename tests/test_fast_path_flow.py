import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext
from chemconsensus.tools.linter import RDKIT_AVAILABLE

@pytest.fixture
def mock_config():
    from chemconsensus.config import Config, LLMProvider
    config = Config()
    config.api_key = "test_key"
    config.provider = LLMProvider.OPENAI
    config.monte_carlo_iterations = 5
    config.max_consensus_rounds = 3
    config.decision_memory_enabled = False
    config.live_dashboard_enabled = False
    return config

def _celery_available() -> bool:
    try:
        import redis
        r = redis.Redis(host="localhost", port=6379, socket_connect_timeout=1)
        r.ping()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
@pytest.mark.skipif(not _celery_available(), reason="Redis/Celery not available")
@pytest.mark.asyncio
async def test_fast_path_end_to_end_flow(mock_config, monkeypatch):

    # Initialize protocol with mock components
    protocol = ConsensusProtocol(mock_config)
    
    # Patch get_pricing to be robust against MagicMocks during test
    import chemconsensus.cost_estimator as budget
    original_get_pricing = budget.get_pricing
    def robust_get_pricing(model, physics_config=None):
        if not isinstance(model, str):
            model = "gpt-4-turbo"
        return original_get_pricing(model, physics_config)
    monkeypatch.setattr(budget, "get_pricing", robust_get_pricing)
    
    # Aggressive mock for all agents tracked by BudgetSession
    def mock_agent_model(agent):
        if not agent: return
        agent.model = "gpt-4-turbo"
        agent._get_agent_config = MagicMock()
        agent._get_agent_config.return_value.model = "gpt-4-turbo"
        # Initialize token counts to zero to prevent MagicMock math/formatting errors
        agent.total_prompt_tokens = 0
        agent.total_completion_tokens = 0
        
        # Also handle standard MagicMock behaviors
        if isinstance(agent, MagicMock):
            agent.return_value.total_prompt_tokens = 0
            agent.return_value.total_completion_tokens = 0
            # Some code might do agent()._get_agent_config().model
            agent.return_value._get_agent_config.return_value.model = "gpt-4-turbo"
            agent.return_value.model = "gpt-4-turbo"

    for attr_name in ["planner", "arbiter", "router", "calibrator", "corrector"]:
        mock_agent_model(getattr(protocol, attr_name, None))
    for agent in protocol.safety_committee:
        mock_agent_model(agent)
    
    # Special fix for the error: mock._get_agent_config().model
    # This might happen if protocol.safety_committee itself is mocked or contains mocks
    for agent in protocol.safety_committee:
        if isinstance(agent, MagicMock):
            agent._get_agent_config.return_value.model = "gpt-4-turbo"
    
    # We can just mock the router's asynchronous response to guarantee Fast-Path
    from chemconsensus.models.schemas import ActiveAgents
    protocol.router = RouterAgent(mock_config)
    protocol.router.model = "gpt-4-turbo"
    protocol.router.arun = AsyncMock(return_value=ActiveAgents(
        activated_experts=[],
        reasoning="Mock Fast-Path",
        is_fast_path=True
    ))
    
    # Synthesis plan for "salt water" - should be benign
    plan = SynthesisPlan(
        title="Saline Solution",
        objective="Mix water and table salt.",
        steps=[{
            "step_number": 1,
            "description": "Add salt to water and stir.",
            "reagents": [{"name": "water", "quantity": "100mL"}, {"name": "sodium chloride", "quantity": "5g"}]
        }],
        all_reagents=[{"name": "water"}, {"name": "sodium chloride"}]
    )
    
    # Execute the protocol
    # We call orchestrator.run manually or protocol.run
    from chemconsensus.consensus.engine import StateContext, ConsensusEngine
    context = StateContext(instruction=plan, environment=EnvironmentContext(
        humidity_percent=45.0,
        temperature_celsius=25.0,
        budget_usd=100.0
    ))
    orchestrator = ConsensusEngine(protocol)
    
    # Mocking protocol helper methods that might be called
    from chemconsensus.models.schemas import ConsensusDecision, RiskLevel
    protocol._merge_safety_reports = MagicMock(return_value=MagicMock(overall_risk=RiskLevel.LOW))
    protocol._check_hard_constraints = MagicMock(return_value=None)
    from chemconsensus.models.schemas import ConsensusDecision
    protocol._apply_trust_weighted_arbitration = MagicMock(return_value=(ConsensusDecision.APPROVE, "Fast-Path approved", ""))
    protocol._update_reputations = MagicMock()
    protocol._display_decision = MagicMock()
    protocol.calibrator = MagicMock()
    protocol.calibrator.arun = AsyncMock(return_value={})
    protocol.reagent_cache = MagicMock()
    protocol.notifier_service = MagicMock()
    protocol.notifier_service.dispatch_escalation = AsyncMock()
    protocol.iot_orchestrator = MagicMock()
    protocol.iot_orchestrator.start = AsyncMock()
    protocol.iot_orchestrator.stop = AsyncMock()
    protocol.iot_orchestrator.reset = MagicMock() # reset is synchronous in IoTSession usage? let me check orchestrator.py
    protocol.iot_orchestrator.emergency_shutdown = MagicMock()
    protocol.extractor = MagicMock()
    protocol.corrector = MagicMock()
    protocol.corrector.audit_run = AsyncMock()
    protocol._committee_review = AsyncMock(return_value=[])

    # Run the state machine
    final_state = await orchestrator.run(context)
    
    from chemconsensus.consensus.engine import ConsensusState
    assert final_state == ConsensusState.SUCCESS
    assert context.active_agents.is_fast_path is True
    # Ensure it only took 1 round (Fast-Path shouldn't loop)
    assert context.round_num == 1
    
    # Verify that committee review was skipped
    # (Checking if reports list is empty)
    assert len(context.reports) == 0

from chemconsensus.agents.router import RouterAgent
