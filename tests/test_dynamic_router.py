import pytest
from unittest.mock import patch, MagicMock

from chemconsensus.agents.router import RouterAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep, EnvironmentContext, ActiveAgents

@pytest.fixture
def mock_config():
    config = Config()
    config.llm_provider = "mock"
    return config

@pytest.mark.asyncio
async def test_router_skips_vision_when_blind(mock_config):
    router = RouterAgent(mock_config)
    # Mock acall_llm to simulate an LLM analyzing a blind environment
    async def mock_acall_llm(*args, **kwargs):
        return '''{
            "use_toxicologist": true,
            "use_chemical_engineer": true,
            "use_instrument_manager": true,
            "use_logistics_manager": true,
            "use_fire_safety": true,
            "use_vision_guard": false,
            "reasoning": "No vision feed provided."
        }'''
    router.acall_llm = mock_acall_llm

    plan = SynthesisPlan(
        title="Blind Test Synthesis",
        objective="Test synthesis without camera",
        steps=[],
    )
    env = EnvironmentContext()
    # By default, env.vision_video_path and vision_frame_b64 are None

    active_agents = await router.arun(plan, env)
    
    assert active_agents.use_vision_guard is False
    assert active_agents.use_toxicologist is True

@pytest.mark.asyncio
async def test_router_skips_instrument_if_no_equipment(mock_config):
    router = RouterAgent(mock_config)
    async def mock_acall_llm(*args, **kwargs):
        return '''{
            "use_toxicologist": true,
            "use_chemical_engineer": false,
            "use_instrument_manager": false,
            "use_logistics_manager": true,
            "use_fire_safety": false,
            "use_vision_guard": false,
            "reasoning": "Purely theoretical, no equipment or fire hazard."
        }'''
    router.acall_llm = mock_acall_llm

    plan = SynthesisPlan(
        title="Theoretical Quantum Chemical Simulation",
        objective="Calculate theoretical paper values for density functional theory.",
        steps=[],
    )
    env = EnvironmentContext()

    active_agents = await router.arun(plan, env)
    
    assert active_agents.use_instrument_manager is False
    assert active_agents.use_chemical_engineer is False
    assert active_agents.use_fire_safety is False
    assert active_agents.use_toxicologist is True

@pytest.mark.asyncio
async def test_router_fallback_on_parse_error(mock_config, capsys):
    router = RouterAgent(mock_config)
    async def mock_acall_llm(*args, **kwargs):
        # Simulate an LLM hallucinating invalid JSON
        return 'System Error: I cannot route this request.'
    
    router.acall_llm = mock_acall_llm

    plan = SynthesisPlan(
        title="Faulty Output Test",
        objective="Force the JSON parser to break.",
        steps=[],
    )
    env = EnvironmentContext(vision_video_path="mock_video.mp4")

    active_agents = await router.arun(plan, env)
    
    # On failure, it MUST default to the maximum safety baseline
    assert active_agents.use_toxicologist is True
    assert active_agents.use_instrument_manager is True
    assert active_agents.use_vision_guard is True
    
    captured = capsys.readouterr()
    assert "System Error: I cannot route this request" in captured.out
