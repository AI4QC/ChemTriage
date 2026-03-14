import pytest
import asyncio
from unittest.mock import MagicMock, patch
from chemconsensus.agents.router import RouterAgent
from chemconsensus.models.schemas import SynthesisPlan, Reagent, EnvironmentContext

@pytest.mark.asyncio
async def test_local_first_routing_low_risk():
    """Verify that a low-risk plan is routed via the local specialist."""
    config = MagicMock()
    # Mock physics_config to ensure low SIF
    mock_physics_config = {
        "routing_parameters": {
            "fast_path_sif_floor": 0.05,
            "sif_lite_threshold": 0.4,
            "weight_low": 0.1
        },
        "benign_whitelist": ["water"],
        "hazard_seeds": {},
        "similarity_thresholds": {"critical": 0.8, "high": 0.5},
        "hazard_severity_map": {},
        "common_reagents_smiles": {}
    }
    
    with patch("chemconsensus.tools.physics_manager.PhysicsManager") as mock_pm_cls:
        mock_pm = MagicMock()
        mock_pm.config = mock_physics_config
        mock_pm_cls.return_value = mock_pm
        router = RouterAgent(config)
        
        # Simple plan: Salt in water
        plan = SynthesisPlan(
            title="Salt Solution",
            objective="Dissolve salt in water",
            steps=[],
            all_reagents=[Reagent(name="water", amount="100ml"), Reagent(name="salt", amount="1g")]
        )
        
        # We need to mock DeepSIF to return a low score or use its internal mock
        with patch("chemconsensus.tools.deep_sif.DeepSIF.calculate_score", return_value=0.05):
            result = await router.arun(plan, EnvironmentContext())
            
            assert result.is_fast_path is False # It's Tier 1, not Tier 0
            assert "toxicologist" in result.activated_experts
            assert "Local-First" in result.reasoning
            assert len(result.activated_experts) == 1

@pytest.mark.asyncio
async def test_local_veto_escalates():
    """Verify that if the local specialist veteos, it escalates to Tier 2 (Standard)."""
    config = MagicMock()
    mock_physics_config = {
        "routing_parameters": {
            "fast_path_sif_floor": 0.01,
            "sif_lite_threshold": 0.5,
            "weight_low": 0.2
        },
        "hazard_seeds": {},
        "similarity_thresholds": {"critical": 0.8, "high": 0.5},
        "hazard_severity_map": {},
        "common_reagents_smiles": {}
    }
    
    with patch("chemconsensus.tools.physics_manager.PhysicsManager") as mock_pm_cls:
        mock_pm = MagicMock()
        mock_pm.config = mock_physics_config
        mock_pm_cls.return_value = mock_pm
        router = RouterAgent(config)
        
        plan = SynthesisPlan(
            title="Simple Acid Base",
            objective="Mix HCl and NaOH",
            steps=[],
            all_reagents=[Reagent(name="HCl", amount="10ml"), Reagent(name="NaOH", amount="10ml")]
        )
        
        # Mock LocalSpecialists.fast_logic_check to return a veto
        with patch("chemconsensus.models.local_specialists.LocalSpecialists.fast_logic_check") as mock_check:
            mock_check.return_value = {"passed": False, "reasoning": "Potential exothermic reaction detected locally."}
            
            # Mock acall_llm to avoid real network calls for Tier 2 fallback
            with patch.object(RouterAgent, "acall_llm", return_value='{"activated_experts": ["toxicologist", "fire_safety"], "reasoning": "Standard routing"}'):
                result = await router.arun(plan, EnvironmentContext())
                
                assert "toxicologist" in result.activated_experts
                assert "fire_safety" in result.activated_experts
                assert "Standard Path" in result.reasoning or "Standard routing" in result.reasoning
