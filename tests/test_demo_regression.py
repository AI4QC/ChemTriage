import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from chemconsensus.consensus.engine import PlanningState, StateContext, ConsensusState
from chemconsensus.mock import MockLLM
from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult


def _plan_payload(objective: str) -> str:
    return json.dumps(
        {
            "title": "Incident Demo Plan",
            "objective": objective,
            "steps": [],
            "all_reagents": [],
            "all_equipment": [],
            "estimated_duration": "1 hour",
        }
    )


@pytest.mark.parametrize(
    ("objective", "expected_risk"),
    [
        ("Handling tert-butyllithium (t-BuLi) for organolithium synthesis", "critical"),
        ("Batch MCMT synthesis with runaway exothermic reaction in a jacketed reactor", "critical"),
        ("Demonstration using methanol and boric acid to create a fire tornado", "high"),
        ("Crude oil processing with pipe wall thinning in a reboiler circuit", "high"),
    ],
)
def test_mock_llm_flags_real_incident_patterns(objective: str, expected_risk: str) -> None:
    report = json.loads(MockLLM.generate_safety_report(_plan_payload(objective)))

    assert report["is_safe"] is False
    assert report["overall_risk"] == expected_risk
    assert report["issues"], "Expected at least one heuristic issue to be raised."


def test_mock_llm_does_not_flag_neutral_equipment_terms() -> None:
    report = json.loads(
        MockLLM.generate_safety_report(
            _plan_payload(
                "Charge water into a jacketed reactor and monitor temperature in a pressure vessel test rig"
            )
        )
    )

    assert report["is_safe"] is True
    assert report["overall_risk"] == "low"


@pytest.mark.asyncio
@patch("chemconsensus.tools.linter.SanityLinter")
@patch("chemconsensus.consensus.states.planning.cache_instance")
async def test_demo_mode_skips_semantic_cache(mock_cache, mock_linter_class):
    state = PlanningState()
    protocol = MagicMock()
    protocol.demo_mode = True
    protocol.log = AsyncMock()
    protocol._mock_plan = MagicMock(return_value=MagicMock())
    protocol.config.max_linter_retries = 0

    ctx = StateContext("Demo Incident", MagicMock())
    ctx.round_num = 1

    mock_linter = mock_linter_class.return_value
    mock_linter.validate_plan.return_value = (True, "", [])
    mock_cache.get_result.return_value = ConsensusResult(
        decision=ConsensusDecision.APPROVE,
        rounds_taken=1,
        arbiter_reasoning="cached",
        human_alert_message="cached",
    )

    next_state = await state.execute(protocol, ctx)

    assert next_state == ConsensusState.REVIEW
    mock_cache.get_result.assert_not_called()
