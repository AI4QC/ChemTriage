import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from chemtriage.agents.adapters import OpenAIAdapter
from chemtriage.agents.llm_client import LLMClient
from chemtriage.config import Config, LLMProvider


def test_bailian_provider_uses_dashscope_compatible_base_url():
    with (
        patch("chemtriage.config.load_dotenv", return_value=True),
        patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "bailian",
                "LLM_API_KEY": "test-key",
                "PLANNER_MODEL": "deepseek-v4-pro",
                "SAFETY_MODEL": "deepseek-v4-pro",
                "ARBITER_MODEL": "deepseek-v4-pro",
            },
            clear=True,
        ),
    ):
        config = Config.from_env()

    assert config.provider == LLMProvider.BAILIAN
    assert config.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert config.planner_model == "deepseek-v4-pro"
    assert config.safety_model == "deepseek-v4-pro"
    assert config.arbiter_model == "deepseek-v4-pro"


def test_config_reads_explicit_max_output_tokens():
    with (
        patch("chemtriage.config.load_dotenv", return_value=True),
        patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai-compatible",
                "LLM_API_KEY": "test-key",
                "LLM_MAX_OUTPUT_TOKENS": "12288",
            },
            clear=True,
        ),
    ):
        config = Config.from_env()

    assert config.llm_max_output_tokens == 12288


def test_bailian_provider_reuses_openai_adapter():
    config = MagicMock()
    config.provider = LLMProvider.BAILIAN
    config.api_key = "test-key"
    config.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    config.prompts = {}
    config.agent_overrides = {}
    config.prompt_cache_enabled = False
    config.cost_tracking_enabled = False
    config.cost_tracking_file = "/tmp/test_bailian_costs.json"
    config.max_budget_usd = 100.0

    client = LLMClient(config)

    assert isinstance(client.adapters[LLMProvider.BAILIAN], OpenAIAdapter)


@pytest.mark.asyncio
async def test_bailian_litellm_uses_openai_compatible_prefix():
    config = MagicMock()
    config.provider = LLMProvider.BAILIAN
    config.api_key = "test-key"
    config.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    config.prompts = {}
    config.agent_overrides = {}
    config.prompt_cache_enabled = False
    config.cost_tracking_enabled = False
    config.cost_tracking_file = "/tmp/test_bailian_costs.json"
    config.max_budget_usd = 100.0

    client = LLMClient(config)
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content="ok"))]
    mock_response.usage = MagicMock(prompt_tokens=1, completion_tokens=1)

    with patch.dict("sys.modules", {"litellm": MagicMock()}):
        import sys

        litellm_mock = sys.modules["litellm"]
        litellm_mock.acompletion = AsyncMock(return_value=mock_response)
        litellm_mock.telemetry = True
        litellm_mock.completion_cost = MagicMock(return_value=0.0)

        result = await client.acall(
            system_prompt="sys",
            user_message="user",
            model="deepseek-v4-pro",
            provider=LLMProvider.BAILIAN,
            temperature=0.0,
            api_key="test-key",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )

    assert result == "ok"
    litellm_mock.acompletion.assert_awaited_once()
    call_kwargs = litellm_mock.acompletion.await_args.kwargs
    assert call_kwargs["model"] == "openai/deepseek-v4-pro"
    assert call_kwargs["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
