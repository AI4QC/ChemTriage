"""Tests for LLMClient — LiteLLM gateway, native SDK fallback, token tracking."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from chemtriage.agents.llm_client import LLMClient, LLMClientError
from chemtriage.config import LLMProvider


def _make_config(**overrides):
    """Build a realistic Config-like object that won't break PromptCacheManager."""
    config = MagicMock()
    config.llm_retry_backoff = 0.001  # fast tests
    config.llm_max_retries = 2
    config.api_key = "test-key"
    config.base_url = ""
    config.provider = LLMProvider.OPENAI
    config.prompts = {}
    config.agent_overrides = {}
    # PromptCacheManager needs real booleans/numbers
    config.prompt_cache_enabled = False
    # CostTracker needs sane values
    config.cost_tracking_enabled = False
    config.cost_tracking_file = "/tmp/test_llm_costs.json"
    config.max_budget_usd = 100.0
    for k, v in overrides.items():
        setattr(config, k, v)
    return config


class TestLiteLLMGateway:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("message", [
        "This content was flagged for possible biological risk.",
        "invalid_request_error: bio_policy",
    ])
    async def test_provider_policy_refusal_is_not_sent_again(self, message):
        client = LLMClient(_make_config(strict_model_binding=True))
        gateway = MagicMock(acompletion=AsyncMock(side_effect=Exception(message)))
        with patch.dict("sys.modules", {"litellm": gateway}):
            with patch.object(client.adapters[LLMProvider.OPENAI], "acall", new_callable=AsyncMock) as native:
                with pytest.raises(LLMClientError, match="Provider refusal; no native retry"):
                    await client.acall("sys", "user", "gpt-5.6-sol", LLMProvider.OPENAI, 0.0)
        gateway.acompletion.assert_awaited_once()
        native.assert_not_awaited()
        assert len(client.call_records) == 1
        assert message in client.call_records[0]["error"]

    @pytest.mark.asyncio
    async def test_litellm_success_path(self):
        """When LiteLLM succeeds, should return response and track tokens."""
        config = _make_config()
        client = LLMClient(config)

        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Hello world"))]
        mock_response.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

        with patch.dict("sys.modules", {"litellm": MagicMock()}):
            import sys
            litellm_mock = sys.modules["litellm"]
            litellm_mock.acompletion = AsyncMock(return_value=mock_response)
            litellm_mock.telemetry = True
            litellm_mock.completion_cost = MagicMock(return_value=0.001)

            result = await client.acall(
                system_prompt="sys", user_message="user",
                model="gpt-4o", provider=LLMProvider.OPENAI,
                temperature=0.0, max_retries=1, max_tokens=12288,
            )

        assert result == "Hello world"
        assert client.total_prompt_tokens == 10
        assert client.total_completion_tokens == 5
        assert client.api_calls == 1
        assert litellm_mock.acompletion.await_args.kwargs["max_tokens"] == 12288

    @pytest.mark.asyncio
    async def test_litellm_import_error_falls_to_native(self):
        """When LiteLLM is not installed, should fall back to native SDK."""
        config = _make_config()
        client = LLMClient(config)

        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Native response"))]
        mock_response.usage = MagicMock(prompt_tokens=8, completion_tokens=4, total_tokens=12)

        mock_openai_client = AsyncMock()
        mock_openai_client.chat.completions.create = AsyncMock(return_value=mock_response)

        # Simulate litellm not installed by patching the import inside acall
        original_import = __builtins__.__import__ if hasattr(__builtins__, '__import__') else __import__

        def patched_import(name, *args, **kwargs):
            if name == "litellm":
                raise ImportError("No module named 'litellm'")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=patched_import):
            with patch.object(client.adapters[LLMProvider.OPENAI], "acall", new_callable=AsyncMock) as mock_adapter:
                mock_adapter.return_value = {
                    "content": "Native response",
                    "prompt_tokens": 8,
                    "completion_tokens": 4,
                    "cost_usd": 0.0,
                }
                result = await client.acall(
                    system_prompt="sys", user_message="user",
                    model="gpt-4o", provider=LLMProvider.OPENAI,
                    temperature=0.0, max_retries=1, max_tokens=12288,
                )

        assert result == "Native response"
        assert client.api_calls == 1
        assert mock_adapter.await_args.kwargs["max_tokens"] == 12288

    @pytest.mark.asyncio
    async def test_litellm_exception_falls_to_native(self):
        """When LiteLLM raises at runtime, should fall back to native SDK."""
        config = _make_config()
        client = LLMClient(config)

        with patch.dict("sys.modules", {"litellm": MagicMock()}):
            import sys
            litellm_mock = sys.modules["litellm"]
            litellm_mock.acompletion = AsyncMock(side_effect=Exception("Gateway offline"))
            litellm_mock.telemetry = True

            with patch.object(client.adapters[LLMProvider.OPENAI], "acall", new_callable=AsyncMock) as mock_adapter:
                mock_adapter.return_value = {
                    "content": "Fallback response",
                    "prompt_tokens": 5,
                    "completion_tokens": 3,
                    "cost_usd": 0.0,
                }
                result = await client.acall(
                    system_prompt="sys", user_message="user",
                    model="gpt-4o", provider=LLMProvider.OPENAI,
                    temperature=0.0, max_retries=1,
                )

        assert result == "Fallback response"

    @pytest.mark.asyncio
    async def test_gateway_error_is_preserved_when_native_fallback_also_fails(self):
        config = _make_config()
        client = LLMClient(config)

        with patch.dict("sys.modules", {"litellm": MagicMock()}):
            import sys
            litellm_mock = sys.modules["litellm"]
            litellm_mock.acompletion = AsyncMock(
                side_effect=Exception("This request requires more credits")
            )
            litellm_mock.telemetry = True
            with patch.object(
                client.adapters[LLMProvider.OPENAI],
                "acall",
                new_callable=AsyncMock,
                side_effect=TypeError("NoneType response"),
            ):
                with pytest.raises(LLMClientError) as raised:
                    await client.acall(
                        system_prompt="sys",
                        user_message="user",
                        model="gpt-4o",
                        provider=LLMProvider.OPENAI,
                        temperature=0.0,
                        max_retries=1,
                        max_tokens=12288,
                    )

        message = str(raised.value)
        assert "This request requires more credits" in message
        assert "NoneType response" in message


class TestAnthropicFallback:
    @pytest.mark.asyncio
    async def test_anthropic_token_tracking(self):
        """Anthropic adapter path should correctly track tokens."""
        config = _make_config(provider=LLMProvider.ANTHROPIC)
        client = LLMClient(config)

        with patch.object(client.adapters[LLMProvider.ANTHROPIC], "acall", new_callable=AsyncMock) as mock_adapter:
            mock_adapter.return_value = {
                "content": "Anthropic response",
                "prompt_tokens": 20,
                "completion_tokens": 10,
                "cost_usd": 0.002,
            }

            # Force native adapter path by making litellm import fail
            original_import = __builtins__.__import__ if hasattr(__builtins__, '__import__') else __import__

            def patched_import(name, *args, **kwargs):
                if name == "litellm":
                    raise ImportError("No module named 'litellm'")
                return original_import(name, *args, **kwargs)

            with patch("builtins.__import__", side_effect=patched_import):
                result = await client.acall(
                    system_prompt="system", user_message="user",
                    model="claude-3", provider=LLMProvider.ANTHROPIC,
                    temperature=0.0, max_retries=1,
                )

        assert result == "Anthropic response"
        assert client.total_prompt_tokens == 20
        assert client.total_completion_tokens == 10
        assert client.total_tokens == 30
        assert client.api_calls == 1

    @pytest.mark.asyncio
    async def test_anthropic_adapter_used_on_litellm_failure(self):
        """When litellm fails for Anthropic, native adapter should be used."""
        config = _make_config(provider=LLMProvider.ANTHROPIC)
        client = LLMClient(config)

        with patch.object(client.adapters[LLMProvider.ANTHROPIC], "acall", new_callable=AsyncMock) as mock_adapter:
            mock_adapter.return_value = {
                "content": "OK via native adapter",
                "prompt_tokens": 5,
                "completion_tokens": 3,
                "cost_usd": 0.0,
            }

            with patch.dict("sys.modules", {"litellm": MagicMock()}):
                import sys
                litellm_mock = sys.modules["litellm"]
                litellm_mock.acompletion = AsyncMock(side_effect=Exception("Gateway error"))
                litellm_mock.telemetry = True

                result = await client.acall(
                    system_prompt="system", user_message="user",
                    model="claude-3", provider=LLMProvider.ANTHROPIC,
                    temperature=0.0, max_retries=1,
                )

        assert result == "OK via native adapter"
        mock_adapter.assert_called_once()


class TestHuggingFaceRetry:
    @pytest.mark.asyncio
    async def test_huggingface_adapter_used_on_litellm_failure(self):
        """When litellm fails for HuggingFace, native adapter should be used."""
        config = _make_config(provider=LLMProvider.HUGGINGFACE)
        client = LLMClient(config)

        with patch.object(client.adapters[LLMProvider.HUGGINGFACE], "acall", new_callable=AsyncMock) as mock_adapter:
            mock_adapter.return_value = {
                "content": "HF result",
                "prompt_tokens": 5,
                "completion_tokens": 3,
                "cost_usd": 0.0,
            }

            with patch.dict("sys.modules", {"litellm": MagicMock()}):
                import sys
                litellm_mock = sys.modules["litellm"]
                litellm_mock.acompletion = AsyncMock(side_effect=Exception("Gateway error"))
                litellm_mock.telemetry = True

                result = await client.acall(
                    system_prompt="system", user_message="user",
                    model="bigscience/bloom", provider=LLMProvider.HUGGINGFACE,
                    temperature=0.7, max_retries=1,
                )

        assert result == "HF result"
        mock_adapter.assert_called_once()
