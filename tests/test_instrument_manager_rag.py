import asyncio
from unittest.mock import AsyncMock, MagicMock

from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
from chemconsensus.models.schemas import EnvironmentContext, Reagent, SynthesisPlan, SynthesisStep


def test_instrument_manager_queries_instrument_and_regulation_guidelines() -> None:
    config = MagicMock()
    config.agent_overrides = {}
    config.physics_engine = {}
    config.instrument_manager_model = "mock-model"
    config.safety_model = "mock-model"
    config.instrument_manager_temperature = 0.0
    config.base_url = ""
    config.api_key = ""

    agent = InstrumentManagerAgent(config)
    agent._gather_rag_context = MagicMock(return_value={})
    agent.acall_llm = AsyncMock(
        return_value=(
            '{"overall_risk":"low","is_safe":true,"summary":"ok","issues":[]}'
        )
    )
    agent._query_safety_guidelines = AsyncMock(
        side_effect=[
            ["[IKA] Max bath temperature 180C."],
            ["[OSHA] Keep glassware under inspection."],
        ]
    )

    plan = SynthesisPlan(
        title="Evaporate solvent",
        objective="Remove acetone",
        steps=[
            SynthesisStep(
                step_number=1,
                description="Evaporate acetone under reduced pressure",
                reagents=[Reagent(name="acetone", quantity="10 mL")],
                equipment=["Rotary Evaporator"],
            )
        ],
        all_reagents=[Reagent(name="acetone", quantity="10 mL")],
        all_equipment=["Rotary Evaporator"],
    )

    asyncio.run(agent.arun(plan, EnvironmentContext()))

    assert agent._query_safety_guidelines.await_count == 2
    first = agent._query_safety_guidelines.await_args_list[0].kwargs
    second = agent._query_safety_guidelines.await_args_list[1].kwargs
    assert first["source_filter"] == "instrument"
    assert second["source_filter"] == "regulation"
