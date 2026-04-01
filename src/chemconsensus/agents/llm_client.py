"""Unified async LLM client for ChemConsensus agents.

Extracted from base.py to reduce module size (Phase 2B refactor).
Supports OpenAI-compatible, Anthropic, HuggingFace, and Google Gemini providers,
with LiteLLM high-availability gateway as the primary path and native SDKs as fallback.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Callable

import httpx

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
except ImportError:
    genai = None
    types = None

from chemconsensus.config import Config, LLMProvider
from chemconsensus.config import PROVIDER_BASE_URLS
from chemconsensus.errors import failure_registry, FailureEvent
from chemconsensus.telemetry.cost_tracker import get_global_tracker, BudgetExceededError

logger = logging.getLogger(__name__)


class LLMClientError(Exception):
    """Raised on non-recoverable LLM call failures."""


class LLMClient:
    """Handles all outbound LLM API calls for a ChemConsensus agent.

    The primary path uses LiteLLM as a HA gateway with Claude-family fallbacks.
    Native SDK paths (OpenAI-compat, Anthropic, HuggingFace, Google) are used
    when LiteLLM is not installed or the gateway call fails.
    """

    def __init__(self, config: Config, log_fn: Callable[..., None] | None = None):
        self.config = config
        self.cost_tracker = get_global_tracker(config)
        # Allow callers to inject their agent's log method for unified logging
        self._log: Callable[..., None] = log_fn or (lambda msg, **_: logger.info(msg))
        # Token counters
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_tokens: int = 0
        self.api_calls: int = 0

    # ------------------------------------------------------------------ helpers

    def _to_str(self, val: Any) -> str:
        from chemconsensus.utils import to_str
        return to_str(val)

    def _get_async_openai_client(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> Any:
        """Create an async OpenAI-compatible client."""
        target_url = self._to_str(base_url or self.config.base_url)
        target_key = self._to_str(api_key or self.config.api_key)

        kwargs: dict[str, Any] = {"timeout": 60.0}
        if target_key:
            kwargs["api_key"] = target_key
        if target_url:
            kwargs["base_url"] = target_url

        if AsyncOpenAI is None:
            raise LLMClientError(
                "openai SDK not installed. Please `pip install chemconsensus[llm]`."
            )
        return AsyncOpenAI(**kwargs)

    def _get_async_anthropic_client(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> Any:
        """Create an async Anthropic client."""
        if anthropic is None:
            raise LLMClientError(
                "anthropic SDK not installed. Please `pip install chemconsensus[llm]`."
            )
        target_url = self._to_str(
            base_url
            or getattr(self.config, "anthropic_base_url", self.config.base_url)
        )
        target_key = self._to_str(api_key or self.config.api_key)

        kwargs: dict[str, Any] = {"timeout": 60.0}
        if target_key:
            kwargs["api_key"] = target_key
        if target_url:
            kwargs["base_url"] = target_url
        return anthropic.AsyncAnthropic(**kwargs)

    # --------------------------------------------------------------- text calls

    async def acall(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        provider: LLMProvider,
        temperature: float,
        max_retries: int,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """Route a single LLM call through the LiteLLM HA gateway with SDK fallback."""
        try:
            import litellm
            from chemconsensus.telemetry import get_tracer

            tracer = get_tracer("chemconsensus.agent")

            if provider == LLMProvider.ANTHROPIC:
                litellm_model = f"anthropic/{model}"
            elif provider == LLMProvider.HUGGINGFACE:
                litellm_model = f"huggingface/{model}"
            else:
                litellm_model = model

            # AICodeMirror proxy only supports Claude family — fallbacks must stay Claude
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

                response = await litellm.acompletion(
                    model=litellm_model,
                    fallbacks=fallbacks,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    temperature=temperature,
                    api_key=api_key,
                    base_url=base_url if base_url else None,
                    num_retries=max_retries,
                    timeout=60.0,
                )

                result = response.choices[0].message.content or ""
                
                # Intercept exact cost metrics from LiteLLM
                cost = 0.0
                try:
                    cost = litellm.completion_cost(completion_response=response)
                except Exception:
                    pass

                if hasattr(response, "usage") and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    
                    # Extract caching if the backend provided it
                    c_read = 0
                    c_create = 0
                    if getattr(response.usage, "prompt_tokens_details", None):
                        c_read = response.usage.prompt_tokens_details.get("cached_tokens", 0)
                    
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    span.set_attribute("tokens.prompt", pt)
                    span.set_attribute("tokens.completion", ct)
                    
                    # Add usage to persistent enterprise tracker
                    self.cost_tracker.add_usage(
                        model=litellm_model,
                        cost_usd=cost,
                        input_tokens=pt,
                        output_tokens=ct,
                        cache_read_tokens=c_read,
                        cache_creation_tokens=c_create
                    )
                    
                    # Enforce the Budget Wall
                    self.cost_tracker.check_budget()

                    self._log(
                        f"Response via LiteLLM ({len(result)} chars). "
                        f"Tokens: {pt} prompt, {ct} completion. Cost: ${cost:.5f}"
                    )
                else:
                    self.api_calls += 1
                    self._log(f"Response via LiteLLM ({len(result)} chars).")

                return result

        except ImportError:
            self._log(
                "[AUDIT] LiteLLM gateway not fully initialized. "
                "Falling back to native isolated SDKs.",
                style="yellow",
            )
        except Exception as exc:
            failure_registry.record(FailureEvent(
                module="llm_client", function="acall",
                error_type=type(exc).__name__,
                message=str(exc),
                fallback_used="SDK-native (if retryable) or None",
            ))

        # Native SDK fallback
        if provider == LLMProvider.ANTHROPIC:
            return await self._acall_anthropic_instance(
                system_prompt, user_message,
                model=model, temperature=temperature,
                api_key=api_key or "", base_url=base_url or "",
                max_retries=max_retries,
            )
        if provider == LLMProvider.HUGGINGFACE:
            return await self._acall_huggingface_instance(
                system_prompt, user_message,
                model=model, temperature=temperature,
                base_url=base_url or "", api_key=api_key or "",
                max_retries=max_retries,
            )
        return await self._acall_openai_instance(
            system_prompt, user_message,
            model=model, temperature=temperature,
            provider=provider, base_url=base_url or "",
            api_key=api_key or "", max_retries=max_retries,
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
        """Call any OpenAI-compatible API with exponential-backoff retry."""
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
                self._log(f"Calling {model} via {provider.value}...")
                response = await client.chat.completions.create(**kwargs)
                if not response.choices:
                    raise LLMClientError(
                        "LLM returned empty choices — request may have been refused"
                    )
                result = response.choices[0].message.content or ""

                if hasattr(response, "usage") and response.usage:
                    pt = response.usage.prompt_tokens or 0
                    ct = response.usage.completion_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.cost_tracker.add_usage(model=model, cost_usd=0.0, input_tokens=pt, output_tokens=ct)
                    self.cost_tracker.check_budget()
                    self._log(
                        f"Response received ({len(result)} chars). "
                        f"Tokens: {pt} prompt, {ct} completion."
                    )
                else:
                    self.api_calls += 1
                    self.cost_tracker.add_usage(model=model, cost_usd=0.0)
                    self.cost_tracker.check_budget()
                    self._log(f"Response received ({len(result)} chars).")
                return result
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self._log(
                        f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})"
                    )
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                failure_registry.record(FailureEvent(
                    module="llm_client", function="_acall_openai_instance",
                    error_type=type(exc).__name__,
                    message=str(exc),
                    fallback_used="None (Fatal)",
                ))
                raise LLMClientError(f"{provider.value} API call failed: {exc}") from exc

        raise LLMClientError(
            f"API call failed after {max_retries + 1} attempts. Last error: {last_error}"
        )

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
        """Call Anthropic Claude API with exponential-backoff retry."""
        client = self._get_async_anthropic_client(base_url=base_url, api_key=api_key)

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self._log(f"Calling {model} via anthropic...")
                response = await client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_message}],
                    temperature=temperature,
                )
                if not response.content:
                    stop_reason = getattr(response, "stop_reason", "unknown")
                    raise LLMClientError(
                        f"LLM returned empty content (stop_reason={stop_reason!r}) — "
                        "request may have been refused by the model or proxy"
                    )
                result = response.content[0].text or ""

                if hasattr(response, "usage") and response.usage:
                    pt = response.usage.input_tokens or 0
                    ct = response.usage.output_tokens or 0
                    self.total_prompt_tokens += pt
                    self.total_completion_tokens += ct
                    self.total_tokens += pt + ct
                    self.api_calls += 1
                    self.cost_tracker.add_usage(model=model, cost_usd=0.0, input_tokens=pt, output_tokens=ct)
                    self.cost_tracker.check_budget()
                    self._log(
                        f"Response received ({len(result)} chars). "
                        f"Tokens: {pt} prompt, {ct} completion."
                    )
                else:
                    self.api_calls += 1
                    self.cost_tracker.add_usage(model=model, cost_usd=0.0)
                    self.cost_tracker.check_budget()
                    self._log(f"Response received ({len(result)} chars).")
                return result
            except LLMClientError:
                raise
            except Exception as exc:
                if anthropic and isinstance(
                    exc, (anthropic.APIConnectionError, anthropic.RateLimitError)
                ):
                    last_error = exc
                    if attempt < max_retries:
                        wait = self.config.llm_retry_backoff * (2 ** attempt)
                        self._log(
                            f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})"
                        )
                        await asyncio.sleep(wait)
                        continue

                if attempt >= max_retries:
                    raise LLMClientError(
                        f"Anthropic API call failed after {max_retries + 1} attempts: {exc}"
                    ) from exc

                last_error = exc
                wait = self.config.llm_retry_backoff * (2 ** attempt)
                await asyncio.sleep(wait)

        raise LLMClientError(
            f"API call failed after {max_retries + 1} attempts. Last error: {last_error}"
        )

    async def _acall_huggingface_instance(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        api_key: str,
        base_url: str = "",
        max_retries: int = 3,
    ) -> str:
        """Call HuggingFace Inference API with exponential-backoff retry.

        HuggingFace previously had no retry logic; this now matches the
        behaviour of the OpenAI and Anthropic paths.
        """
        s_model = self._to_str(model)
        s_base = self._to_str(
            base_url
            or getattr(self.config, "base_url", "")
            or PROVIDER_BASE_URLS[LLMProvider.HUGGINGFACE]
        )
        url = f"{s_base}/{s_model}"
        headers = {"Authorization": f"Bearer {api_key}"}
        payload = {
            "inputs": (
                f"[INST] <<SYS>>\n{system_prompt}\n<</SYS>>\n\n{user_message} [/INST]"
            ),
            "parameters": {"temperature": temperature, "max_new_tokens": 1024},
        }

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                self._log(f"Calling {model} via huggingface...")
                async with httpx.AsyncClient() as client:
                    resp = await client.post(
                        url, headers=headers, json=payload, timeout=60.0
                    )
                    resp.raise_for_status()
                    data = resp.json()
                if isinstance(data, list) and data:
                    result = data[0].get("generated_text", "")
                else:
                    result = str(data)
                self.api_calls += 1
                self.cost_tracker.add_usage(model=model, cost_usd=0.0)
                self.cost_tracker.check_budget()
                self._log(f"Response received ({len(result)} chars).")
                return result
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self._log(
                        f"Transient HuggingFace error. Retrying in {wait:.1f}s... "
                        f"({type(exc).__name__})"
                    )
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise LLMClientError(f"HuggingFace API call failed: {exc}") from exc

        raise LLMClientError(
            f"HuggingFace call failed after {max_retries + 1} attempts. "
            f"Last error: {last_error}"
        )

    # ----------------------------------------------------------- multimodal calls

    async def acall_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        provider: LLMProvider,
        model: str,
        temperature: float,
        max_retries: int,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """Route a multimodal call to the appropriate backend."""
        if provider == LLMProvider.GOOGLE and (video_path or audio_path):
            return await self._acall_google_multimodal(
                system_prompt, user_message, video_path, audio_path,
                model, temperature, max_retries, api_key=api_key,
            )
        return await self._acall_openai_multimodal(
            system_prompt, user_message, frames_b64 or [],
            model, temperature, max_retries,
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
            content_array.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64_img}"},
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
                self._log(f"Calling Vision Model {model}...")
                response = await client.chat.completions.create(**kwargs)
                if not response.choices:
                    raise LLMClientError(
                        "Vision model returned empty choices — request may have been refused"
                    )
                
                pt = response.usage.prompt_tokens if getattr(response, "usage", None) else 0
                ct = response.usage.completion_tokens if getattr(response, "usage", None) else 0
                self.total_prompt_tokens += pt
                self.total_completion_tokens += ct
                self.total_tokens += pt + ct
                self.api_calls += 1
                
                self.cost_tracker.add_usage(model=model, cost_usd=0.0, input_tokens=pt, output_tokens=ct)
                self.cost_tracker.check_budget()
                
                return response.choices[0].message.content or ""
            except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self._log(
                        f"Transient Vision error. Retrying in {wait:.1f}s... "
                        f"({type(exc).__name__})"
                    )
                    await asyncio.sleep(wait)
                else:
                    break
            except Exception as exc:
                raise LLMClientError(f"OpenAI Multimodal call failed: {exc}") from exc

        raise LLMClientError(
            f"API call failed after {max_retries + 1} attempts. Last error: {last_error}"
        )

    async def _acall_google_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        video_path: str | None,
        audio_path: str | None,
        model: str,
        temperature: float,
        max_retries: int,
        api_key: str | None = None,
    ) -> str:
        if genai is None:
            raise LLMClientError(
                "google-genai SDK not installed. Please `pip install chemconsensus[llm]`."
            )
        resolved_key = api_key or getattr(self.config, "google_api_key", self.config.api_key)
        client = genai.Client(api_key=resolved_key)

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                contents = []
                for f_path in [video_path, audio_path]:
                    if f_path and os.path.exists(f_path):
                        self._log(
                            f"Uploading {os.path.basename(f_path)} for multimodal processing..."
                        )
                        uploaded_file = client.files.upload(file=f_path)
                        while uploaded_file.state.name == "PROCESSING":
                            self._log(
                                f"File {os.path.basename(f_path)} is being processed by Gemini...",
                                style="dim",
                            )
                            await asyncio.sleep(2)
                            uploaded_file = client.files.get(name=uploaded_file.name)
                        contents.append(uploaded_file)
                contents.append(f"{system_prompt}\n\n{user_message}")
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=temperature,
                    ),
                )
                
                pt = response.usage_metadata.prompt_token_count if getattr(response, "usage_metadata", None) else 0
                ct = response.usage_metadata.candidates_token_count if getattr(response, "usage_metadata", None) else 0
                self.total_prompt_tokens += pt
                self.total_completion_tokens += ct
                self.total_tokens += pt + ct
                self.api_calls += 1
                
                self.cost_tracker.add_usage(model=model, cost_usd=0.0, input_tokens=pt, output_tokens=ct)
                self.cost_tracker.check_budget()
                
                return response.text or "{}"
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = self.config.llm_retry_backoff * (2 ** attempt)
                    self._log(
                        f"Transient error. Retrying in {wait:.1f}s... ({type(exc).__name__})"
                    )
                    await asyncio.sleep(wait)
                else:
                    break
        raise LLMClientError(f"Google multimodal call failed: {last_error}")
