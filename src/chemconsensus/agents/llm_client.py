"""Unified async LLM client for ChemConsensus agents.

Extracted from base.py to reduce module size (Phase 2B refactor).
Supports OpenAI-compatible, Anthropic, HuggingFace, and Google Gemini providers,
with LiteLLM high-availability gateway as the primary path and native SDKs as fallback.
Refactored to a pluggable adapter architecture.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from chemconsensus.config import Config, LLMProvider
from chemconsensus.errors import failure_registry, FailureEvent
from chemconsensus.telemetry.cost_tracker import BudgetExceededError, get_global_tracker
from chemconsensus.agents.prompt_cache import PromptCacheManager
from chemconsensus.agents.adapters import (
    OpenAIAdapter,
    AnthropicAdapter,
    GoogleAdapter,
    HuggingFaceAdapter,
    BaseLLMAdapter
)

logger = logging.getLogger(__name__)


class LLMClientError(Exception):
    """Raised on non-recoverable LLM call failures."""


class LLMClient:
    """Handles all outbound LLM API calls for a ChemConsensus agent.

    The primary path uses LiteLLM as a HA gateway with Claude-family fallbacks.
    Native SDK adapters are used when LiteLLM is not installed or the gateway call fails.
    """

    def __init__(self, config: Config, log_fn: Callable[..., None] | None = None):
        self.config = config
        self.cost_tracker = get_global_tracker(config)
        # Allow callers to inject their agent's log method for unified logging
        self._log: Callable[..., None] = log_fn or (lambda msg, **_: logger.info(msg))

        # P2-C: Prompt caching for API-level cost reduction
        self._cache_manager = PromptCacheManager(config)

        # Token counters
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_tokens: int = 0
        self.api_calls: int = 0

        # Initialize adapters
        self.adapters: dict[LLMProvider, BaseLLMAdapter] = {
            LLMProvider.OPENAI: OpenAIAdapter(config),
            LLMProvider.ANTHROPIC: AnthropicAdapter(config),
            LLMProvider.OPENAI_COMPATIBLE: OpenAIAdapter(config),
            LLMProvider.BAILIAN: OpenAIAdapter(config),
            LLMProvider.DEEPSEEK: OpenAIAdapter(config),
            LLMProvider.ZHIPU: OpenAIAdapter(config),
            LLMProvider.OLLAMA: OpenAIAdapter(config),
            LLMProvider.XAI: OpenAIAdapter(config),
            LLMProvider.GOOGLE: GoogleAdapter(config),
            LLMProvider.HUGGINGFACE: HuggingFaceAdapter(config),
        }

    # --------------------------------------------------------------- text calls

    async def acall(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        provider: LLMProvider,
        temperature: float,
        top_p: float | None = None,
        max_retries: int = 0,
        base_url: str | None = None,
        api_key: str | None = None,
        request_timeout: float = 60.0,
    ) -> str:
        """Route a single LLM call through the LiteLLM HA gateway with Adapter fallback."""
        try:
            import litellm
            from chemconsensus.telemetry import get_tracer

            tracer = get_tracer("chemconsensus.agent")

            # Map provider to LiteLLM prefix
            if provider == LLMProvider.ANTHROPIC:
                litellm_model = f"anthropic/{model}"
            elif provider == LLMProvider.HUGGINGFACE:
                litellm_model = f"huggingface/{model}"
            elif provider == LLMProvider.XAI:
                litellm_model = f"xai/{model}"
            elif provider in {LLMProvider.OPENAI_COMPATIBLE, LLMProvider.BAILIAN}:
                litellm_model = model if model.startswith("openai/") else f"openai/{model}"
            else:
                litellm_model = model

            # HA fallbacks (Defaulting to Claude family as per proxy requirements)
            fallbacks = [
                "anthropic/claude-sonnet-4-6",
                "anthropic/claude-haiku-4-5-20251001",
            ]
            if litellm_model in fallbacks:
                fallbacks.remove(litellm_model)

            with tracer.start_as_current_span("llm_client.acall") as span:
                span.set_attribute("target_model", litellm_model)
                self._log(f"Calling {litellm_model} via LiteLLM Gateway (HA fallbacks)...")

                litellm.telemetry = False

                # P2-C: Build cache-optimized messages
                messages, cache_kwargs = self._cache_manager.build_cached_messages(
                    system_prompt, user_message, provider,
                )

                response = await litellm.acompletion(
                    model=litellm_model,
                    fallbacks=fallbacks,
                    messages=messages,
                    temperature=temperature,
                    top_p=top_p if top_p is not None else 1.0,
                    api_key=api_key,
                    base_url=base_url if base_url else None,
                    num_retries=max_retries,
                    timeout=request_timeout,
                    **cache_kwargs,
                )

                result = response.choices[0].message.content or ""
                
                # Update usage metrics
                pt = response.usage.prompt_tokens if hasattr(response, "usage") else 0
                ct = response.usage.completion_tokens if hasattr(response, "usage") else 0
                
                cost = 0.0
                try:
                    cost = litellm.completion_cost(completion_response=response)
                except Exception:
                    pass

                self._update_usage(litellm_model, pt, ct, cost)
                self._log(f"Response via LiteLLM ({len(result)} chars). Tokens: {pt}p/{ct}c. Cost: ${cost:.5f}")

                return result

        except BudgetExceededError:
            # The wall is a deliberate stop, not a transient gateway fault.
            # `check_budget` runs inside `_update_usage` after a successful
            # response, so letting it reach the generic handler below made the
            # client answer a spending limit by paying for a second call
            # through the native adapter.
            raise
        except (ImportError, Exception) as exc:
            if isinstance(exc, ImportError):
                self._log("[AUDIT] LiteLLM gateway not fully initialized. Falling back to native adapters.", style="yellow")
            else:
                self._log(f"[AUDIT] LiteLLM call failed: {exc}. Falling back to native adapters.", style="yellow")
                failure_registry.record(FailureEvent(
                    module="llm_client", function="acall",
                    error_type=type(exc).__name__,
                    message=str(exc),
                    fallback_used="Adapter-native",
                ))

        # Adapter-native fallback
        adapter = self.adapters.get(provider)
        if not adapter:
            raise LLMClientError(f"No adapter registered for provider: {provider}")

        self._log(f"Calling {model} via native {provider.value} adapter...")
        resp_data = await adapter.acall(
            system_prompt=system_prompt,
            user_message=user_message,
            model=model,
            temperature=temperature,
            top_p=top_p,
            api_key=api_key,
            base_url=base_url,
            max_retries=max_retries,
            request_timeout=request_timeout,
        )

        self._update_usage(model, resp_data["prompt_tokens"], resp_data["completion_tokens"], resp_data["cost_usd"])
        self._log(f"Response via Adapter ({len(resp_data['content'])} chars).")
        
        return resp_data["content"]

    # ----------------------------------------------------------- multimodal calls

    async def acall_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        provider: LLMProvider,
        model: str,
        temperature: float,
        top_p: float | None = None,
        max_retries: int = 0,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> str:
        """Route a multimodal call to the appropriate adapter."""
        adapter = self.adapters.get(provider)
        if not adapter:
            raise LLMClientError(f"No adapter registered for provider: {provider}")

        self._log(f"Calling Vision/Multimodal model {model} via {provider.value} adapter...")
        resp_data = await adapter.acall_multimodal(
            system_prompt=system_prompt,
            user_message=user_message,
            model=model,
            temperature=temperature,
            top_p=top_p,
            api_key=api_key,
            max_retries=max_retries,
            frames_b64=frames_b64,
            video_path=video_path,
            audio_path=audio_path,
            **kwargs
        )

        self._update_usage(model, resp_data["prompt_tokens"], resp_data["completion_tokens"], resp_data["cost_usd"])
        return resp_data["content"]

    # ------------------------------------------------------------------ internal

    def _update_usage(self, model: str, pt: int, ct: int, cost: float = 0.0) -> None:
        """Update token counters and cost tracker."""
        self.total_prompt_tokens += pt
        self.total_completion_tokens += ct
        self.total_tokens += pt + ct
        self.api_calls += 1
        
        self.cost_tracker.add_usage(
            model=model,
            cost_usd=cost,
            input_tokens=pt,
            output_tokens=ct
        )
        self.cost_tracker.check_budget()

    def _get_async_openai_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Backward compatibility for OpenAI client retrieval."""
        adapter = self.adapters[LLMProvider.OPENAI]
        if isinstance(adapter, OpenAIAdapter):
            return adapter._get_client(api_key, base_url)
        raise LLMClientError("OpenAI adapter not found")

    def _get_async_anthropic_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Backward compatibility for Anthropic client retrieval."""
        adapter = self.adapters[LLMProvider.ANTHROPIC]
        if isinstance(adapter, AnthropicAdapter):
            return adapter._get_client(api_key, base_url)
        raise LLMClientError("Anthropic adapter not found")
