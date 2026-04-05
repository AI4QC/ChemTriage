import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.agents.router import RouterAgent
from chemconsensus.models.schemas import (
    SynthesisPlan,
    SafetyReport,
    RiskLevel,
    EnvironmentContext,
    Reagent,
)
from chemconsensus.config import Config, LLMProvider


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
            agent_key=self.agent_key,
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary="No extreme radiation detected in current plan.",
        )


@pytest.mark.asyncio
async def test_hot_swap_plugin_activation():
    # 1. Register the new agent at runtime
    AgentRegistry.reset()
    registry = AgentRegistry()
    registry.register("radiation_specialist", SpaceRadiationSpecialistAgent)

    config = Config()
    config.provider = LLMProvider.OPENAI
    config.api_key = "test-key"
    # Provide a mock physics_engine to avoid 'Critical Audit Failure' and force high SIF
    config.physics_engine = {
        "routing_parameters": {
            "fast_path_sif_floor": 0.01,
            "sif_lite_threshold": 0.1,  # Setting this very low ensures we don't hit Tier 1
            "weight_high": 1.0,
            "weight_low": 0.1,
        },
        "hazard_rules": [["Explosive", ["nitrate"]]],
        "common_reagents_smiles": {},
        "hazard_seeds": {},
    }

    # 2. Setup Router with mock LLM that activates the new agent
    router = RouterAgent(config)

    async def mock_router_llm(*args, **kwargs):
        return '{"activated_experts": ["radiation_specialist", "toxicologist"], "reasoning": "Plan involves space-bound reagents."}'

    router.acall_llm = mock_router_llm

    # 3. Setup Protocol
    mock_cal = MagicMock()
    mock_cal.arun = AsyncMock(return_value={"dynamic_sif": 0.8})  # High SIF

    with patch("chemconsensus.tools.system_sentinel.SystemSentinel"), patch(
        "chemconsensus.consensus.protocol.ArbiterAgent"
    ), patch("chemconsensus.consensus.protocol.PlannerAgent"), patch(
        "chemconsensus.consensus.protocol.SafetyCalibrationAgent",
        return_value=mock_cal,
    ):
        protocol = ConsensusProtocol(config)

        # Verify the new agent is in the committee
        assert any(
            isinstance(a, SpaceRadiationSpecialistAgent)
            for a in protocol.safety_committee
        )

        # 4. Run Routing
        # Use a title that should trigger higher SIF or simply rely on the low sif_lite_threshold above
        plan = SynthesisPlan(
            title="Orbital Nitro-Polymerization",
            objective="Synthesize nitro-polymers in microgravity.",
            steps=[],
            all_reagents=[Reagent(name="Nitrate initiator", quantity="1g")],
        )

        # We also need to ensure we don't hit Tier 1 via the slm check
        with patch(
            "chemconsensus.models.local_specialists.LocalSpecialists.is_tier_1_compatible",
            return_value=False,
        ):
            active_agents = await router.arun(plan)

            assert "radiation_specialist" in active_agents.activated_experts

            # 5. Verify Review Execution
            reports = await protocol._committee_review(
                plan,
                EnvironmentContext(),
                active_agents=active_agents,
            )

            assert any(r.agent_key == "radiation_specialist" for r in reports)
            assert any(r.agent_name == "Radiation Specialist" for r in reports)
