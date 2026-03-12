"""Base Agent class for ChemConsensus — multi-provider LLM support."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from rich.console import Console

from pathlib import Path
from jinja2 import Template
from chemconsensus.config import Config, LLMProvider
from chemconsensus.models.schemas import RiskLevel, SafetyTier, EnvironmentContext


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
        - Per-agent configuration resolution based on an `agent_key`

    Attributes:
        config (Config): Global system configuration.
        name (str): Human-readable name (e.g., 'Toxicologist').
        agent_key (str): Unique identifier used for looking up per-agent LLM 
            overrides in the environment (e.g., 'toxicologist').
    """

    def __init__(self, config: Config, name: str = "Agent", agent_key: str | None = None):
        self.config = config
        self.name = name
        self.agent_key = agent_key or name.lower().replace(" ", "_").replace("️", "").replace("🧪", "").replace("🚦", "").replace("☣️", "").replace("⚙️", "").replace("📦", "").replace("🔥", "").replace("👁️", "").replace("⚗️", "")
        self._client: Any = None
        # Token tracking
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_tokens: int = 0
        self.api_calls: int = 0
        
        # Load physics engine configuration
        self.physics_config: dict[str, Any] = {}
        physics_path = Path(__file__).parent.parent / "data" / "physics_engine.json"
        if not physics_path.exists():
            # Fallback to absolute or sibling if nested differently
            physics_path = Path(__file__).parent.parent.parent.parent / "data" / "physics_engine.json"
            
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    self.physics_config = json.load(f)
            except Exception as e:
                logger.error(f"Failed to load physics_config: {e}") # Standard logger OK, but could parameterize

    def log(self, message: str, style: str = "bold") -> None:
        """Log a message with the agent's name."""
        console.print(f"[{style}][{self.name}][/{style}] {message}")

    def _get_agent_config(self) -> Any:
        """Resolve specific config for this agent instance."""
        from chemconsensus.config import AgentConfig
        return self.config.agent_overrides.get(self.agent_key, AgentConfig())

    def _get_async_openai_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Get or create an Async OpenAI-compatible client."""
        # Note: If per-agent credentials vary, we might need multiple clients.
        # For simplicity, if base_url or api_key is provided, we create a one-off client or cache by (url, key)
        from openai import AsyncOpenAI
        
        target_url = base_url or self.config.base_url
        target_key = api_key or self.config.api_key

        # Set base URL for non-default providers
        # (This logic is slightly updated to be more flexible)
        kwargs: dict[str, Any] = {"api_key": target_key, "timeout": 60.0}
        if target_url:
            kwargs["base_url"] = target_url

        return AsyncOpenAI(**kwargs)

    def _get_async_anthropic_client(self, api_key: str | None = None) -> Any:
        """Get or create an Async Anthropic client."""
        try:
            import anthropic
        except ImportError:
            raise AgentError("anthropic SDK not installed. Please `pip install anthropic`.")
        return anthropic.AsyncAnthropic(api_key=api_key or self.config.api_key, timeout=60.0)

    async def acall_llm(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Unified async LLM call — routes to the correct provider with agent overrides.

        This is the main method all agents should use. It automatically
        handles provider differences, retry logic, and error handling.
        """
        import asyncio
        override = self._get_agent_config()
        
        provider = override.provider or self.config.provider
        target_model = model or override.model
        
        # Resolve model if still None
        if not target_model:
            if provider == LLMProvider.ANTHROPIC:
                target_model = self.config.arbiter_model
            else:
                target_model = self.config.planner_model

        target_temp = temperature if temperature is not None else (override.temperature or 0.7)
        target_url = override.base_url or self.config.base_url
        target_key = override.api_key or self.config.api_key

        # For Anthropic provider, use Anthropic SDK
        if provider == LLMProvider.ANTHROPIC:
            return await self._acall_anthropic_instance(
                system_prompt, user_message,
                model=target_model,
                temperature=target_temp,
                api_key=target_key,
                max_retries=max_retries,
            )

        # For HuggingFace, use HF Inference via httpx
        if provider == LLMProvider.HUGGINGFACE:
            return await self._acall_huggingface_instance(
                system_prompt, user_message,
                model=target_model,
                temperature=target_temp,
                base_url=target_url,
                api_key=target_key,
            )

        # Everything else uses OpenAI-compatible API
        return await self._acall_openai_instance(
            system_prompt, user_message,
            model=target_model,
            temperature=target_temp,
            provider=provider,
            base_url=target_url,
            api_key=target_key,
            max_retries=max_retries,
        )

    async def _acall_openai_instance(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        provider: LLMProvider,
        base_url: str,
        api_key: str,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call any OpenAI-compatible API async with specific instance settings."""
        from openai import APIConnectionError, APITimeoutError, RateLimitError
        import asyncio

        client = self._get_async_openai_client(base_url=base_url, api_key=api_key)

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
                self.log(f"Calling {model} via {provider.value}...")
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
                    self.log(f"Response received ({len(result)} chars). Tokens: {pt} prompt, {ct} completion.")
                else:
                    self.api_calls += 1
                    self.log(f"Response received ({len(result)} chars).")
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"{provider.value} API call failed: {exc}") from exc

        raise AgentError(f"API call failed after {max_retries + 1} attempts. Last error: {last_error}")

    async def _acall_anthropic_instance(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        api_key: str,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call Anthropic Claude API async with specific instance settings."""
        import anthropic
        import asyncio

        client = self._get_async_anthropic_client(api_key=api_key)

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
                self.log(f"Response received ({len(result)} chars).")
                return result
            except (anthropic.APIConnectionError, anthropic.RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"Anthropic API call failed: {exc}") from exc

        raise AgentError(f"API call failed after {max_retries + 1} attempts. Last error: {last_error}")

    async def _acall_huggingface_instance(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        base_url: str,
        api_key: str,
    ) -> str:
        """Call HuggingFace Inference API async with specific instance settings."""
        import httpx

        url = f"{base_url}/{model}"
        headers = {"Authorization": f"Bearer {api_key}"}
        payload = {
            "inputs": f"[INST] <<SYS>>\n{system_prompt}\n<</SYS>>\n\n{user_message} [/INST]",
            "parameters": {"temperature": temperature, "max_new_tokens": 1024},
        }

        try:
            self.log(f"Calling {model} via huggingface...")
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, headers=headers, json=payload, timeout=60.0)
                resp.raise_for_status()
                data = resp.json()
            if isinstance(data, list) and data:
                result = data[0].get("generated_text", "")
            else:
                result = str(data)
            self.log(f"Response received ({len(result)} chars).")
            return result
        except Exception as exc:
            raise AgentError(f"HuggingFace API call failed: {exc}") from exc

    # ── Legacy compatibility methods ─────────────────────────

    async def acall_openai(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.7,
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
        temperature: float = 0.7,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Legacy: call Anthropic API wrapper. Routes through the configured provider."""
        override = self._get_agent_config()
        provider = override.provider or self.config.provider

        # If the provider is not Anthropic, use the unified acall_llm
        if provider != LLMProvider.ANTHROPIC:
            return await self.acall_llm(
                system_prompt=system_prompt,
                user_message=user_message,
                model=model,
                temperature=temperature,
                max_retries=max_retries,
            )
            
        return await self._acall_anthropic_instance(
            system_prompt, user_message,
            model=model or override.model or self.config.arbiter_model,
            temperature=temperature,
            api_key=override.api_key or self.config.api_key,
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
                logger.info("JSON repaired successfully with json-repair.")
                return repaired
        except Exception:
            pass

        # Level 4: Last resort — try to extract from the full original text
        try:
            from json_repair import repair_json
            repaired = repair_json(text.strip(), return_objects=True)
            if isinstance(repaired, dict):
                logger.info("JSON repaired successfully from raw text with json-repair.")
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
        audio_path: str | None = None,
        model: str | None = None,
        provider: LLMProvider | None = None,
        temperature: float = 0.0, # Or a separate default for vision
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Unified async multimodal LLM call supporting retry and exponential backoff."""
        import asyncio
        import os
        
        provider = provider or self.config.provider
        model = model or self.config.arbiter_model

        if provider == LLMProvider.GOOGLE and (video_path or audio_path):
            return await self._acall_google_multimodal(
                system_prompt, user_message, video_path, audio_path, model, temperature, max_retries
            )
            
        # For OpenAI or others using base64 (Note: OpenAI vision doesn't natively support audio files in this way yet)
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
                self.log(f"Calling Vision Model {model}...")
                response = await client.chat.completions.create(**kwargs)
                result = response.choices[0].message.content or ""
                
                if hasattr(response, 'usage') and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.log(f"Response received ({len(result)} chars). Tokens: {pt} prompt, {ct} completion.")
                else:
                    self.api_calls += 1
                    self.log(f"Response received ({len(result)} chars).")
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"Transient Vision error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"OpenAI Multimodal call failed: {exc}") from exc

        raise AgentError(f"API call failed after {max_retries + 1} attempts. Last error: {last_error}")

    async def _acall_google_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        video_path: str | None,
        audio_path: str | None,
        model: str,
        temperature: float,
        max_retries: int,
    ) -> str:
        """Process native video/audio files via Google GenAI SDK."""
        import time
        import asyncio
        import os
        try:
            from google import genai
            from google.genai import types
            from google.genai.errors import APIError
        except ImportError:
            raise AgentError("google-genai SDK not installed. Please `pip install google-genai` (google-genai, not google-generativeai).")

        api_key = getattr(self.config, "google_api_key", self.config.api_key)
        if not api_key:
            raise AgentError("Missing Google API Key for Gemini video processing.")

        client = genai.Client(api_key=api_key)

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                contents = []
                # Upload and process files
                for f_path in [video_path, audio_path]:
                    if f_path and os.path.exists(f_path):
                        self.log(f"Uploading {os.path.basename(f_path)} for multimodal processing...")
                        uploaded_file = client.files.upload(file=f_path)
                        
                        while uploaded_file.state.name == "PROCESSING":
                            self.log(f"File {os.path.basename(f_path)} is being processed by Gemini...", style="dim")
                            time.sleep(2)
                            uploaded_file = client.files.get(name=uploaded_file.name)
                        
                        if uploaded_file.state.name == "FAILED":
                            raise AgentError(f"Gemini failed to process {os.path.basename(f_path)}.")
                        contents.append(uploaded_file)

                contents.append(f"{system_prompt}\n\n{user_message}")

                self.log(f"Calling Gemini {model} for multimodal analysis...")
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=temperature
                    )
                )
                
                self.api_calls += 1
                result = response.text or "{}"
                self.log(f"Response received ({len(result)} chars).")
                return result

            except (APIError, Exception) as exc: # Simplified exc grouping
                last_error = exc
                if attempt < max_retries:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
        
        raise AgentError(f"API call failed after {max_retries + 1} attempts. Last error: {last_error}")

    # ── Prompt Management & Token Optimization ───────────────

    def render_prompt(self, template_str: str, context: dict[str, Any]) -> str:
        """Render a prompt template using Jinja2.
        
        Supports dynamic logic (if/else, loops) within system prompts
        to optimize token usage.
        """
        template = Template(template_str)
        return template.render(context)

    def select_prompt_mode(self, environment: EnvironmentContext | None = None) -> str:
        """Select 'lite' or 'full' prompt mode based on environment criticality."""
        if not environment:
            return "full"
            
        # Academic tier often uses simpler, educational-focused checks
        if environment.safety_tier == SafetyTier.ACADEMIC:
            return "lite"
            
        # If user is a master researcher, they can handle less restrictive (lite) prompts for non-critical tasks
        if environment.is_master_researcher and environment.safety_tier != SafetyTier.RESEARCH:
            return "lite"
            
        return "full"

    def get_capabilities(self) -> list[str]:
        """Return a list of safety topics this agent is an expert in.
        
        Used by the SemanticRouter to decide if this agent should be 
        consulted for a given synthesis plan.
        """
        return []

    @abstractmethod
    async def arun(self, *args: Any, **kwargs: Any) -> Any:
        """Execute this agent's primary function."""
        ...
