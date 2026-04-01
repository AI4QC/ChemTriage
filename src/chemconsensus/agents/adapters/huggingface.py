import asyncio
import logging
import httpx
from typing import Any
from chemconsensus.agents.adapters.base import BaseLLMAdapter
from chemconsensus.config import Config, LLMProvider, PROVIDER_BASE_URLS

logger = logging.getLogger(__name__)

class HuggingFaceAdapter(BaseLLMAdapter):
    """Adapter for HuggingFace Inference API."""

    def __init__(self, config: Config):
        self.config = config

    async def acall(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        api_key: str | None = None,
        base_url: str | None = None,
        max_retries: int = 3,
        **kwargs: Any,
    ) -> dict[str, Any]:
        target_key = api_key or self.config.api_key
        target_url = base_url or PROVIDER_BASE_URLS[LLMProvider.HUGGINGFACE]
        url = f"{target_url}/{model}"
        headers = {"Authorization": f"Bearer {target_key}"}
        payload = {
            "inputs": f"[INST] <<SYS>>\n{system_prompt}\n<</SYS>>\n\n{user_message} [/INST]",
            "parameters": {"temperature": temperature, "max_new_tokens": 1024},
        }
        
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient() as client:
                    resp = await client.post(url, headers=headers, json=payload, timeout=60.0)
                    resp.raise_for_status()
                    data = resp.json()
                
                if isinstance(data, list) and data:
                    content = data[0].get("generated_text", "")
                else:
                    content = str(data)
                
                return {
                    "content": content,
                    "prompt_tokens": 0, # HF API doesn't always provide usage without specific config
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "cost_usd": 0.0,
                    "model_name": model
                }
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("HuggingFace call failed after retries")

    async def acall_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        api_key: str | None = None,
        max_retries: int = 3,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        raise NotImplementedError("HuggingFace multimodal adapter not yet implemented.")
