from __future__ import annotations

import asyncio
import warnings
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.consensus.committee import CommitteeOrchestrator
from chemconsensus.models.schemas import ActiveAgents, EnvironmentContext, Reagent, SynthesisPlan
from chemconsensus.tools.simulator import ChemicalSimulator


class DummyAgent(BaseAgent):
    async def arun(self, *args, **kwargs):
        return None


@pytest.mark.asyncio
async def test_base_agent_log_supports_async_status_callback():
    agent = DummyAgent(Config(), name="Dummy", agent_key="dummy")
    seen: list[dict] = []

    async def callback(event):
        seen.append(event)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        agent._status_callback = callback
        agent.log("hello", event_type="TEST", payload={"ok": True})
        await asyncio.sleep(0)

    assert seen and seen[0]["type"] == "TEST"
    assert not [w for w in caught if "never awaited" in str(w.message)]


@pytest.mark.asyncio
async def test_committee_prefetch_supports_async_status_callback():
    events: list[dict] = []

    async def callback(event):
        events.append(event)

    orchestrator = CommitteeOrchestrator(
        config=Config(disable_external_search=False),
        safety_committee=[],
        arbiter_physics_config={},
        iot_orchestrator=MagicMock(),
        select_optimal_tier=MagicMock(return_value=(None, None)),
        emit_event=AsyncMock(),
        log_fn=AsyncMock(),
    )

    plan = SynthesisPlan(
        title="Async callback test plan",
        objective="test",
        all_reagents=[Reagent(name="acetone", quantity="1 mL")],
    )
    active_agents = ActiveAgents(
        activated_experts=["toxicologist"],
        reasoning="need tox",
        is_fast_path=False,
    )
    cache = SimpleNamespace(prefetch=lambda names: None)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        reports = await orchestrator.review(
            plan=plan,
            environment=EnvironmentContext(),
            active_agents=active_agents,
            status_callback=callback,
            cache=cache,
            experimental_priors={},
        )

    assert reports == []
    assert events and events[0]["type"] == "CACHE_PREFETCH"
    assert not [w for w in caught if "never awaited" in str(w.message)]


@pytest.mark.asyncio
async def test_simulator_step_callback_supports_async_status_callback():
    events: list[dict] = []

    async def callback(event):
        events.append(event)

    simulator = ChemicalSimulator(Config(), status_callback=callback)
    simulator.simulate_step = AsyncMock(return_value=([], 0.42))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        _, trajectory = await simulator.simulate_plan(
            steps=[{"reagents": [{"name": "water"}], "description": "mix"}],
            m_total_g=10.0,
        )

    assert len(trajectory) == 1
    assert events and events[0]["type"] == "SIMULATION_STEP"
    assert not [w for w in caught if "never awaited" in str(w.message)]
