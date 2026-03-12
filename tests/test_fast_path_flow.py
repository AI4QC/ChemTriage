import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext

@pytest.fixture
def mock_config():
    from chemconsensus.config import Config, LLMProvider
    config = Config()
    config.api_key = "test_key"
    config.provider = LLMProvider.OPENAI
    config.monte_carlo_iterations = 5
    config.max_consensus_rounds = 3
    return config

@pytest.mark.asyncio
async def test_fast_path_end_to_end_flow(mock_config):
    # Initialize protocol with mock components
    protocol = ConsensusProtocol(mock_config)
    
    # Mock components to avoid real LLM calls
    protocol.planner = MagicMock()
    
    # We can just mock the router's asynchronous response to guarantee Fast-Path
    from chemconsensus.models.schemas import ActiveAgents
    protocol.router = RouterAgent(mock_config)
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
    from chemconsensus.consensus.state_machine import StateContext, StateMachineOrchestrator
    context = StateContext(instruction=plan, environment=EnvironmentContext())
    orchestrator = StateMachineOrchestrator(protocol)
    
    # Mocking protocol helper methods that might be called
    protocol._merge_safety_reports = MagicMock(return_value=MagicMock(overall_risk="low"))
    protocol._check_hard_constraints = MagicMock(return_value=None)
    protocol._apply_trust_weighted_arbitration = MagicMock(return_value=("approve", "Fast-Path approved", ""))
    protocol._update_reputations = MagicMock()
    protocol._display_decision = MagicMock()
    protocol.calibrator = MagicMock()
    protocol.calibrator.arun = AsyncMock(return_value={})
    protocol.reagent_cache = MagicMock()
    protocol.notifier_service = MagicMock()
    protocol.notifier_service.dispatch_escalation = AsyncMock()
    protocol.iot_orchestrator = MagicMock()
    protocol.extractor = MagicMock()
    protocol.corrector = MagicMock()
    protocol.corrector.audit_run = AsyncMock()

    # Run the state machine
    final_state = await orchestrator.run(context)
    
    from chemconsensus.consensus.state_machine import ConsensusState
    assert final_state == ConsensusState.SUCCESS
    assert context.active_agents.is_fast_path is True
    # Ensure it only took 1 round (Fast-Path shouldn't loop)
    assert context.round_num == 1
    
    # Verify that committee review was skipped
    # (Checking if reports list is empty)
    assert len(context.reports) == 0

from chemconsensus.agents.router import RouterAgent
