"""Unified async LLM client for ChemTriage agents.

Extracted from base.py to reduce module size (Phase 2B refactor).
Supports OpenAI-compatible, Anthropic, HuggingFace, and Google Gemini providers,
with LiteLLM high-availability gateway as the primary path and native SDKs as fallback.
Refactored to a pluggable adapter architecture.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from chemtriage.config import Config, LLMProvider
from chemtriage.errors import failure_registry, FailureEvent
from chemtriage.telemetry.cost_tracker import BudgetExceededError, get_global_tracker
from chemtriage.agents.prompt_cache import PromptCacheManager
from chemtriage.agents.adapters import (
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
    """Handles all outbound LLM API calls for a ChemTriage agent.

    The primary path uses LiteLLM as a HA gateway with Claude-family fallbacks.
    Native SDK adapters are used when LiteLLM is not installed or the gateway call fails.
    """

    def __init__(
        self,
        config: Config,
        log_fn: Callable[..., None] | None = None,
        agent_key: "str | Callable[[], str]" = "unknown",
    ):
        self.config = config
        self._agent_key = agent_key
        # One record per outbound call, so an experiment can show which model
        # actually answered for each role rather than which one was requested.
        self.call_records: list[dict[str, Any]] = []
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
        max_tokens: int | None = None,
    ) -> str:
        """Route a single LLM call through the LiteLLM HA gateway with Adapter fallback."""
        # A frozen benchmark condition must measure the model it declares. Under
        # strict binding the HA fallbacks are removed and a substituted model is
        # an error rather than a silent degradation. Normal runs keep the HA
        # behaviour untouched.
        # `is True` rather than truthiness: a mock or proxy config must not be
        # able to switch this on by accident, and a binding gate should only
        # engage when something set it deliberately.
        strict_binding = getattr(self.config, "strict_model_binding", False) is True
        started = time.perf_counter()
        gateway_error: Exception | None = None
        try:
            import litellm
            from chemtriage.telemetry import get_tracer

            tracer = get_tracer("chemtriage.agent")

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
            if strict_binding:
                fallbacks = []

            with tracer.start_as_current_span("llm_client.acall") as span:
                span.set_attribute("target_model", litellm_model)
                self._log(f"Calling {litellm_model} via LiteLLM Gateway (HA fallbacks)...")

                litellm.telemetry = False

                # P2-C: Build cache-optimized messages
                messages, cache_kwargs = self._cache_manager.build_cached_messages(
                    system_prompt, user_message, provider,
                )

                # Only send top_p when it asks for something. Sending the neutral
                # 1.0 changes no output, but some model families reject the
                # parameter outright — the GPT-5.6 family returns
                # UnsupportedParamsError — which would fail every call. An
                # explicitly non-neutral value is still sent, so an unsupported
                # request surfaces as an error rather than being dropped.
                sampling_kwargs: dict[str, Any] = {}
                if top_p is not None and top_p != 1.0:
                    sampling_kwargs["top_p"] = top_p
                if max_tokens is not None:
                    sampling_kwargs["max_tokens"] = max_tokens

                response = await litellm.acompletion(
                    model=litellm_model,
                    fallbacks=fallbacks,
                    messages=messages,
                    temperature=temperature,
                    api_key=api_key,
                    base_url=base_url if base_url else None,
                    num_retries=max_retries,
                    timeout=request_timeout,
                    **sampling_kwargs,
                    **cache_kwargs,
                )

                result = response.choices[0].message.content or ""
                finish_reason = str(
                    getattr(response.choices[0], "finish_reason", "") or ""
                ).casefold()
                if finish_reason == "error":
                    raise RuntimeError(
                        "Provider returned finish_reason=error with empty content"
                    )
                
                # Update usage metrics
                pt = response.usage.prompt_tokens if hasattr(response, "usage") else 0
                ct = response.usage.completion_tokens if hasattr(response, "usage") else 0
                
                cost = 0.0
                try:
                    cost = litellm.completion_cost(completion_response=response)
                except Exception:
                    pass

                self._update_usage(litellm_model, pt, ct, cost)
                record = self._record_call(
                    requested_model=litellm_model,
                    actual_model=getattr(response, "model", None),
                    provider=provider,
                    route="litellm",
                    elapsed_s=time.perf_counter() - started,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    cost_usd=cost,
                )
                if strict_binding and record["model_matches_request"] is False:
                    raise LLMClientError(
                        f"Model binding violated for role '{self.agent_key}': "
                        f"requested {record['requested_model']!r}, "
                        f"answered by {record['actual_model']!r}."
                    )
                self._log(f"Response via LiteLLM ({len(result)} chars). Tokens: {pt}p/{ct}c. Cost: ${cost:.5f}")

                return result

        except BudgetExceededError:
            # The wall is a deliberate stop, not a transient gateway fault.
            # `check_budget` runs inside `_update_usage` after a successful
            # response, so letting it reach the generic handler below made the
            # client answer a spending limit by paying for a second call
            # through the native adapter.
            raise
        except LLMClientError:
            # A strict-binding violation is the answer, not something to retry
            # around: falling through to an adapter would hide the substitution.
            raise
        except (ImportError, Exception) as exc:
            gateway_error = exc
            self._record_call(
                requested_model=model,
                actual_model=None,
                provider=provider,
                route="litellm",
                elapsed_s=time.perf_counter() - started,
                error=f"{type(exc).__name__}: {exc}",
            )
            refusal = str(exc).casefold()
            if "bio_policy" in refusal or "flagged for possible biological risk" in refusal:
                # This provider decision was observed in the committee study.
                # Sending the same request through a second client repeats it.
                raise LLMClientError(f"Provider refusal; no native retry: {exc}") from exc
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

        # The gateway route strips a `provider/` prefix before it reaches the
        # endpoint; the adapter sends the name verbatim. So the same id that
        # LiteLLM turns into `gpt-5.6-sol` arrives at a Codex-style proxy as
        # `openai/gpt-5.6-sol`, which answers 400 `unknown provider for model`.
        # The profiles name their roles `openai/gpt-5.6-*` because OpenRouter
        # requires that form, and this file already knows the two spellings are
        # one model (`lookup_price` indexes both). The effect was that the
        # fallback could only ever fail on these models: any gateway blip took
        # the sample down instead of being caught, which is what the top_p
        # comment below the adapter call warns about for a different parameter.
        # Names are not rewritten up front -- OpenRouter needs the prefix -- so
        # the bare form is tried only after the endpoint says it does not know
        # the prefixed one.
        async def _adapter_call(name: str):
            return await adapter.acall(
                system_prompt=system_prompt,
                user_message=user_message,
                model=name,
                temperature=temperature,
                top_p=top_p if (top_p is not None and top_p != 1.0) else None,
                api_key=api_key,
                base_url=base_url,
                max_retries=max_retries,
                request_timeout=request_timeout,
                max_tokens=max_tokens,
            )

        self._log(f"Calling {model} via native {provider.value} adapter...")
        try:
            try:
                resp_data = await _adapter_call(model)
            except Exception as first:
                bare = model.rsplit("/", 1)[-1]
                text = str(first).lower()
                unknown_model = ("unknown provider for model" in text
                                 or "model_not_found" in text)
                if not (unknown_model and bare != model):
                    raise
                self._log(f"[AUDIT] endpoint does not know {model!r}; "
                          f"retrying as {bare!r}.", style="yellow")
                self._record_call(
                    requested_model=model,
                    actual_model=None,
                    provider=provider,
                    route="adapter-native",
                    elapsed_s=time.perf_counter() - started,
                    error=f"{type(first).__name__}: {first}",
                )
                resp_data = await _adapter_call(bare)
                model = bare
        except Exception as exc:
            # The last thing that happens before a sample dies. Without a record
            # here the run shows a failure with no failing call attached to it:
            # money spent, nothing to point at.
            self._record_call(
                requested_model=model,
                actual_model=None,
                provider=provider,
                route="adapter-native",
                elapsed_s=time.perf_counter() - started,
                error=f"{type(exc).__name__}: {exc}",
            )
            if gateway_error is not None:
                raise LLMClientError(
                    "LiteLLM gateway failed before native fallback: "
                    f"{type(gateway_error).__name__}: {gateway_error}; "
                    "native fallback then failed: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            raise

        self._update_usage(model, resp_data["prompt_tokens"], resp_data["completion_tokens"], resp_data["cost_usd"])
        self._record_call(
            requested_model=model,
            # Adapters do not report a model, so this stays unverified rather
            # than being credited as a match.
            actual_model=resp_data.get("model"),
            provider=provider,
            route="adapter-native",
            elapsed_s=time.perf_counter() - started,
            prompt_tokens=resp_data["prompt_tokens"],
            completion_tokens=resp_data["completion_tokens"],
            cost_usd=resp_data["cost_usd"],
        )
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

    @property
    def agent_key(self) -> str:
        """The owner's current role, resolved late when a callable was given."""
        return self._agent_key() if callable(self._agent_key) else str(self._agent_key)

    @agent_key.setter
    def agent_key(self, value: "str | Callable[[], str]") -> None:
        self._agent_key = value

    @staticmethod
    def _bare_model_name(name: Any) -> str:
        """Drop any ``provider/`` prefix so requested and actual names compare."""
        text = str(name or "").strip().lower()
        return text.rsplit("/", 1)[-1]

    def _record_call(
        self,
        *,
        requested_model: str,
        actual_model: Any,
        provider: LLMProvider,
        route: str,
        elapsed_s: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_usd: float = 0.0,
        error: str | None = None,
    ) -> dict[str, Any]:
        requested_bare = self._bare_model_name(requested_model)
        actual_bare = self._bare_model_name(actual_model)
        record = {
            "agent_key": self.agent_key,
            "requested_model": requested_model,
            # None means the gateway did not report a model, so the binding is
            # unverified rather than confirmed matching.
            "actual_model": str(actual_model) if actual_model else None,
            "model_matches_request": actual_bare == requested_bare if actual_bare else None,
            "provider": getattr(provider, "value", str(provider)),
            "route": route,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "cost_usd": cost_usd,
            "elapsed_s": round(elapsed_s, 4),
            "error": error,
        }
        self.call_records.append(record)
        return record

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
