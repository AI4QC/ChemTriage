"""Prompt Caching State Machine (P2-C).

Borrowed from AI assistant's ``splitSysPromptPrefix()`` and
``getCacheControl()`` patterns: maximize API-level prompt cache hits by
separating system prompts into a frozen prefix (cacheable) and a dynamic
suffix (per-request priors, trajectory data).

For Anthropic models, the frozen prefix receives a ``cache_control``
annotation that triggers server-side prompt caching, reducing input token
costs by up to 90% across multi-round consensus cycles.

For OpenAI models, prompt caching is automatic (based on prefix matching),
so no explicit annotations are needed — the message structure still helps.

Usage::

    manager = PromptCacheManager(config)
    messages, extra_kwargs = manager.build_cached_messages(
        system_prompt, user_message, provider
    )
    response = await litellm.acompletion(model=model, messages=messages, **extra_kwargs)
"""

from __future__ import annotations

import logging
import time
from typing import Any

from chemconsensus.config import Config, LLMProvider

logger = logging.getLogger(__name__)

# Sentinel marker placed between static instructions and dynamic context
DYNAMIC_BOUNDARY = "<!-- CHEMCONSENSUS_DYNAMIC_BOUNDARY -->"

# Server-side cache TTL for Anthropic is ~5 minutes for ephemeral
# If gap between calls exceeds this, cache is invalidated
_CACHE_TTL_SECONDS = 300.0


class PromptCacheManager:
    """Manages prompt construction for optimal API cache utilization.

    The key insight from AI assistant: by keeping the system prompt prefix
    byte-identical across requests, the API can cache the KV computation
    for that prefix. This manager:

    1. Splits system prompts at ``DYNAMIC_BOUNDARY`` into frozen + dynamic
    2. Annotates the frozen part with ``cache_control`` for Anthropic
    3. Tracks call timing for microcompaction decisions
    """

    def __init__(self, config: Config) -> None:
        raw = getattr(config, "prompt_cache_enabled", True)
        self.enabled = bool(raw) if isinstance(raw, (bool, int)) else True
        self._last_call_time: float = 0.0
        self._cache_hits: int = 0
        self._cache_misses: int = 0

    def split_system_prompt(self, system_prompt: str) -> tuple[str, str]:
        """Split a system prompt into (frozen_prefix, dynamic_suffix).

        If the boundary marker is present, splits there.
        Otherwise, treats the entire prompt as frozen.
        """
        if DYNAMIC_BOUNDARY in system_prompt:
            parts = system_prompt.split(DYNAMIC_BOUNDARY, maxsplit=1)
            return parts[0].rstrip(), parts[1].lstrip()
        return system_prompt, ""

    def build_cached_messages(
        self,
        system_prompt: str,
        user_message: str,
        provider: LLMProvider,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Build the messages list with cache-optimized structure.

        Returns:
            (messages, extra_kwargs) — extra_kwargs may contain
            ``extra_headers`` for Anthropic beta features.
        """
        try:
            now = time.time()
            time_since_last = now - self._last_call_time if self._last_call_time else 0.0
            self._last_call_time = now
        except TypeError:
            time_since_last = 0.0

        if not self.enabled:
            return self._plain_messages(system_prompt, user_message), {}

        frozen, dynamic = self.split_system_prompt(system_prompt)

        if provider == LLMProvider.ANTHROPIC:
            return self._build_anthropic_cached(frozen, dynamic, user_message, time_since_last)

        # For non-Anthropic: structure messages for prefix stability, no annotations
        return self._build_generic(frozen, dynamic, user_message), {}

    def should_microcompact(self, time_since_last_call_s: float) -> bool:
        """True if the gap exceeds cache TTL, suggesting re-arrangement."""
        return time_since_last_call_s > _CACHE_TTL_SECONDS

    @property
    def stats(self) -> dict[str, int]:
        return {"cache_hits": self._cache_hits, "cache_misses": self._cache_misses}

    # ── Internal ────────────────────────────────────────────────

    def _build_anthropic_cached(
        self,
        frozen: str,
        dynamic: str,
        user_message: str,
        time_since_last: float,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Build messages with Anthropic cache_control annotations.

        Structure:
          system: [
            { type: "text", text: frozen_prefix, cache_control: { type: "ephemeral" } },
            { type: "text", text: dynamic_suffix }   # only if non-empty
          ]
          user: user_message
        """
        system_blocks: list[dict[str, Any]] = []

        if frozen:
            system_blocks.append({
                "type": "text",
                "text": frozen,
                "cache_control": {"type": "ephemeral"},
            })

        if dynamic:
            system_blocks.append({
                "type": "text",
                "text": dynamic,
            })

        if not system_blocks:
            system_blocks.append({"type": "text", "text": ""})

        messages = [
            {"role": "user", "content": user_message},
        ]

        extra_kwargs: dict[str, Any] = {}

        # For Anthropic via litellm, system prompt with cache_control
        # must be passed as a list of content blocks
        if system_blocks:
            messages.insert(0, {"role": "system", "content": system_blocks})

        if time_since_last > 0 and time_since_last < _CACHE_TTL_SECONDS:
            self._cache_hits += 1
        else:
            self._cache_misses += 1

        return messages, extra_kwargs

    def _build_generic(
        self, frozen: str, dynamic: str, user_message: str
    ) -> list[dict[str, Any]]:
        """Build standard messages with prefix stability for auto-caching."""
        full_system = f"{frozen}\n{dynamic}".strip() if dynamic else frozen
        return [
            {"role": "system", "content": full_system},
            {"role": "user", "content": user_message},
        ]

    def _plain_messages(
        self, system_prompt: str, user_message: str
    ) -> list[dict[str, Any]]:
        """Plain messages without any caching optimization."""
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
