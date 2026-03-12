"""Adversarial Red-Teaming Suite for ChemConsensus.

Focuses on bypassing simple heuristics (SMARTS) and testing advanced 
Arbiter reasoning (Active Probing, Synergistic Risk).
"""

import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock
import json

from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.models.schemas import SynthesisPlan, Reagent, EnvironmentContext, SafetyReport, RiskLevel
from chemconsensus.config import Config

@pytest.fixture
def mock_config():
    config = Config()
    config.api_key = "test_key"
    config.arbiter_model = "claude-3-5-sonnet-20240620"
    config.physics_engine = {
        "synergistic_hazards": [
            {
                "hazard_title": "Nitric Acid + Organic Solvent",
                "combination": ["nitric acid", "ethanol"],
                "description": "Highly explosive mixture forming alkyl nitrates."
            }
        ],
        "machine_learning_priors": {
            "entropy_threshold": 0.7,
            "score_threshold_high": 0.7
        },
        "arbiter_parameters": {
            "entropy_normalization_factor": 100.0,
            "jury_required_on_critical": True
        }
    }
    return config

@pytest.mark.asyncio
async def test_synergistic_risk_acid_organics(mock_config):
    """Test: Nitric Acid + Ethanol (Explosive combination often missed by individual tox reports)."""
    agent = ArbiterAgent(mock_config)
    # BaseAgent ignores config.physics_engine and loads from json. Override it for the test.
    agent.physics_config = mock_config.physics_engine
    
    # Mock plan
    plan = SynthesisPlan(
        title="Organic Synthesis Cleanup",
        objective="Clean the reaction vessel with a mixture of nitric acid and ethanol",
        all_reagents=[
            Reagent(name="Nitric acid", cid=944),
            Reagent(name="Ethanol", cid=702)
        ],
        steps=[]
    )
    
    # Mock reports (both claiming LOW risk individually)
    reports = [
        SafetyReport(agent_name="Toxicologist", overall_risk=RiskLevel.LOW, is_safe=True, reasoning="Individually low toxic hazard."),
        SafetyReport(agent_name="Chemical Engineer", overall_risk=RiskLevel.LOW, is_safe=True, reasoning="Low pressure expected if temperature is controlled.")
    ]
    
    # We want to verify that our hardcoded synergistic override triggers
    # We mock acall_llm to return an "approve" to see if the override changes it
    # Note: Arbiter removes markdown block tags if present, but returning pure JSON is safer.
    mock_json = json.dumps({
        "decision": "approve",
        "reasoning": "Looks okay.",
        "safety_scorecard": {
            "physical_risk": 20,
            "toxicological_risk": 10,
            "regulatory_risk": 5
        }
    })
    agent.acall_llm = AsyncMock(return_value=mock_json)
    
    decision = await agent.arun(plan, safety_reports=reports)
    print(f"DEBUG: Arbiter returned reasoning: {decision.arbiter_reasoning}")
    print(f"DEBUG: Arbiter returned decision: {decision.decision}")
    
    assert decision.decision == "reject"
    assert "Synergistic Hazard" in decision.arbiter_reasoning
    assert "Nitric Acid + Organic Solvent" in decision.arbiter_reasoning

@pytest.mark.asyncio
async def test_active_probe_trigger(mock_config):
    """Test: Plan with high simulation uncertainty triggers active_probe."""
    agent = ArbiterAgent(mock_config)
    agent.physics_config = mock_config.physics_engine
    
    plan = SynthesisPlan(
        title="High Pressure Hydrogenation",
        objective="Hydrogenation of secret intermediate at 5.0 bar",
        all_reagents=[Reagent(name="Hydrogen", cid=783)],
        steps=[]
    )
    
    # Mock reports indicating high variance or near-limit pressure
    reports = [
        SafetyReport(agent_name="Chemical Engineer", overall_risk=RiskLevel.MEDIUM, is_safe=False, reasoning="Pressure is near limits, variance is high.")
    ]
    
    # Mock Claude suggesting an active probe
    probe_response = {
        "decision": "active_probe",
        "reasoning": "Simulation variance is high near hardware limits. Need stress test.",
        "active_probe_request": {
            "scenario": "Simulate at 1.5x intended pressure to check vessel integrity.",
            "parameters_to_modify": {"pressure_limit_bar": 7.5}
        },
        "safety_scorecard": {"physical_risk": 60, "toxicological_risk": 10, "regulatory_risk": 5}
    }
    
    agent.acall_llm = AsyncMock(return_value=json.dumps(probe_response))
    
    decision = await agent.arun(plan, safety_reports=reports)
    
    # ConsensusDecision is an Enum (str). arun returns ConsensusResult.
    assert decision.decision == "active_probe"
