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

    def _get_openai_client(self) -> Any:
        """Get or create an OpenAI-compatible client."""
        if self._client is None:
            from openai import OpenAI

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

            self._client = OpenAI(**kwargs)
        return self._client

    def _get_anthropic_client(self) -> Any:
        """Get or create an Anthropic client."""
        # Anthropic uses a separate SDK, always create fresh if needed
        import anthropic
        return anthropic.Anthropic(api_key=self.config.api_key)

    def call_llm(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Unified LLM call — routes to the correct provider.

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
        provider = self.config.provider

        # For Anthropic provider, use Anthropic SDK
        if provider == LLMProvider.ANTHROPIC:
            return self._call_anthropic(
                system_prompt, user_message,
                model=model or self.config.arbiter_model,
                temperature=temperature,
                max_retries=max_retries,
            )

        # For HuggingFace, use HF Inference
        if provider == LLMProvider.HUGGINGFACE:
            return self._call_huggingface(
                system_prompt, user_message,
                model=model or self.config.planner_model,
                temperature=temperature,
            )

        # Everything else uses OpenAI-compatible API
        return self._call_openai_compatible(
            system_prompt, user_message,
            model=model or self.config.planner_model,
            temperature=temperature,
            max_retries=max_retries,
        )

    def _call_openai_compatible(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call any OpenAI-compatible API (OpenAI, aihubmix, DeepSeek, Zhipu, Ollama, vLLM)."""
        from openai import APIConnectionError, APITimeoutError, RateLimitError

        client = self._get_openai_client()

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
                response = client.chat.completions.create(**kwargs)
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
                    time.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"LLM API call failed ({self.config.provider.value}): {exc}") from exc

        raise AgentError(f"LLM API call failed after {max_retries + 1} attempts: {last_error}")

    def _call_anthropic(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Call Anthropic Claude API."""
        import anthropic

        client = self._get_anthropic_client()

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self.log(f"Calling {model} via anthropic...")
                response = client.messages.create(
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
                    time.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise AgentError(f"Anthropic API call failed: {exc}") from exc

        raise AgentError(f"Anthropic API call failed after {max_retries + 1} attempts: {last_error}")

    def _call_huggingface(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        """Call HuggingFace Inference API."""
        import requests

        url = f"{self.config.base_url}/{model}"
        headers = {"Authorization": f"Bearer {self.config.api_key}"}
        payload = {
            "inputs": f"[INST] <<SYS>>\n{system_prompt}\n<</SYS>>\n\n{user_message} [/INST]",
            "parameters": {"temperature": temperature, "max_new_tokens": 4096},
        }

        try:
            self.log(f"Calling {model} via huggingface...")
            resp = requests.post(url, headers=headers, json=payload, timeout=120)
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

    def call_openai(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        response_format: dict[str, Any] | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Legacy: call OpenAI API. Now routes through call_llm for the configured provider."""
        return self.call_llm(
            system_prompt=system_prompt,
            user_message=user_message,
            model=model,
            temperature=temperature,
            max_retries=max_retries,
        )

    def call_anthropic(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        max_retries: int = MAX_RETRIES,
    ) -> str:
        """Legacy: call Anthropic API. Routes through the configured provider."""
        # If using a non-Anthropic provider, route through OpenAI-compatible
        if self.config.provider != LLMProvider.ANTHROPIC:
            return self.call_llm(
                system_prompt=system_prompt,
                user_message=user_message,
                model=model,
                temperature=temperature,
                max_retries=max_retries,
            )
        return self._call_anthropic(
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

    @abstractmethod
    def run(self, *args: Any, **kwargs: Any) -> Any:
        """Execute this agent's primary function."""
        ...
