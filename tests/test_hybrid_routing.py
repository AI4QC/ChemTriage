import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyTier, SafetyReport, RiskLevel

@pytest.fixture
def mock_config():
    config = MagicMock(spec=Config)
    config.lite_model = "gpt-4o-mini"
    config.lite_model_provider = "openai"
    config.safety_model = "gpt-4o"
    config.lite_mode = False
    config.physics_engine_path = None
    return config

@pytest.fixture
def minimal_plan():
    return SynthesisPlan(
        title="Hybrid routing test plan",
        objective="Exercise model-tier routing without chemistry content",
    )

@pytest.mark.asyncio
async def test_hybrid_routing_academic(mock_config, minimal_plan):
    """Verify that ACADEMIC tier uses the Lite model."""
    protocol = ConsensusProtocol(mock_config)
    
    # Mock individual experts
    mock_expert = AsyncMock()
    mock_expert.name = "MockExpert"
    mock_expert.agent_key = "mock_expert"
    mock_expert.arun.return_value = SafetyReport(
        agent_name="MockExpert",
        overall_risk=RiskLevel.LOW,
        issues=[],
        is_safe=True,
        summary="All good"
    )
    
    protocol.safety_committee = [mock_expert]
    
    plan = minimal_plan
    env = EnvironmentContext(safety_tier=SafetyTier.ACADEMIC)
    
    # We need to mock _select_optimal_tier or just check if it's called
    # But better to check if arun is called with the right model
    
    with patch.object(protocol.committee_orchestrator, "_select_optimal_tier", wraps=protocol._select_optimal_tier) as mock_select:
        await protocol._committee_review(plan, environment=env)
        
        mock_select.assert_called_once_with(env)
        # Check if agent.arun was called with model="gpt-4o-mini"
        mock_expert.arun.assert_called_once()
        args, kwargs = mock_expert.arun.call_args
        assert kwargs.get("model") == "gpt-4o-mini"

@pytest.mark.asyncio
async def test_hybrid_routing_research(mock_config, minimal_plan):
    """Verify that RESEARCH tier uses the default Expert model (None passed to override)."""
    protocol = ConsensusProtocol(mock_config)
    
    mock_expert = AsyncMock()
    mock_expert.name = "MockExpert"
    mock_expert.agent_key = "mock_expert"
    mock_expert.arun.return_value = SafetyReport(
        agent_name="MockExpert",
        overall_risk=RiskLevel.LOW,
        issues=[],
        is_safe=True,
        summary="All good"
    )
    
    protocol.safety_committee = [mock_expert]
    
    plan = minimal_plan
    env = EnvironmentContext(safety_tier=SafetyTier.RESEARCH)
    
    await protocol._committee_review(plan, environment=env)
    
    mock_expert.arun.assert_called_once()
    args, kwargs = mock_expert.arun.call_args
    # For RESEARCH, it should be None (meaning use agent default)
    assert kwargs.get("model") is None

@pytest.mark.asyncio
async def test_hybrid_routing_lite_mode_forced(mock_config, minimal_plan):
    """Verify that lite_mode=True forces the Lite model even in RESEARCH tier."""
    mock_config.lite_mode = True
    protocol = ConsensusProtocol(mock_config)
    
    mock_expert = AsyncMock()
    mock_expert.name = "MockExpert"
    mock_expert.agent_key = "mock_expert"
    mock_expert.arun.return_value = SafetyReport(
        agent_name="MockExpert",
        overall_risk=RiskLevel.LOW,
        issues=[],
        is_safe=True,
        summary="All good"
    )
    
    protocol.safety_committee = [mock_expert]
    
    plan = minimal_plan
    env = EnvironmentContext(safety_tier=SafetyTier.RESEARCH)
    
    await protocol._committee_review(plan, environment=env)
    
    mock_expert.arun.assert_called_once()
    args, kwargs = mock_expert.arun.call_args
    assert kwargs.get("model") == "gpt-4o-mini"
