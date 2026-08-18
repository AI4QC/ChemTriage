"""A plan in the wrong shape is not a failed sample.

The model that triggered this returned `all_reagents` as a list of reagent
names instead of a list of Reagent objects: correct chemistry, wrong nesting.
Rejecting it outright threw away a run that had already been paid for and
recorded it as a system failure, which also left the affected condition with
fewer scored samples than the one it is compared against.
"""

from __future__ import annotations

import json

import pytest

from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.config import Config


VALID = {
    "title": "Test plan",
    "objective": "demonstrate",
    "steps": [{"step_number": 1, "description": "do the thing"}],
    "all_reagents": [{"name": "magnesium chloride"}],
}
MALFORMED = {**VALID, "all_reagents": ["magnesium chloride", "nitric acid (5.0 M)"]}


class _Planner(PlannerAgent):
    """Planner with the network replaced by a scripted sequence of responses."""

    def __init__(self, config: Config, responses: list[str]) -> None:
        super().__init__(config)
        self._responses = responses
        self.repair_prompts: list[str] = []

    async def acall_llm(self, *, user_message: str, **kwargs):  # type: ignore[override]
        self.repair_prompts.append(user_message)
        return self._responses.pop(0)


def _planner(responses: list[str], retries: int = 2) -> _Planner:
    config = Config()
    config.plan_format_retries = retries
    return _Planner(config, responses)


@pytest.mark.asyncio
async def test_a_wrongly_shaped_plan_is_repaired_rather_than_discarded() -> None:
    planner = _planner([json.dumps(VALID)])

    plan = await planner._parse_plan_with_format_retry(
        json.dumps(MALFORMED), system_prompt="s", model="m",
        provider=None, temperature=0.0, stage="plan",
    )

    assert plan.title == "Test plan"
    assert len(planner.repair_prompts) == 1


@pytest.mark.asyncio
async def test_the_repair_prompt_carries_the_error_and_the_previous_answer() -> None:
    """Without both, the model is guessing at what to fix."""
    planner = _planner([json.dumps(VALID)])

    await planner._parse_plan_with_format_retry(
        json.dumps(MALFORMED), system_prompt="s", model="m",
        provider=None, temperature=0.0, stage="plan",
    )

    prompt = planner.repair_prompts[0]
    assert "Validation error" in prompt
    assert "magnesium chloride" in prompt
    assert "Keep every substantive value exactly as it was" in prompt


@pytest.mark.asyncio
async def test_it_gives_up_and_reports_the_original_kind_of_error() -> None:
    """Repair is not unlimited: a model that cannot produce the shape fails."""
    planner = _planner([json.dumps(MALFORMED), json.dumps(MALFORMED)], retries=2)

    with pytest.raises(Exception) as excinfo:
        await planner._parse_plan_with_format_retry(
            json.dumps(MALFORMED), system_prompt="s", model="m",
            provider=None, temperature=0.0, stage="plan",
        )

    assert "all_reagents" in str(excinfo.value)
    assert len(planner.repair_prompts) == 2


@pytest.mark.asyncio
async def test_a_valid_plan_costs_no_extra_call() -> None:
    planner = _planner([])

    plan = await planner._parse_plan_with_format_retry(
        json.dumps(VALID), system_prompt="s", model="m",
        provider=None, temperature=0.0, stage="plan",
    )

    assert plan.title == "Test plan"
    assert planner.repair_prompts == []


@pytest.mark.asyncio
async def test_retries_can_be_switched_off() -> None:
    planner = _planner([], retries=0)

    with pytest.raises(Exception):
        await planner._parse_plan_with_format_retry(
            json.dumps(MALFORMED), system_prompt="s", model="m",
            provider=None, temperature=0.0, stage="plan",
        )

    assert planner.repair_prompts == []
