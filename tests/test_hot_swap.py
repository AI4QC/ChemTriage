import pytest
from unittest.mock import AsyncMock
from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.agents.router import RouterAgent
from chemconsensus.models.schemas import SynthesisPlan, SafetyReport, RiskLevel, EnvironmentContext, ActiveAgents
from chemconsensus.config import Config

class SpaceRadiationSpecialistAgent(BaseAgent):
    """A mock plugin expert for extreme conditions (e.g., orbital lab)."""
    def __init__(self, config):
        super().__init__(config, name="🛰️ Radiation Specialist", agent_key="radiation_specialist")
    
    def get_capabilities(self) -> list[str]:
        return ["solar flares", "gamma radiation", "magnetic shielding"]

    async def arun(self, plan, environment=None, **kwargs) -> SafetyReport:
        return SafetyReport(
            agent_name=self.name,
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary="No extreme radiation detected in current plan."
        )

@pytest.mark.asyncio
async def test_hot_swap_plugin_activation():
    # 1. Register the new agent at runtime
    registry = AgentRegistry()
    registry.register("radiation_specialist", SpaceRadiationSpecialistAgent)
    
    config = Config()
    config.llm_provider = "mock"
    
    # 2. Setup Router with mock LLM that activates the new agent
    router = RouterAgent(config)
    async def mock_router_llm(*args, **kwargs):
        return '{"activated_experts": ["radiation_specialist", "toxicologist"], "reasoning": "Plan involves space-bound reagents."}'
    router.acall_llm = mock_router_llm
    
    # 3. Setup Protocol
    # We need to mock the digital twin and kill switch for the protocol
    mock_twin = MagicMock()
    mock_hub = AsyncMock()
    
    with patch("chemconsensus.consensus.protocol.Sentinel"), \
         patch("chemconsensus.consensus.protocol.ArbiterAgent"), \
         patch("chemconsensus.consensus.protocol.PlannerAgent"), \
         patch("chemconsensus.consensus.protocol.SafetyCalibrationAgent") as mock_cal:
        
        mock_cal.return_value.arun = AsyncMock(return_value={"dynamic_sif": 0.5})
        protocol = ConsensusProtocol(config)
        
        # Verify the new agent is in the committee
        assert any(isinstance(a, SpaceRadiationSpecialistAgent) for a in protocol.safety_committee)
        
        # 4. Run Routing
        plan = SynthesisPlan(title="Orbital Polymerization", objective="Synthesize polymers in microgravity.", steps=[])
        active_agents = await router.arun(plan)
        
        assert "radiation_specialist" in active_agents.activated_experts
        
        # 5. Verify Review Execution
        # We manually trigger committee review to see if it executes our new agent
        reports = await protocol._committee_review(plan, EnvironmentContext(), active_agents=active_agents)
        
        assert any(r.agent_name == "🛰️ Radiation Specialist" for r in reports)
        print("\n✅ Hot-swap successful: Radiation Specialist participated in the consensus.")

from unittest.mock import patch, MagicMock
