import pytest
from unittest.mock import MagicMock, AsyncMock
from chemconsensus.agents.router import RouterAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext

@pytest.fixture
def mock_config():
    from chemconsensus.config import Config, LLMProvider
    config = Config()
    config.api_key = "test_key"
    config.provider = LLMProvider.OPENAI
    return config

@pytest.fixture
def mock_router(mock_config):
    router = RouterAgent(mock_config)
    # Mock acall_llm to prevent real API calls
    router.acall_llm = AsyncMock(return_value='{"activated_experts": ["toxicologist"], "reasoning": "Mock routing"}')
    return router

@pytest.mark.asyncio
async def test_router_fast_path_trigger(mock_router):
    router = mock_router
    # Reagents present in whitelist: water
    plan = SynthesisPlan(
        title="Making Salt Water",
        objective="Dissolve sodium chloride in water.",
        steps=[],
        all_reagents=[{"name": "water"}, {"name": "sodium chloride"}]
    )
    # SIF calculation will be low because no hazard keywords are present
    
    # The heuristic needs to see water. We should also enforce it via config.
    router.physics_config["routing_parameters"] = {
        "high_hazard_keywords": ["azide"], 
        "moderate_hazard_keywords": ["acid"],
        "fast_path_sif_floor": 0.2
    }
    router.physics_config["hazard_severity_map"] = {"critical_keywords": ["azide"]}
    router.physics_config["benign_whitelist"] = ["water", "sodium chloride"]
    
    active_agents = await router.arun(plan, EnvironmentContext())
    
    from chemconsensus.agents.router_heuristics import HazardHeuristic
    print(f"DEBUG: SIF={HazardHeuristic.calculate_sif(plan, router.physics_config)}")
    print(f"DEBUG: active_agents={active_agents}")
    
    assert active_agents.is_fast_path is True
    assert len(active_agents.activated_experts) == 0
    assert "Tier 0" in active_agents.reasoning

@pytest.mark.asyncio
async def test_router_full_committee_trigger(mock_router):
    router = mock_router
    # High hazard keyword: azide
    plan = SynthesisPlan(
        title="Azide Synthesis",
        objective="Synthesize a derivative of sodium azide.",
        steps=[],
        all_reagents=[{"name": "sodium azide"}]
    )
    # SIF will be 1.0 (or high enough to trigger Tier 2)
    
    # Mock LLM to return all experts (since Tier 2 implies complex consultation)
    all_expert_keys = list(router.experts.keys())
    # Remove the 'use_' prefix from the keys for the expected schema output
    expert_names = [k.replace('use_', '') for k in all_expert_keys]
    import json
    router.acall_llm = AsyncMock(return_value=json.dumps({"activated_experts": expert_names, "reasoning": "Tier 2: Mock routing tier 2"}))
    
    active_agents = await router.arun(plan, EnvironmentContext())
    
    assert active_agents.is_fast_path is False
    # Should activate ALL experts
    assert len(active_agents.activated_experts) == len(router.experts)
    assert "Tier 3" in active_agents.reasoning

@pytest.mark.asyncio
async def test_router_standard_path(mock_router):
    router = mock_router
    # Moderate hazard, but not enough to trigger Tier 2 bypass
    plan = SynthesisPlan(
        title="Acid Dilution",
        objective="Dilute sulfuric acid with water.",
        steps=[],
        all_reagents=[{"name": "sulfuric acid"}, {"name": "water"}]
    )
    
    # Mock LLM response for standard routing
    router.acall_llm = AsyncMock(return_value='{"activated_experts": ["use_toxicologist"], "reasoning": "Standard routing test"}')
    
    active_agents = await router.arun(plan, EnvironmentContext())
    
    assert active_agents.is_fast_path is False
    # Standard path should still include mandatory experts (toxicologist, fire_safety)
    assert "toxicologist" in active_agents.activated_experts
    assert "fire_safety" in active_agents.activated_experts
