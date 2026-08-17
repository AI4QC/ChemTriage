"""The budget wall must stop spending rather than reroute it.

`CostTracker.check_budget` runs inside `_update_usage`, which `acall` invokes
after a successful gateway response. Its error used to reach the generic
`except (ImportError, Exception)` handler, whose recovery is to call the native
adapter — so the client answered "you are over budget" by paying for a second
call. It also made the failure look like a network error, which hid the cause.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from chemconsensus.agents.llm_client import LLMClient
from chemconsensus.config import Config, LLMProvider
from chemconsensus.telemetry.cost_tracker import BudgetExceededError, CostTracker


def _breached_client(tmp_path) -> LLMClient:
    client = LLMClient(Config(api_key="k"))
    client.cost_tracker = CostTracker(
        max_budget_usd=0.01,
        tracking_file=str(tmp_path / "costs.json"),
        enabled=True,
    )
    client.cost_tracker.total_cost_usd = 5.0
    return client


def _response() -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
        model="gpt-test",
    )


@pytest.mark.asyncio
async def test_budget_wall_raises_instead_of_calling_the_adapter(tmp_path) -> None:
    import litellm

    client = _breached_client(tmp_path)
    adapter_call = AsyncMock(return_value={
        "content": "{}", "prompt_tokens": 1, "completion_tokens": 1, "cost_usd": 0.0,
    })

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(return_value=_response())),
        patch.object(litellm, "completion_cost", return_value=0.0),
        patch.object(client.adapters[LLMProvider.OPENAI], "acall", new=adapter_call),
    ):
        with pytest.raises(BudgetExceededError):
            await client.acall(
                system_prompt="system", user_message="user",
                model="gpt-test", provider=LLMProvider.OPENAI, temperature=0.0,
            )

    adapter_call.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_failure_still_falls_back_to_the_adapter(tmp_path) -> None:
    """The ordinary recovery path must keep working."""
    import litellm

    client = LLMClient(Config(api_key="k"))
    client.cost_tracker = CostTracker(
        max_budget_usd=1e9, tracking_file=str(tmp_path / "costs.json"), enabled=False,
    )
    adapter_call = AsyncMock(return_value={
        "content": "recovered", "prompt_tokens": 1, "completion_tokens": 1, "cost_usd": 0.0,
    })

    with (
        patch.object(litellm, "acompletion", new=AsyncMock(side_effect=RuntimeError("gateway down"))),
        patch.object(client.adapters[LLMProvider.OPENAI], "acall", new=adapter_call),
    ):
        result = await client.acall(
            system_prompt="system", user_message="user",
            model="gpt-test", provider=LLMProvider.OPENAI, temperature=0.0,
        )

    assert result == "recovered"
    adapter_call.assert_awaited_once()
