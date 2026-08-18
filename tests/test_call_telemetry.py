"""Per-call model telemetry and strict model binding for frozen benchmark runs.

The LiteLLM gateway is configured with Claude-family HA fallbacks, and usage was
recorded under the *requested* model name. A substituted model was therefore
invisible: a GPT-family experiment could be answered by Claude and still be
reported as GPT. These tests pin the telemetry and the strict-binding error.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from chemconsensus.agents.llm_client import LLMClient, LLMClientError
from chemconsensus.config import Config, LLMProvider


def _client(agent_key: str, *, strict: bool = False) -> LLMClient:
    config = Config(api_key="k")
    if strict:
        config.strict_model_binding = True
    return LLMClient(config, agent_key=agent_key)


def _response(model: str, prompt_tokens: int = 11, completion_tokens: int = 7) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
        model=model,
    )


async def _call(client: LLMClient, model: str, response: SimpleNamespace):
    import litellm

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(return_value=response)),
        patch.object(litellm, "completion_cost", return_value=0.25),
    ):
        return await client.acall(
            system_prompt="system",
            user_message="user",
            model=model,
            provider=LLMProvider.OPENAI,
            temperature=0.0,
        )


@pytest.mark.asyncio
async def test_call_record_captures_role_and_actual_model() -> None:
    client = _client("fire_safety")

    await _call(client, "gpt-test-sol", _response("gpt-test-sol"))

    assert len(client.call_records) == 1
    record = client.call_records[0]
    assert record["agent_key"] == "fire_safety"
    assert record["requested_model"] == "gpt-test-sol"
    assert record["actual_model"] == "gpt-test-sol"
    assert record["model_matches_request"] is True
    assert record["provider"] == "openai"
    assert record["route"] == "litellm"
    assert record["prompt_tokens"] == 11
    assert record["completion_tokens"] == 7
    assert record["total_tokens"] == 18
    assert record["cost_usd"] == 0.25
    assert record["elapsed_s"] >= 0.0
    assert record["error"] is None


@pytest.mark.asyncio
async def test_substituted_model_is_visible_without_strict_binding() -> None:
    """Default runs keep HA behaviour, but the substitution is now recorded."""
    client = _client("toxicologist")

    await _call(client, "gpt-test-sol", _response("claude-sonnet-4-6"))

    record = client.call_records[0]
    assert record["requested_model"] == "gpt-test-sol"
    assert record["actual_model"] == "claude-sonnet-4-6"
    assert record["model_matches_request"] is False


@pytest.mark.asyncio
async def test_strict_binding_rejects_a_substituted_model() -> None:
    client = _client("toxicologist", strict=True)

    with pytest.raises(LLMClientError, match="Model binding violated"):
        await _call(client, "gpt-test-sol", _response("claude-sonnet-4-6"))

    assert client.call_records[-1]["model_matches_request"] is False


@pytest.mark.asyncio
async def test_strict_binding_removes_ha_fallbacks() -> None:
    import litellm

    client = _client("fire_safety", strict=True)

    acompletion = AsyncMock(return_value=_response("gpt-test-sol"))
    with (
        patch.object(litellm, "acompletion", new=acompletion),
        patch.object(litellm, "completion_cost", return_value=0.0),
    ):
        await client.acall(
            system_prompt="system", user_message="user",
            model="gpt-test-sol", provider=LLMProvider.OPENAI, temperature=0.0,
        )

    assert acompletion.await_args.kwargs["fallbacks"] == []


@pytest.mark.asyncio
async def test_default_runs_keep_the_ha_fallbacks() -> None:
    import litellm

    client = _client("fire_safety")

    acompletion = AsyncMock(return_value=_response("gpt-test-sol"))
    with (
        patch.object(litellm, "acompletion", new=acompletion),
        patch.object(litellm, "completion_cost", return_value=0.0),
    ):
        await client.acall(
            system_prompt="system", user_message="user",
            model="gpt-test-sol", provider=LLMProvider.OPENAI, temperature=0.0,
        )

    assert acompletion.await_args.kwargs["fallbacks"] == [
        "anthropic/claude-sonnet-4-6",
        "anthropic/claude-haiku-4-5-20251001",
    ]


@pytest.mark.asyncio
async def test_provider_prefix_does_not_count_as_a_mismatch() -> None:
    client = _client("router")

    await _call(client, "gpt-test-sol", _response("openai/gpt-test-sol"))

    assert client.call_records[0]["model_matches_request"] is True


@pytest.mark.asyncio
async def test_missing_actual_model_is_unverified_not_matching() -> None:
    client = _client("router")

    await _call(client, "gpt-test-sol", _response(""))

    record = client.call_records[0]
    assert record["actual_model"] is None
    assert record["model_matches_request"] is None


@pytest.mark.asyncio
async def test_gateway_failure_is_recorded_before_the_adapter_fallback() -> None:
    import litellm

    client = _client("fire_safety")

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(side_effect=RuntimeError("gateway down"))),
        patch.object(
            client.adapters[LLMProvider.OPENAI], "acall",
            new=AsyncMock(return_value={
                "content": "{}", "prompt_tokens": 1,
                "completion_tokens": 2, "cost_usd": 0.0,
            }),
        ),
    ):
        await client.acall(
            system_prompt="system", user_message="user",
            model="gpt-test-sol", provider=LLMProvider.OPENAI, temperature=0.0,
        )

    routes = [record["route"] for record in client.call_records]
    assert routes == ["litellm", "adapter-native"]
    assert "gateway down" in client.call_records[0]["error"]
    assert client.call_records[1]["error"] is None


@pytest.mark.asyncio
async def test_adapter_route_does_not_claim_the_requested_model() -> None:
    """Adapters never report a model, so the binding stays unverified.

    Claiming the requested one made `model_matches_request` always True on this
    route, leaving the validity gate blind to every call that took it.
    """
    import litellm

    client = _client("fire_safety")

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(side_effect=RuntimeError("down"))),
        patch.object(
            client.adapters[LLMProvider.OPENAI], "acall",
            new=AsyncMock(return_value={
                "content": "{}", "prompt_tokens": 1,
                "completion_tokens": 2, "cost_usd": 0.0,
            }),
        ),
    ):
        await client.acall(
            system_prompt="s", user_message="u",
            model="gpt-test-sol", provider=LLMProvider.OPENAI, temperature=0.0,
        )

    adapter_record = client.call_records[-1]
    assert adapter_record["route"] == "adapter-native"
    assert adapter_record["actual_model"] is None
    assert adapter_record["model_matches_request"] is None


@pytest.mark.asyncio
async def test_adapter_route_also_drops_neutral_top_p() -> None:
    """The GPT-5.6 family rejects top_p; a gateway blip must not hit that."""
    import litellm

    client = _client("fire_safety")
    adapter_call = AsyncMock(return_value={
        "content": "{}", "prompt_tokens": 1, "completion_tokens": 1, "cost_usd": 0.0,
    })

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(side_effect=RuntimeError("down"))),
        patch.object(client.adapters[LLMProvider.OPENAI], "acall", new=adapter_call),
    ):
        await client.acall(
            system_prompt="s", user_message="u", model="gpt-test-sol",
            provider=LLMProvider.OPENAI, temperature=0.0, top_p=1.0,
        )

    assert adapter_call.await_args.kwargs["top_p"] is None


@pytest.mark.asyncio
async def test_a_callable_agent_key_is_resolved_per_call() -> None:
    role = {"value": "fire_safety"}
    client = LLMClient(Config(api_key="k"), agent_key=lambda: role["value"])

    assert client.agent_key == "fire_safety"
    role["value"] = "fire_safety_homogeneous_2"
    assert client.agent_key == "fire_safety_homogeneous_2"
