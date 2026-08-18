"""Per-role backend assignment for the fixed-heterogeneous benchmark.

Every expert calls ``acall_llm(model=kwargs.get("model") or self.config.safety_model)``,
so the model argument is never None. Before this contract existed, that argument
shadowed ``agent_overrides[...].model`` and a committee configured with different
per-role models silently ran homogeneous.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from chemconsensus.agents.fire_safety import FireSafetyAgent
from chemconsensus.agents.toxicologist import ToxicologistAgent
from chemconsensus.config import AgentConfig, Config, LLMProvider


def _config() -> Config:
    config = Config(api_key="test-key")
    config.safety_model = "default-safety"
    config.toxicologist_model = "default-toxicologist"
    return config


async def _resolved_model(agent, requested: str) -> str:
    """Return the model that actually reaches the LLM client."""
    with patch.object(agent._llm, "acall", new=AsyncMock(return_value="{}")) as acall:
        await agent.acall_llm("system", "user", model=requested)
    return acall.await_args.kwargs["model"]


@pytest.mark.asyncio
async def test_explicit_role_override_beats_agent_default() -> None:
    config = _config()
    config.agent_overrides["fire_safety"] = AgentConfig(model="tier-luna")
    agent = FireSafetyAgent(config)

    assert await _resolved_model(agent, config.safety_model) == "tier-luna"


@pytest.mark.asyncio
async def test_explicit_role_override_beats_dedicated_model_field() -> None:
    """toxicologist has its own config field; the role override still wins."""
    config = _config()
    config.agent_overrides["toxicologist"] = AgentConfig(model="tier-terra")
    agent = ToxicologistAgent(config)

    assert await _resolved_model(agent, config.toxicologist_model) == "tier-terra"


@pytest.mark.asyncio
async def test_env_var_assigns_role_model(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_MODEL_FIRE_SAFETY", "tier-luna-from-env")
    config = _config()
    agent = FireSafetyAgent(config)

    assert await _resolved_model(agent, config.safety_model) == "tier-luna-from-env"


@pytest.mark.asyncio
async def test_explicit_override_beats_env_var(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_MODEL_FIRE_SAFETY", "tier-from-env")
    config = _config()
    config.agent_overrides["fire_safety"] = AgentConfig(model="tier-explicit")
    agent = FireSafetyAgent(config)

    assert await _resolved_model(agent, config.safety_model) == "tier-explicit"


@pytest.mark.asyncio
async def test_without_override_the_requested_model_is_unchanged() -> None:
    """No role assignment configured — existing behaviour must be preserved."""
    config = _config()
    agent = FireSafetyAgent(config)

    assert await _resolved_model(agent, config.safety_model) == "default-safety"


@pytest.mark.asyncio
async def test_provider_only_override_does_not_hijack_the_model() -> None:
    """The registry diversity policy writes provider-only overrides."""
    config = _config()
    config.agent_overrides["fire_safety"] = AgentConfig(provider=LLMProvider.ANTHROPIC)
    agent = FireSafetyAgent(config)

    with patch.object(agent._llm, "acall", new=AsyncMock(return_value="{}")) as acall:
        await agent.acall_llm("system", "user", model=config.safety_model)

    assert acall.await_args.kwargs["model"] == "default-safety"
    assert acall.await_args.kwargs["provider"] == LLMProvider.ANTHROPIC


@pytest.mark.asyncio
async def test_env_provider_is_resolved(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_PROVIDER_FIRE_SAFETY", "anthropic")
    config = _config()
    agent = FireSafetyAgent(config)

    with patch.object(agent._llm, "acall", new=AsyncMock(return_value="{}")) as acall:
        await agent.acall_llm("system", "user", model=config.safety_model)

    assert acall.await_args.kwargs["provider"] == LLMProvider.ANTHROPIC


@pytest.mark.asyncio
async def test_documented_env_vars_are_not_hijacked(monkeypatch) -> None:
    """`PLANNER_MODEL` and friends are documented in .env.example.

    Since an override outranks the caller's argument, reading those as per-role
    overrides would let an ordinary .env defeat lite-mode routing and turn the
    coordinator's fallback-model retry into a re-call of the refusing model.
    """
    monkeypatch.setenv("PLANNER_MODEL", "should-not-be-used-as-an-override")
    monkeypatch.setenv("FIRE_SAFETY_MODEL", "should-not-be-used-either")

    from chemconsensus.agents.planner import PlannerAgent

    assert PlannerAgent(_config())._get_agent_config().model is None
    assert FireSafetyAgent(_config())._get_agent_config().model is None


@pytest.mark.asyncio
async def test_a_renamed_role_relabels_its_telemetry() -> None:
    """The homogeneous-committee builder reassigns agent_key after construction."""
    agent = FireSafetyAgent(_config())
    agent.agent_key = "fire_safety_homogeneous_2"

    with patch.object(agent._llm, "acall", new=AsyncMock(return_value="{}")):
        await agent.acall_llm("system", "user", model="m")

    assert agent._llm.agent_key == "fire_safety_homogeneous_2"
