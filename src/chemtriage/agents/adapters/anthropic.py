import asyncio
import logging
from typing import Any
from chemtriage.agents.adapters.base import BaseLLMAdapter
from chemtriage.config import Config, LLMProvider

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    anthropic = None

logger = logging.getLogger(__name__)

class AnthropicAdapter(BaseLLMAdapter):
    """Adapter for Anthropic Claude API."""

    def __init__(self, config: Config):
        self.config = config

    def _get_client(self, api_key: str | None, base_url: str | None) -> Any:
        if not ANTHROPIC_AVAILABLE:
            raise ImportError("anthropic SDK not installed. Please `pip install chemtriage[llm]`.")
        
        target_url = base_url or getattr(self.config, "anthropic_base_url", self.config.base_url)
        target_key = api_key or self.config.api_key
        
        return anthropic.AsyncAnthropic(api_key=target_key, base_url=target_url, timeout=60.0)

    async def acall(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        top_p: float | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        max_retries: int = 3,
        **kwargs: Any,
    ) -> dict[str, Any]:
        client = self._get_client(api_key, base_url)
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                response = await client.messages.create(
                    model=model,
                    # Anthropic requires this parameter, so it cannot simply be
                    # dropped the way it is for OpenAI. Set far above the
                    # observed p90 of ~4.4k: a cap that truncates a reasoning
                    # model produces a short answer, not an error, and the
                    # fragment is then scored as though it were complete.
                    max_tokens=int(kwargs.get("max_tokens") or 32000),
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_message}],
                    temperature=temperature,
                    top_p=top_p if top_p is not None else 1.0,
                )
                
                content = response.content[0].text or ""
                usage = getattr(response, "usage", None)
                
                return {
                    "content": content,
                    "prompt_tokens": usage.input_tokens if usage else 0,
                    "completion_tokens": usage.output_tokens if usage else 0,
                    "total_tokens": (usage.input_tokens + usage.output_tokens) if usage else 0,
                    "cost_usd": 0.0,
                    "model_name": model
                }
            except (anthropic.APIConnectionError, anthropic.APITimeoutError, anthropic.RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("Anthropic call failed after retries")

    async def acall_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        top_p: float | None = None,
        api_key: str | None = None,
        max_retries: int = 3,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        # Anthropic standard vision uses base64 images in messages
        # Implementation depends on specific requirements, but for consistency we use acall layout
        # (Current client uses acall_llm which is not multimodal-centric for Anthropic yet)
        raise NotImplementedError("Anthropic multimodal adapter not yet refined for standalone use.")
