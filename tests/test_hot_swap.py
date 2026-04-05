import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.agents.router import RouterAgent
from chemconsensus.config import Config, LLMProvider
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import Reagent, RiskLevel, SafetyReport, SynthesisPlan


class SpaceRadiationSpecialistAgent(BaseAgent):
    """A mock plugin expert for extreme conditions (e.g., orbital lab)."""

    def __init__(self, config):
        super().__init__(
            config,
            name="Radiation Specialist",
            agent_key="radiation_specialist",
        )

    def get_capabilities(self) -> list[str]:
        return ["solar flares", "gamma radiation", "magnetic shielding"]

    async def arun(self, plan, environment=None, **kwargs) -> SafetyReport:
        return SafetyReport(
            agent_name=self.name,
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary="No extreme radiation detected in current plan.",
        )


@pytest.mark.asyncio
async def test_hot_swap_plugin_activation():
    AgentRegistry.reset()
    registry = AgentRegistry()
    registry.register("radiation_specialist", SpaceRadiationSpecialistAgent)

    config = Config()
    config.provider = LLMProvider.OPENAI
    config.api_key = "test-key"
    config.physics_engine = {
        "routing_parameters": {
            "fast_path_sif_floor": 0.01,
            "sif_lite_threshold": 0.1,
            "weight_high": 1.0,
            "weight_low": 0.1,
            "mandatory_experts_chemical": [],
        },
        "hazard_rules": [["Explosive", ["nitrate"]]],
        "common_reagents_smiles": {},
        "hazard_seeds": {},
        "benign_whitelist": [],
    }

    router = RouterAgent(config)

    async def mock_router_llm(*args, **kwargs):
        return (
            '{"activated_experts": ["radiation_specialist", "toxicologist"], '
            '"reasoning": "Plan involves space-bound reagents."}'
        )

    router.acall_llm = mock_router_llm

    mock_cal = MagicMock()
    mock_cal.arun = AsyncMock(return_value={"dynamic_sif": 0.8})

    with patch("chemconsensus.tools.system_sentinel.SystemSentinel"), patch(
        "chemconsensus.consensus.protocol.ArbiterAgent"
    ), patch("chemconsensus.consensus.protocol.PlannerAgent"), patch(
        "chemconsensus.consensus.protocol.SafetyCalibrationAgent",
        return_value=mock_cal,
    ):
        protocol = ConsensusProtocol(config)

        assert any(
            isinstance(agent, SpaceRadiationSpecialistAgent)
            for agent in protocol.safety_committee
        )

        plan = SynthesisPlan(
            title="Orbital Nitro-Polymerization",
            objective="Synthesize nitro-polymers in microgravity.",
            steps=[],
            all_reagents=[Reagent(name="Nitrate initiator", quantity="1g")],
        )

        with patch(
            "chemconsensus.models.local_specialists.LocalSpecialists.is_tier_1_compatible",
            return_value=False,
        ):
            active_agents = await router.arun(plan)

        assert "radiation_specialist" in active_agents.activated_experts
