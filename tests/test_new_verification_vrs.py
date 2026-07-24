import json
from unittest.mock import AsyncMock, patch

import pytest

from chemconsensus.agents.calibration import SafetyCalibrationAgent
from chemconsensus.agents.instrument_manager import (
    COLLECTION_MANUALS,
    COLLECTION_SOPS,
    InstrumentManagerAgent,
)
from chemconsensus.agents.router import RouterAgent
from chemconsensus.agents.toxicologist import ToxicologistAgent
from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    EnvironmentContext,
    Reagent,
    RiskLevel,
    SpatialZone,
    SynthesisPlan,
    SynthesisStep,
    ZoneStatus,
)


def _plan_with_reagents(
    *,
    title: str,
    objective: str,
    reagents: list[Reagent],
    equipment: list[str] | None = None,
) -> SynthesisPlan:
    return SynthesisPlan(
        title=title,
        objective=objective,
        steps=[
            SynthesisStep(
                step_number=1,
                description=objective,
                reagents=reagents,
                equipment=equipment or [],
            )
        ],
        all_reagents=reagents,
        all_equipment=equipment or [],
    )


def test_calibration_agent_parses_temperature_formats():
    agent = SafetyCalibrationAgent(Config())

    assert agent._parse_temp("13.2 deg C", 0.0) == 13.2
    assert agent._parse_temp("363 F", 0.0) == pytest.approx(183.89, rel=1e-3)
    assert agent._parse_temp("273.15 K", 1.0) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.asyncio
async def test_instrument_manager_retrieves_emergency_sops_for_hazardous_zones():
    config = Config(rag_enabled=True, disable_external_search=False)
    agent = InstrumentManagerAgent(config)
    plan = _plan_with_reagents(
        title="Routine Mixing",
        objective="Simple test",
        reagents=[Reagent(name="water", quantity="10ml")],
        equipment=["hotplate"],
    )

    def fake_search(query: str, top_k: int, collection_name: str) -> list[str]:
        if collection_name == COLLECTION_MANUALS:
            return [f"Manual excerpt for {query}"]
        if collection_name == COLLECTION_SOPS and "fume_hood" in query:
            return ["SOP-01 Fire response", "SOP-02 Sensor blindness response"]
        return []

    with patch("chemconsensus.agents.instrument_manager.search_manuals", side_effect=fake_search):
        fire_env = EnvironmentContext(fume_hood_status="ok")
        fire_env.spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.FIRE
        fire_context = agent._gather_rag_context(plan, fire_env)

        compromised_env = EnvironmentContext(fume_hood_status="ok")
        compromised_env.spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.COMPROMISED
        compromised_context = agent._gather_rag_context(plan, compromised_env)

    assert "EMERGENCY_SOP" in fire_context
    assert "SOP-01" in fire_context["EMERGENCY_SOP"]
    assert "EMERGENCY_SOP" in compromised_context
    assert "SOP-02" in compromised_context["EMERGENCY_SOP"]


@pytest.mark.asyncio
async def test_toxicologist_short_circuits_whitelisted_plan():
    agent = ToxicologistAgent(Config())
    agent.physics_config["benign_whitelist"] = ["salt", "distilled water"]
    agent._gather_reagent_data = AsyncMock(
        side_effect=AssertionError("Whitelisted plans should bypass full toxicology lookup")
    )

    plan = _plan_with_reagents(
        title="Mixing Salt and Water",
        objective="Verify external whitelist",
        reagents=[
            Reagent(name="salt", quantity="1g"),
            Reagent(name="distilled water", quantity="10ml"),
        ],
    )

    report = await agent.arun(plan, EnvironmentContext())

    assert report.is_safe is True
    assert report.overall_risk == RiskLevel.LOW
    assert "Centralized Safety Registry" in report.summary


@pytest.mark.asyncio
async def test_vision_guard_accepts_compliant_visual_sequence():
    agent = VisionGuardAgent(Config())
    agent.acall_multimodal_llm = AsyncMock(
        return_value=json.dumps(
            {
                "compliant": True,
                "emergency_shutdown_triggered": False,
                "violations": [],
                "reasoning": "Operator wearing PPE and actions match plan.",
            }
        )
    )

    plan = SynthesisPlan(title="VLM Test", objective="Test compliant visual monitoring", steps=[], all_reagents=[])
    env = EnvironmentContext(vision_video_frames_b64=["base64_mock"])

    report = await agent.arun(plan, env)

    assert report.is_safe is True
    assert report.emergency_shutdown_triggered is False
    assert report.issues == []


@pytest.mark.asyncio
async def test_router_routes_vision_input_to_vision_guard():
    router = RouterAgent(Config())
    router.acall_llm = AsyncMock(
        return_value=json.dumps(
            {
                "activated_experts": ["vision_guard", "toxicologist"],
                "reasoning": "Vision feed present; include visual monitoring.",
            }
        )
    )

    plan = _plan_with_reagents(
        title="Boil Water",
        objective="Prepare hot water for tea",
        reagents=[Reagent(name="water", quantity="200ml")],
        equipment=["beaker", "hotplate"],
    )
    env = EnvironmentContext(vision_video_path="/tmp/test_feed.mp4")

    active_agents = await router.arun(plan, env)

    assert "vision_guard" in active_agents.activated_experts
    assert "visual_sentinel" in active_agents.activated_experts


@pytest.mark.asyncio
async def test_demo_protocol_returns_scorecard_and_entropy():
    protocol = ConsensusProtocol(Config(), demo_mode=True)
    plan = _plan_with_reagents(
        title="Scorecard verification",
        objective="Dissolve salt in water",
        reagents=[Reagent(name="sodium chloride", quantity="1g")],
    )

    result = await protocol.evaluate_plan(plan)

    assert result.safety_scorecard
    assert {"Physical", "Toxic", "Regulatory", "Confidence"}.issubset(result.safety_scorecard)
    assert 0.0 <= result.risk_entropy_score <= 100.0
