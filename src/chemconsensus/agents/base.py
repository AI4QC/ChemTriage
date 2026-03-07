"""Base Agent class for ChemConsensus — multi-provider LLM support."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from rich.console import Console

from chemconsensus.config import Config, LLMProvider

console = Console()
logger = logging.getLogger(__name__)

# Retry configuration
MAX_RETRIES = 3
RETRY_BACKOFF_BASE = 2.0  # seconds


class AgentError(Exception):
    """Raised when an agent encounters a non-recoverable error."""


class BaseAgent(ABC):
    """Abstract base class for all ChemConsensus agents.

    Provides:
        - Unified LLM call interface supporting multiple providers
        - Automatic retry with exponential backoff on transient errors
        - JSON response parsing with markdown fence handling + json-repair fallback
        - Token usage tracking
        - Logging via rich console
    """

    def __init__(self, config: Config, name: str = "Agent"):
        self.config = config
        self.name = name
        self._client: Any = None
        # Token tracking
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_tokens: int = 0
        self.api_calls: int = 0

    def log(self, message: str, style: str = "bold") -> None:
        """Log a message with the agent's name."""
        console.print(f"[{style}][{self.name}][/{style}] {message}")

    def _get_async_openai_client(self) -> Any:
        """Get or create an Async OpenAI-compatible client."""
        if self._client is None:
            from openai import AsyncOpenAI

            kwargs: dict[str, Any] = {"api_key": self.config.api_key}

            # Set base URL for non-default providers
            if self.config.provider in (
                LLMProvider.OPENAI_COMPATIBLE,
                LLMProvider.DEEPSEEK,
                LLMProvider.ZHIPU,
                LLMProvider.OLLAMA,
            ):
                kwargs["base_url"] = self.config.base_url
            elif self.config.provider == LLMProvider.OPENAI and self.config.base_url:
                kwargs["base_url"] = self.config.base_url

            kwargs["timeout"] = 60.0
            self._client = AsyncOpenAI(**kwargs)
        return self._client

    def _get_async_anthropic_client(self) -> Any:
        """Get or create an Async Anthropic client."""
        # Anthropic uses a separate SDK, always create fresh if needed
        import anthropic
        return anthropic.AsyncAnthropic(api_key=self.config.api_key, timeout=60.0)

    async def acall_llm(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Unified async LLM call — routes to the correct provider.

        This is the main method all agents should use. It automatically
        handles provider differences, retry logic, and error handling.

        Args:
            system_prompt: System prompt for the model.
            user_message: User message content.
            model: Model name override. Defaults to config.planner_model.
            temperature: Sampling temperature.
            max_retries: Number of retries on transient errors.

        Returns:
            Response text from the model.

        Raises:
            AgentError: If the API call fails after all retries.
        """
        import asyncio
        provider = self.config.provider

        # For Anthropic provider, use Anthropic SDK
        if provider == LLMProvider.ANTHROPIC:
            return await self._acall_anthropic(
                system_prompt, user_message,
                model=model or self.config.arbiter_model,
                temperature=temperature,
                max_retries=max_retries,
            )

        # For HuggingFace, use HF Inference via httpx
        if provider == LLMProvider.HUGGINGFACE:
            return await self._acall_huggingface(
                system_prompt, user_message,
                model=model or self.config.planner_model,
                temperature=temperature,
            )

        # Everything else uses OpenAI-compatible API
        return await self._acall_openai_compatible(
            system_prompt, user_message,
            model=model or self.config.planner_model,
            temperature=temperature,
            max_retries=max_retries,
        )

    async def _acall_openai_compatible(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call any OpenAI-compatible API async (OpenAI, aihubmix, DeepSeek, Zhipu, Ollama, vLLM)."""
        from openai import APIConnectionError, APITimeoutError, RateLimitError
        import asyncio

        client = self._get_async_openai_client()

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "temperature": temperature,
        }

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                provider_label = self.config.provider.value
                self.log(f"Calling {model} via {provider_label}...")
                response = await client.chat.completions.create(**kwargs)
                result = response.choices[0].message.content or ""

                # Track token usage
                if hasattr(response, 'usage') and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.log(f"Got response ({len(result)} chars, {pt}+{ct} tokens)")
                else:
                    self.api_calls += 1
                    self.log(f"Got response ({len(result)} chars)")
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"⚠ Retrying in {wait:.0f}s ({type(exc).__name__})")
                    logger.warning("API error (attempt %d/%d): %s", attempt + 1, max_retries + 1, exc)
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"LLM API call failed ({self.config.provider.value}): {exc}") from exc

        raise AgentError(f"LLM API call failed after {max_retries + 1} attempts: {last_error}")

    async def _acall_anthropic(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call Anthropic Claude API async."""
        import anthropic
        import asyncio

        client = self._get_async_anthropic_client()

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self.log(f"Calling {model} via anthropic...")
                response = await client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_message}],
                    temperature=temperature,
                )
                result = response.content[0].text
                self.log(f"Got response ({len(result)} chars)")
                return result
            except (anthropic.APIConnectionError, anthropic.RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"⚠ Retrying in {wait:.0f}s ({type(exc).__name__})")
                    logger.warning("Anthropic API error (attempt %d/%d): %s", attempt + 1, max_retries + 1, exc)
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"Anthropic API call failed: {exc}") from exc

        raise AgentError(f"Anthropic API call failed after {max_retries + 1} attempts: {last_error}")

    async def _acall_huggingface(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        """Call HuggingFace Inference API async."""
        import httpx

        url = f"{self.config.base_url}/{model}"
        headers = {"Authorization": f"Bearer {self.config.api_key}"}
        payload = {
            "inputs": f"[INST] <<SYS>>\n{system_prompt}\n<</SYS>>\n\n{user_message} [/INST]",
            "parameters": {"temperature": temperature, "max_new_tokens": 4096},
        }

        try:
            self.log(f"Calling {model} via huggingface...")
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, headers=headers, json=payload, timeout=120.0)
                resp.raise_for_status()
                data = resp.json()
            if isinstance(data, list) and data:
                result = data[0].get("generated_text", "")
            else:
                result = str(data)
            self.log(f"Got response ({len(result)} chars)")
            return result
        except Exception as exc:
            raise AgentError(f"HuggingFace API call failed: {exc}") from exc

    # ── Legacy compatibility methods ─────────────────────────

    async def acall_openai(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        response_format: dict[str, Any] | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Legacy: call OpenAI API wrapper. Now routes through acall_llm."""
        return await self.acall_llm(
            system_prompt=system_prompt,
            user_message=user_message,
            model=model,
            temperature=temperature,
            max_retries=max_retries,
        )

    async def acall_anthropic(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Legacy: call Anthropic API wrapper. Routes through the configured provider."""
        if self.config.provider != LLMProvider.ANTHROPIC:
            return await self.acall_llm(
                system_prompt=system_prompt,
                user_message=user_message,
                model=model,
                temperature=temperature,
                max_retries=max_retries,
            )
        return await self._acall_anthropic(
            system_prompt, user_message,
            model=model or self.config.arbiter_model,
            temperature=temperature,
            max_tokens=max_tokens,
            max_retries=max_retries,
        )

    # ── JSON Parsing ─────────────────────────────────────────

    @staticmethod
    def parse_json_response(text: str) -> dict[str, Any]:
        """Extract and parse JSON from an LLM response.

        Uses a 4-level fallback strategy:
            1. Strip markdown fences → json.loads
            2. Brace-matching extraction → json.loads
            3. json-repair library (handles trailing commas, comments, etc.)
            4. AgentError with full diagnostic

        Args:
            text: Raw LLM response text.

        Returns:
            Parsed JSON as a Python dict.

        Raises:
            AgentError: If JSON cannot be extracted or parsed after all attempts.
        """
        import re

        cleaned = text.strip()

        # Level 1: Remove markdown code fences if present
        if cleaned.startswith("```"):
            first_newline = cleaned.find("\n")
            if first_newline != -1:
                last_fence = cleaned.rfind("```")
                if last_fence > first_newline:
                    cleaned = cleaned[first_newline + 1 : last_fence].strip()

        # Level 2: Find JSON object by brace matching
        if not cleaned.startswith("{"):
            start = cleaned.find("{")
            if start != -1:
                depth = 0
                for i, ch in enumerate(cleaned[start:], start=start):
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            cleaned = cleaned[start : i + 1]
                            break

        # Attempt standard parse
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # Level 3: json-repair — handles trailing commas, single quotes,
        # unquoted keys, comments, and other common LLM quirks
        try:
            from json_repair import repair_json
            repaired = repair_json(cleaned, return_objects=True)
            if isinstance(repaired, dict):
                logger.info("JSON repaired successfully via json-repair")
                return repaired
        except Exception:
            pass

        # Level 4: Last resort — try to extract from the full original text
        try:
            from json_repair import repair_json
            repaired = repair_json(text.strip(), return_objects=True)
            if isinstance(repaired, dict):
                logger.info("JSON repaired from raw text via json-repair")
                return repaired
        except Exception:
            pass

        raise AgentError(
            f"Failed to parse JSON from LLM response after all repair attempts.\n"
            f"Response (first 500 chars): {text[:500]}"
        )

    # ── Multimodal LLM Routing ───────────────────────────────

    async def acall_multimodal_llm(
        self,
        system_prompt: str,
        user_message: str,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        model: str | None = None,
        provider: LLMProvider | None = None,
        temperature: float = 0.1,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Unified async multimodal LLM call supporting retry and exponential backoff."""
        import asyncio
        import os
        
        provider = provider or self.config.provider
        model = model or self.config.arbiter_model

        if provider == LLMProvider.GOOGLE and video_path:
            return await self._acall_google_multimodal(
                system_prompt, user_message, video_path, model, temperature, max_retries
            )
            
        # For OpenAI or others using base64:
        return await self._acall_openai_multimodal(
            system_prompt, user_message, frames_b64 or [], model, temperature, max_retries
        )

    async def _acall_openai_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        frames_b64: list[str],
        model: str,
        temperature: float,
        max_retries: int,
    ) -> str:
        """Process multiple base64 images via OpenAI-compatible vision format."""
        from openai import APIConnectionError, APITimeoutError, RateLimitError
        import asyncio

        client = self._get_async_openai_client()

        content_array: list[Any] = [{"type": "text", "text": user_message}]
        for idx, b64_img in enumerate(frames_b64, start=1):
            content_array.append({"type": "text", "text": f"--- Frame {idx} ---"})
            content_array.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64_img}"}
            })

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content_array},
            ],
            "temperature": temperature,
            "max_tokens": 800,
        }

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self.log(f"Calling {model} via openai vision payload...")
                response = await client.chat.completions.create(**kwargs)
                result = response.choices[0].message.content or ""
                
                if hasattr(response, 'usage') and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.log(f"Got multimodal response ({len(result)} chars, {pt}+{ct} tokens)")
                else:
                    self.api_calls += 1
                    self.log(f"Got multimodal response ({len(result)} chars)")
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"⚠ Retrying Vision API in {wait:.0f}s ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"OpenAI Multimodal call failed: {exc}") from exc

        raise AgentError(f"Vision API call failed after {max_retries + 1} attempts: {last_error}")

    async def _acall_google_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        video_path: str,
        model: str,
        temperature: float,
        max_retries: int,
    ) -> str:
        """Process native video file via Google GenAI SDK."""
        import time
        import asyncio
        import os
        try:
            from google import genai
            from google.genai import types
            from google.genai.errors import APIError
        except ImportError:
            raise AgentError("google-genai SDK not installed. Please `pip install google-genai`.")

        api_key = getattr(self.config, "google_api_key", self.config.api_key)
        if not api_key:
            raise AgentError("Missing Google API Key for Gemini video processing.")

        client = genai.Client(api_key=api_key)

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self.log(f"Uploading native video to Google Cloud: {os.path.basename(video_path)}...")
                uploaded_file = client.files.upload(file=video_path)
                
                while uploaded_file.state.name == "PROCESSING":
                    self.log("Gemini is processing the video file...", style="dim")
                    time.sleep(2)  # SDK upload often needs sync sleep
                    uploaded_file = client.files.get(name=uploaded_file.name)
                
                if uploaded_file.state.name == "FAILED":
                    raise AgentError("Gemini failed to process the video.")

                self.log(f"Calling {model} via google native video...")
                response = client.models.generate_content(
                    model=model,
                    contents=[
                        uploaded_file,
                        f"{system_prompt}\n\n{user_message}"
                    ],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=temperature
                    )
                )
                
                self.api_calls += 1
                result = response.text or "{}"
                self.log(f"Got multimodal response ({len(result)} chars)")
                return result

            except APIError as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"⚠ Retrying Gemini API in {wait:.0f}s ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"Gemini Multimodal call failed: {exc}") from exc

        raise AgentError(f"Gemini API call failed after {max_retries + 1} attempts: {last_error}")

    @abstractmethod
    async def arun(self, *args: Any, **kwargs: Any) -> Any:
        """Execute this agent's primary function."""
        ...
