import asyncio
import os
import logging
from typing import Any
from chemconsensus.agents.adapters.base import BaseLLMAdapter
from chemconsensus.config import Config, LLMProvider

try:
    from google import genai
    from google.genai import types
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False
    genai = None
    types = None

logger = logging.getLogger(__name__)

class GoogleAdapter(BaseLLMAdapter):
    """Adapter for Google Gemini API."""

    def __init__(self, config: Config):
        self.config = config

    def _get_client(self, api_key: str | None) -> Any:
        if not GOOGLE_AVAILABLE:
            raise ImportError("google-genai SDK not installed. Please `pip install chemconsensus[llm]`.")
        
        target_key = api_key or getattr(self.config, "google_api_key", self.config.api_key)
        return genai.Client(api_key=target_key)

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
        # Google adapter acall logic is similar to its multimodal logic but simpler
        client = self._get_client(api_key)
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=f"{system_prompt}\n\n{user_message}",
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        top_p=top_p if top_p is not None else 1.0,
                    ),
                )
                
                usage = getattr(response, "usage_metadata", None)
                return {
                    "content": response.text or "",
                    "prompt_tokens": usage.prompt_token_count if usage else 0,
                    "completion_tokens": usage.candidates_token_count if usage else 0,
                    "total_tokens": (usage.prompt_token_count + usage.candidates_token_count) if usage else 0,
                    "cost_usd": 0.0,
                    "model_name": model
                }
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("Google Gemini call failed after retries")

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
        client = self._get_client(api_key)
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                contents = []
                for f_path in [video_path, audio_path]:
                    if f_path and os.path.exists(f_path):
                        uploaded_file = client.files.upload(file=f_path)
                        while uploaded_file.state.name == "PROCESSING":
                            await asyncio.sleep(2)
                            uploaded_file = client.files.get(name=uploaded_file.name)
                        contents.append(uploaded_file)
                
                contents.append(f"{system_prompt}\n\n{user_message}")
                
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        top_p=top_p if top_p is not None else 1.0,
                    ),
                )
                
                usage = getattr(response, "usage_metadata", None)
                return {
                    "content": response.text or "",
                    "prompt_tokens": usage.prompt_token_count if usage else 0,
                    "completion_tokens": usage.candidates_token_count if usage else 0,
                    "total_tokens": (usage.prompt_token_count + usage.candidates_token_count) if usage else 0,
                    "cost_usd": 0.0,
                    "model_name": model
                }
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise last_error or Exception("Google Gemini multimodal call failed")
