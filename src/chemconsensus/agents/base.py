"""Base Agent class for ChemConsensus — multi-provider LLM support."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from rich.console import Console
import asyncio
import os
import re
import httpx
from json_repair import repair_json
try:
    from openai import AsyncOpenAI, APIConnectionError, APITimeoutError, RateLimitError
    OPENAI_AVAILABLE = True
except ImportError:
    AsyncOpenAI = None  # type: ignore[assignment,misc]
    APIConnectionError = Exception  # type: ignore[assignment,misc]
    APITimeoutError = Exception  # type: ignore[assignment,misc]
    RateLimitError = Exception  # type: ignore[assignment,misc]
    OPENAI_AVAILABLE = False
try:
    import anthropic
except ImportError:
    anthropic = None
try:
    from google import genai
    from google.genai import types
    from google.genai.errors import APIError
except ImportError:
    genai = None

from pathlib import Path
from jinja2 import Template
from chemconsensus.config import Config, LLMProvider, AgentConfig
from chemconsensus.models.schemas import RiskLevel, SafetyTier, EnvironmentContext
from chemconsensus.errors import (
    ChemConsensusError, 
    LLMProviderError, 
    failure_registry, 
    FailureEvent
)


console = Console()
logger = logging.getLogger(__name__)

# Note: Retry settings are now managed via Config.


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
        capabilities (list[str]): List of specialized domains this agent handles.
    """

    def __init__(self, config: Config, name: str = "Agent", agent_key: str | None = None, capabilities: list[str] | None = None):
        self.config = config
        self.name = name
        self.agent_key = agent_key or re.sub(r'[^\w\s]', '', name).strip().lower().replace(" ", "_")
        self.capabilities = capabilities or []
        self._client: Any = None
        # Token tracking
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_tokens: int = 0
        self.api_calls: int = 0
        
        # Load physics engine configuration from Config (Robust Fallback)
        raw_physics = getattr(config, 'physics_engine', {})
        # Robustly handle MagicMock or string-based physics_engine configurations
        is_mock = "Mock" in str(type(raw_physics))
        
        if not raw_physics or isinstance(raw_physics, (str, bytes, os.PathLike)) or is_mock:
            try:
                from chemconsensus.tools.physics_manager import PhysicsManager
                self.physics_config = PhysicsManager().config
                # If it's a dict or a mock that contains dict data, try to merge it
                # In tests, a MagicMock(spec=Config).physics_engine might be a dict if assigned directly
                merged_data = None
                if isinstance(raw_physics, dict):
                    merged_data = raw_physics
                elif is_mock:
                    # Try to see if the mock has items (dict-like) or just a value
                    try:
                        if hasattr(raw_physics, 'items') or (hasattr(raw_physics, '__dict__') and raw_physics.__dict__):
                            merged_data = raw_physics
                    except Exception as probe_exc:
                        logger.debug("Physics config mock probe failed (expected in tests): %s", probe_exc)

                if merged_data:
                    self.physics_config.update(merged_data)
            except Exception as cfg_exc:
                logger.debug("PhysicsManager init failed, using empty config: %s", cfg_exc)
                self.physics_config = {}
        else:
            self.physics_config = raw_physics
        
        # Ensure path-related configs are strings (Fix for test_chaos_reliability)
        # We don't have a list of all path configs here, but we can ensure output_dir-like 
        # parameters in sub-classes are stringified. BaseAgent itself doesn't call os.makedirs(self.physics_config[...])
        # but we can add a helper for sub-classes.
        
        # Scientific Anchors (Mechanistic + Experimental)
        self.simulation_trajectory: list[dict[str, Any]] | None = None
        self.experimental_priors: dict[str, Any] | None = None

    async def _query_safety_guidelines(
        self,
        query: str,
        n_results: int = 3,
        source_filter: str | None = None,
    ) -> list[str]:
        """Query the safety_guidelines RAG collection (async-safe).

        This is a convenience wrapper around ``query_safety_guidelines`` that
        runs the blocking ChromaDB call in a thread-pool so it can be awaited
        from any agent's ``arun``.  Returns an empty list on import error or
        query failure so callers never need to guard against exceptions.
        """
        try:
            from chemconsensus.tools.rag import query_safety_guidelines
            return await asyncio.to_thread(
                query_safety_guidelines, query, n_results, source_filter,
            )
        except Exception as exc:
            self.log(f"safety_guidelines query failed: {exc}")
            return []

    async def health_check(self) -> dict[str, Any]:
        """Return agent readiness status. Override in subclasses for custom checks.

        Returns:
            dict with at minimum ``{"status": "ok"|"degraded"|"unavailable", "agent": <key>}``.
        """
        return {"status": "ok", "agent": self.agent_key, "name": self.name}

    def log(self, message: str, style: str = "bold", event_type: str | None = None, payload: dict[str, Any] | None = None) -> None:
        """Log a message with the agent's name."""
        from rich.text import Text
        log_text = Text()
        log_text.append(f"{self.name} ", style=style)
        log_text.append(message)
        console.print(log_text)
        if event_type and hasattr(self, '_status_callback') and self._status_callback:
            try:
                self._status_callback({"type": event_type, "message": message, "agent": self.name, "payload": payload or {}})
            except (TypeError, AttributeError):
                self._status_callback(message) # Fallback to string if callback is old-style

    def _to_str(self, val: Any) -> str:
        """Robustly convert a value to a string, handling MagicMock and PathLike objects."""
        from chemconsensus.utils import to_str
        return to_str(val)

    def _get_agent_config(self) -> Any:
        """Resolve specific config for this agent instance."""
        return self.config.agent_overrides.get(self.agent_key, AgentConfig())

    def _get_async_openai_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Get or create an Async OpenAI-compatible client."""
        target_url = self._to_str(base_url or self.config.base_url)
        target_key = self._to_str(api_key or self.config.api_key)

        kwargs: dict[str, Any] = {"timeout": 60.0}
        
        if target_key:
            kwargs["api_key"] = target_key
        if target_url:
            kwargs["base_url"] = target_url

        if AsyncOpenAI is None:
            raise AgentError("openai SDK not installed. Please `pip install chemconsensus[llm]`.")
            
        return AsyncOpenAI(**kwargs)

    def _format_priors(
        self,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None
    ) -> str:
        """Format scientific priors into a markdown block for prompts."""
        context_parts = []
        if simulation_trajectory:
            context_parts.append("\n### Mechanistic Priors (Physics Simulation Results)")
            for i, step in enumerate(simulation_trajectory):
                temp = step.get("temperature_c", "N/A")
                q_gen = step.get("q_gen_w", step.get("q_gen_W", "N/A"))
                context_parts.append(f"- Step {i+1}: Max Temp: {temp}°C, Heat Gen: {q_gen}W")
        
        if experimental_priors:
            context_parts.append("\n### Experimental Priors (Literature Mining)")
            params = experimental_priors.get("priors") or experimental_priors.get("extracted_parameters", {})
            for key, val in params.items():
                context_parts.append(f"- {key.replace('_', ' ').title()}: {val}")
            
            if "fidelity" in experimental_priors:
                context_parts.append(f"\n*Evidence Fidelity: {experimental_priors['fidelity']}*")

        if context_parts:
            context_parts.append("\nUse these physical and experimental values to anchor your safety critique.")
            return "\n".join(context_parts)
        return ""

    def _get_async_anthropic_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Get or create an Async Anthropic client."""
        if anthropic is None:
            raise AgentError("anthropic SDK not installed. Please `pip install chemconsensus[llm]`.")
            
        target_url = self._to_str(base_url or getattr(self.config, 'anthropic_base_url', self.config.base_url))
        target_key = self._to_str(api_key or self.config.api_key)
        
        kwargs: dict[str, Any] = {"timeout": 60.0}
        if target_key:
            kwargs["api_key"] = target_key
        if target_url:
            kwargs["base_url"] = target_url
            
        return anthropic.AsyncAnthropic(**kwargs)

    async def acall_llm(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        provider: Any | None = None,
        temperature: float | None = None,
        max_retries: int | None = None,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        """Unified async LLM call — routes to the correct provider with agent overrides."""
        # --- Priors Injection (Auto-pick from kwargs or self) ---
        sim_traj = simulation_trajectory or kwargs.get("simulation_trajectory") or self.simulation_trajectory
        exp_pri = experimental_priors or kwargs.get("experimental_priors") or self.experimental_priors
        
        priors_context = self._format_priors(sim_traj, exp_pri)
        if priors_context:
            system_prompt = f"{system_prompt}\n\n{priors_context}"

        override = self._get_agent_config()
        
        target_provider = provider or override.provider or self.config.provider
        target_model = model or override.model
        
        if not target_model:
            # Prefer safety_model (the shared default for committee agents),
            # then fall back to provider-specific models only as last resort.
            target_model = (
                self.config.safety_model
                or (self.config.arbiter_model if target_provider == LLMProvider.ANTHROPIC else self.config.planner_model)
            )

        target_temp = temperature if temperature is not None else (override.temperature or 0.7)
        target_url = override.base_url or self.config.base_url
        target_key = override.api_key or self.config.api_key

        try:
            import litellm
            from chemconsensus.telemetry import get_tracer
            
            tracer = get_tracer("chemconsensus.agent")
            
            if target_provider == LLMProvider.ANTHROPIC:
                litellm_model = f"anthropic/{target_model}"
            elif target_provider == LLMProvider.HUGGINGFACE:
                litellm_model = f"huggingface/{target_model}"
            else:
                litellm_model = target_model
                
            # AICodeMirror proxy only supports Claude family — fallbacks must stay Claude
            fallbacks = [
                "anthropic/claude-sonnet-4-6",
                "anthropic/claude-haiku-4-5-20251001",
            ]
            if litellm_model in fallbacks:
                fallbacks.remove(litellm_model)

            with tracer.start_as_current_span(f"acall_llm.{self.agent_key}") as span:
                span.set_attribute("target_model", litellm_model)
                self.log(f"Calling {litellm_model} via LiteLLM Gateway (HA fallbacks)...")
                
                litellm.telemetry = False 
                
                response = await litellm.acompletion(
                    model=litellm_model,
                    fallbacks=fallbacks,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message}
                    ],
                    temperature=target_temp,
                    api_key=target_key,
                    base_url=target_url if target_url else None,
                    # litellm handles tenacity/retries internally if fallback fails
                    num_retries=max_retries if max_retries is not None else self.config.llm_max_retries,
                    timeout=60.0
                )
                
                result = response.choices[0].message.content or ""
                
                if hasattr(response, 'usage') and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    span.set_attribute("tokens.prompt", pt)
                    span.set_attribute("tokens.completion", ct)
                    self.log(f"Response via LiteLLM ({len(result)} chars). Tokens: {pt} prompt, {ct} completion.")
                else:
                    self.api_calls += 1
                    self.log(f"Response via LiteLLM ({len(result)} chars).")
                
                return result

        except ImportError:
            self.log("[AUDIT] LiteLLM gateway not fully initialized. Falling back to native isolated SDKs.", style="yellow")
            # Proceed with existing _acall_* logic...
        except Exception as exc:
            failure_registry.record(FailureEvent(
                module="agent", function="acall_llm",
                error_type=type(exc).__name__,
                message=str(exc),
                fallback_used=" SDK-native (if retryable) or None"
            ))
            # If it's a fatal LiteLLM error, we might still want to try native SDKs as last-last resort 
            # or just raise if it already exhausted LiteLLM fallbacks.
            pass

        if target_provider == LLMProvider.ANTHROPIC:
            return await self._acall_anthropic_instance(
                system_prompt, user_message,
                model=target_model,
                temperature=target_temp,
                api_key=target_key,
                base_url=target_url,
                max_retries=max_retries if max_retries is not None else self.config.llm_max_retries,
            )

        if target_provider == LLMProvider.HUGGINGFACE:
            return await self._acall_huggingface_instance(
                system_prompt, user_message,
                model=target_model,
                temperature=target_temp,
                base_url=target_url,
                api_key=target_key,
            )

        return await self._acall_openai_instance(
            system_prompt, user_message,
            model=target_model,
            temperature=target_temp,
            provider=target_provider,
            base_url=target_url,
            api_key=target_key,
            max_retries=max_retries if max_retries is not None else self.config.llm_max_retries,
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
        max_retries: int,
    ) -> str:
        """Call any OpenAI-compatible API async with specific instance settings."""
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
                if not response.choices:
                    finish_reason = "no_choices"
                    raise AgentError(
                        f"LLM returned empty choices (finish_reason={finish_reason!r}) — "
                        "request may have been refused by the model or proxy"
                    )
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
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                failure_registry.record(FailureEvent(
                    module="agent", function="_acall_openai_instance",
                    error_type=type(exc).__name__,
                    message=str(exc),
                    fallback_used="None (Fatal)"
                ))
                raise LLMProviderError(f"{provider.value} API call failed: {exc}") from exc

        raise LLMProviderError(f"API call failed after {max_retries + 1} attempts. Last error: {last_error}")

    async def _acall_anthropic_instance(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        api_key: str,
        base_url: str = "",
        max_tokens: int = 4096,
        max_retries: int = 3,
    ) -> str:
        """Call Anthropic Claude API async with specific instance settings."""
        client = self._get_async_anthropic_client(base_url=base_url, api_key=api_key)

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
                if not response.content:
                    stop_reason = getattr(response, 'stop_reason', 'unknown')
                    raise AgentError(
                        f"LLM returned empty content (stop_reason={stop_reason!r}) — "
                        "request may have been refused by the model or proxy"
                    )
                result = response.content[0].text or ""

                if hasattr(response, 'usage') and response.usage:
                    pt = response.usage.input_tokens or 0
                    ct = response.usage.output_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.log(f"Response received ({len(result)} chars). Tokens: {pt} prompt, {ct} completion.")
                else:
                    self.api_calls += 1
                    self.log(f"Response received ({len(result)} chars).")
                return result
            except Exception as exc:
                # AgentError is already a descriptive permanent failure — never retry
                if isinstance(exc, AgentError):
                    raise

                if anthropic and isinstance(exc, (anthropic.APIConnectionError, anthropic.RateLimitError)):
                    last_error = exc
                    if attempt < max_retries:
                        wait = self.config.llm_retry_backoff * (2 ** attempt)
                        self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                        await asyncio.sleep(wait)
                        continue

                # If not a recognized transient error or no more retries
                if attempt >= max_retries:
                    raise AgentError(f"Anthropic API call failed after {max_retries + 1} attempts: {exc}") from exc

                # Check for other transient errors (generic)
                last_error = exc
                wait = self.config.llm_retry_backoff * (2 ** attempt)
                await asyncio.sleep(wait)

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
        s_model = self._to_str(model)
        s_base = self._to_str(base_url)
        url = f"{s_base}/{s_model}"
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

    async def acall_openai(self, system_prompt: str, user_message: str, **kwargs) -> str:
        return await self.acall_llm(system_prompt, user_message, **kwargs)

    async def acall_anthropic(self, system_prompt: str, user_message: str, **kwargs) -> str:
        return await self.acall_llm(system_prompt, user_message, **kwargs)

    @staticmethod
    def parse_json_response(text: str) -> dict[str, Any]:
        """Extract and parse JSON from an LLM response."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            first_newline = cleaned.find("\n")
            if first_newline != -1:
                last_fence = cleaned.rfind("```")
                if last_fence > first_newline:
                    cleaned = cleaned[first_newline + 1 : last_fence].strip()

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
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        try:
            repaired = repair_json(cleaned, return_objects=True)
            if isinstance(repaired, dict):
                return repaired
        except Exception as repair_exc:
            logger.debug("repair_json(cleaned) failed, trying full text: %s", repair_exc)

        try:
            repaired = repair_json(text.strip(), return_objects=True)
            if isinstance(repaired, dict):
                return repaired
        except Exception as repair_exc:
            logger.debug("repair_json(text) failed, all JSON parse attempts exhausted: %s", repair_exc)

        raise AgentError(f"Failed to parse JSON from LLM response. Text: {text[:500]}")

    async def acall_multimodal_llm(
        self,
        system_prompt: str,
        user_message: str,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        model: str | None = None,
        provider: LLMProvider | None = None,
        temperature: float = 0.0,
        max_retries: int | None = None,
        sif: float = 0.5,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None,
    ) -> str:
        """Unified async multimodal LLM call."""
        # --- Priors Injection ---
        priors_context = self._format_priors(simulation_trajectory, experimental_priors)
        if priors_context:
            system_prompt = f"{system_prompt}\n\n{priors_context}"

        target_provider = provider or self.config.provider
        target_model = model or getattr(self.config, "vision_model", None)
        target_retries = max_retries if max_retries is not None else self.config.llm_max_retries

        if target_provider == LLMProvider.GOOGLE and (video_path or audio_path):
            return await self._acall_google_multimodal(
                system_prompt, user_message, video_path, audio_path, target_model, temperature, target_retries
            )
        return await self._acall_openai_multimodal(
            system_prompt, user_message, frames_b64 or [], target_model, temperature, target_retries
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
        client = self._get_async_openai_client()
        content_array: list[Any] = [{"type": "text", "text": user_message}]
        for idx, b64_img in enumerate(frames_b64, start=1):
            content_array.append({"type": "text", "text": f"--- Frame {idx} ---"})
            content_array.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_img}"}})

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
                if not response.choices:
                    raise AgentError("Vision model returned empty choices — request may have been refused")
                result = response.choices[0].message.content or ""
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self.log(f"Transient Vision error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else: break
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
        if genai is None:
            raise AgentError("google-genai SDK not installed. Please `pip install chemconsensus[llm]`.")
        api_key = getattr(self.config, "google_api_key", self.config.api_key)
        client = genai.Client(api_key=api_key)

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                contents = []
                for f_path in [video_path, audio_path]:
                    if f_path and os.path.exists(f_path):
                        self.log(f"Uploading {os.path.basename(f_path)} for multimodal processing...")
                        uploaded_file = client.files.upload(file=f_path)
                        while uploaded_file.state.name == "PROCESSING":
                            self.log(f"File {os.path.basename(f_path)} is being processed by Gemini...", style="dim")
                            await asyncio.sleep(2)
                            uploaded_file = client.files.get(name=uploaded_file.name)
                        contents.append(uploaded_file)
                contents.append(f"{system_prompt}\n\n{user_message}")
                response = client.models.generate_content(
                    model=model, contents=contents,
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=temperature)
                )
                return response.text or "{}"
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self.log(f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})")
                    await asyncio.sleep(wait)
                else: break
        raise AgentError(f"API call failed: {last_error}")

    def render_prompt(self, template_str: str, context: dict[str, Any]) -> str:
        return Template(template_str).render(context)

    def select_prompt_mode(self, environment: EnvironmentContext | None = None) -> str:
        if not environment: return "full"
        if environment.safety_tier == SafetyTier.ACADEMIC: return "lite"
        if environment.is_master_researcher and environment.safety_tier != SafetyTier.RESEARCH: return "lite"
        return "full"

    def get_capabilities(self) -> list[str]: 
        """Return the domains/capabilities of this agent."""
        return self.capabilities

    @abstractmethod
    async def arun(self, *args: Any, **kwargs: Any) -> Any: ...
