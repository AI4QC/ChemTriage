"""Tests for LLMClient — LiteLLM gateway, native SDK fallback, token tracking."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from chemconsensus.agents.llm_client import LLMClient, LLMClientError
from chemconsensus.config import LLMProvider


def _make_config():
    config = MagicMock()
    config.llm_retry_backoff = 0.001  # fast tests
    config.llm_max_retries = 2
    config.api_key = "test-key"
    config.base_url = None
    config.provider = LLMProvider.OPENAI
    config.prompts = {}
    return config


class TestLiteLLMGateway:
    @pytest.mark.asyncio
    async def test_litellm_success_path(self):
        """When LiteLLM is available and succeeds, should return response and track tokens."""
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

            result = await client.acall(
                system_prompt="sys", user_message="user",
                model="gpt-4o", provider=LLMProvider.OPENAI,
                temperature=0.0, max_retries=1,
            )

        assert result == "Hello world"
        assert client.total_prompt_tokens == 10
        assert client.total_completion_tokens == 5
        assert client.api_calls == 1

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

        # Force litellm import to fail
        with patch("builtins.__import__", side_effect=lambda name, *a, **kw: (_ for _ in ()).throw(ImportError()) if name == "litellm" else __builtins__.__import__(name, *a, **kw)):
            with patch.object(client, "_get_async_openai_client", return_value=mock_openai_client):
                result = await client.acall(
                    system_prompt="sys", user_message="user",
                    model="gpt-4o", provider=LLMProvider.OPENAI,
                    temperature=0.0, max_retries=1,
                )

        assert result == "Native response"
        assert client.api_calls == 1

    @pytest.mark.asyncio
    async def test_litellm_exception_falls_to_native(self):
        """When LiteLLM raises at runtime, should fall back to native SDK and record failure."""
        config = _make_config()
        client = LLMClient(config)

        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Fallback response"))]
        mock_response.usage = MagicMock(prompt_tokens=5, completion_tokens=3, total_tokens=8)

        mock_openai_client = AsyncMock()
        mock_openai_client.chat.completions.create = AsyncMock(return_value=mock_response)

        with patch.dict("sys.modules", {"litellm": MagicMock()}):
            import sys
            litellm_mock = sys.modules["litellm"]
            litellm_mock.acompletion = AsyncMock(side_effect=Exception("Gateway offline"))
            litellm_mock.telemetry = True

            with patch.object(client, "_get_async_openai_client", return_value=mock_openai_client):
                result = await client.acall(
                    system_prompt="sys", user_message="user",
                    model="gpt-4o", provider=LLMProvider.OPENAI,
                    temperature=0.0, max_retries=1,
                )

        assert result == "Fallback response"


class TestAnthropicFallback:
    @pytest.mark.asyncio
    async def test_anthropic_token_tracking(self):
        """Anthropic SDK path should correctly track tokens."""
        config = _make_config()
        client = LLMClient(config)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="Anthropic response")]
        mock_response.usage = MagicMock(input_tokens=20, output_tokens=10)

        mock_anthropic_client = AsyncMock()
        mock_anthropic_client.messages.create = AsyncMock(return_value=mock_response)

        with patch.object(client, "_get_async_anthropic_client", return_value=mock_anthropic_client):
            result = await client._acall_anthropic_instance(
                "system", "user", model="claude-3", temperature=0.0,
                api_key="key",
            )

        assert result == "Anthropic response"
        assert client.total_prompt_tokens == 20
        assert client.total_completion_tokens == 10
        assert client.total_tokens == 30
        assert client.api_calls == 1

    @pytest.mark.asyncio
    async def test_anthropic_retry_on_connection_error(self):
        """Anthropic should retry on APIConnectionError."""
        config = _make_config()
        config.llm_retry_backoff = 0.001
        client = LLMClient(config)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="OK after retry")]
        mock_response.usage = MagicMock(input_tokens=5, output_tokens=3)

        mock_anthropic_client = AsyncMock()
        # Fail once, then succeed
        from anthropic import APIConnectionError
        mock_anthropic_client.messages.create = AsyncMock(
            side_effect=[APIConnectionError(request=MagicMock()), mock_response]
        )

        with patch.object(client, "_get_async_anthropic_client", return_value=mock_anthropic_client):
            result = await client._acall_anthropic_instance(
                "system", "user", model="claude-3", temperature=0.0,
                api_key="key", max_retries=2,
            )

        assert result == "OK after retry"
        assert mock_anthropic_client.messages.create.call_count == 2


class TestHuggingFaceRetry:
    @pytest.mark.asyncio
    async def test_huggingface_retry_on_transport_error(self):
        """HuggingFace path should retry on httpx.TransportError."""
        import httpx
        config = _make_config()
        config.llm_retry_backoff = 0.001
        client = LLMClient(config)

        success_response = MagicMock()
        success_response.status_code = 200
        success_response.json.return_value = [{"generated_text": "HF result"}]
        success_response.raise_for_status = MagicMock()

        mock_http = AsyncMock()
        mock_http.__aenter__ = AsyncMock(return_value=mock_http)
        mock_http.__aexit__ = AsyncMock(return_value=False)
        mock_http.post = AsyncMock(
            side_effect=[httpx.TransportError("Connection reset"), success_response]
        )

        with patch("httpx.AsyncClient", return_value=mock_http):
            result = await client._acall_huggingface_instance(
                "system", "user", model="bigscience/bloom",
                temperature=0.7, api_key="hf-key", max_retries=2,
            )

        assert result == "HF result"
        assert mock_http.post.call_count == 2
