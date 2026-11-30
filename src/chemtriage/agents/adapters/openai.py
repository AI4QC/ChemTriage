import asyncio
import logging
from typing import Any
from chemtriage.agents.adapters.base import BaseLLMAdapter
from chemtriage.config import Config, LLMProvider

try:
    from openai import AsyncOpenAI, APIConnectionError, APITimeoutError, RateLimitError
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    AsyncOpenAI = None
    APIConnectionError = Exception
    APITimeoutError = Exception
    RateLimitError = Exception

logger = logging.getLogger(__name__)

class OpenAIAdapter(BaseLLMAdapter):
    """Adapter for OpenAI-compatible APIs."""

    def __init__(self, config: Config):
        self.config = config

    def _get_client(
        self,
        api_key: str | None,
        base_url: str | None,
        request_timeout: float = 60.0,
    ) -> Any:
        if not OPENAI_AVAILABLE:
            raise ImportError("openai SDK not installed. Please `pip install chemtriage[llm]`.")
        
        target_url = base_url or self.config.base_url
        target_key = api_key or self.config.api_key
        
        return AsyncOpenAI(
            api_key=target_key,
            base_url=target_url,
            timeout=request_timeout,
        )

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
        request_timeout = float(kwargs.get("request_timeout", 60.0))
        max_tokens = kwargs.get("max_tokens")
        client = self._get_client(api_key, base_url, request_timeout=request_timeout)
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    temperature=temperature,
                    # `None` means "do not send it". The caller already drops
                    # top_p when it is 1.0 because the GPT-5.6 family rejects
                    # the parameter outright; putting the default back here
                    # made the fallback route fail on exactly the models the
                    # gateway route had been fixed to support, so a gateway
                    # blip became a dead end instead of a second chance.
                    **({"top_p": top_p} if top_p is not None else {}),
                    **({"max_tokens": int(max_tokens)} if max_tokens is not None else {}),
                )
                finish_reason = str(
                    getattr(response.choices[0], "finish_reason", "") or ""
                ).casefold()
                if finish_reason == "error":
                    raise RuntimeError(
                        "Provider returned finish_reason=error with empty content"
                    )
                content = response.choices[0].message.content or ""
                usage = getattr(response, "usage", None)
                
                return {
                    "content": content,
                    "prompt_tokens": usage.prompt_tokens if usage else 0,
                    "completion_tokens": usage.completion_tokens if usage else 0,
                    "total_tokens": usage.total_tokens if usage else 0,
                    "cost_usd": 0.0, # Will be calculated by LLMClient if possible
                    "model_name": model
                }
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("OpenAI call failed after retries")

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
        client = self._get_client(api_key, kwargs.get("base_url"))
        content_array = [{"type": "text", "text": user_message}]
        
        if frames_b64:
            for idx, b64_img in enumerate(frames_b64, start=1):
                content_array.append({"type": "text", "text": f"--- Frame {idx} ---"})
                content_array.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64_img}"},
                })

        last_error = None
        for attempt in range(max_retries + 1):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": content_array},
                    ],
                    temperature=temperature,
                    **({"top_p": top_p} if top_p is not None else {}),
                )
                
                content = response.choices[0].message.content or ""
                usage = getattr(response, "usage", None)
                
                return {
                    "content": content,
                    "prompt_tokens": usage.prompt_tokens if usage else 0,
                    "completion_tokens": usage.completion_tokens if usage else 0,
                    "total_tokens": usage.total_tokens if usage else 0,
                    "cost_usd": 0.0,
                    "model_name": model
                }
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("OpenAI multimodal call failed")
