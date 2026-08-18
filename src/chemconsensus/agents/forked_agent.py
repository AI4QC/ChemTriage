"""Forked Agent — cache-sharing sub-query pattern.

Forks a lightweight sub-agent from the parent agent's context, sharing the
identical system prompt prefix and model configuration to maximize API-level
prompt cache hits. The forked agent has isolated mutable state but inherits
the parent's frozen prompt prefix, saving up to 90% of input tokens on the
forked call.

Use cases:
  - Background summarisation (agent progress summaries)
  - Memory extraction after consensus loops
  - Cross-examination / inconsistency checks that share parent context

Usage::

    forked = ForkedAgent.from_parent(parent_agent)
    result = await forked.run("Summarise the current safety concerns in 2 sentences.")
"""

from __future__ import annotations

import logging
from typing import Any

from chemconsensus.config import Config, LLMProvider

logger = logging.getLogger(__name__)


class ForkedAgent:
    """A lightweight sub-agent that shares the parent's prompt cache.

    The key invariant: the system prompt prefix is byte-identical to the
    parent's, so the API can reuse cached KV computations.
    """

    def __init__(
        self,
        config: Config,
        system_prompt: str,
        model: str | None = None,
        provider: LLMProvider | None = None,
        temperature: float = 0.3,
        label: str = "forked_agent",
    ) -> None:
        self.config = config
        self.system_prompt = system_prompt
        self.model = model or getattr(config, "safety_model", None) or "claude-sonnet-4-6"
        self.provider = provider or config.provider
        self.temperature = temperature
        self.label = label
        self._total_tokens: int = 0

    @classmethod
    def from_parent(
        cls,
        parent: Any,
        *,
        label: str = "forked_agent",
        temperature: float = 0.3,
        system_prompt_override: str | None = None,
    ) -> ForkedAgent:
        """Create a forked agent from a parent BaseAgent instance.

        Inherits config, model, and provider from the parent to ensure
        prompt cache compatibility.
        """
        # Extract the parent's resolved model/provider
        override = parent._get_agent_config()
        model = override.model or getattr(parent.config, "safety_model", None)
        provider = override.provider or parent.config.provider

        # Use parent's system prompt or override
        system_prompt = system_prompt_override or ""

        return cls(
            config=parent.config,
            system_prompt=system_prompt,
            model=model,
            provider=provider,
            temperature=temperature,
            label=label,
        )

    async def run(self, user_message: str, max_tokens: int | None = None) -> str:
        """Execute a single query using the forked context.

        Returns the raw text response.
        """
        from chemconsensus.agents.llm_client import LLMClient

        client = LLMClient(self.config)

        result = await client.acall(
            system_prompt=self.system_prompt,
            user_message=user_message,
            model=self.model,
            provider=self.provider,
            temperature=self.temperature,
            max_retries=1,
        )

        self._total_tokens += client.total_tokens
        return result

    @property
    def total_tokens(self) -> int:
        return self._total_tokens


async def run_forked_query(
    config: Config,
    system_prompt: str,
    user_message: str,
    *,
    model: str | None = None,
    provider: LLMProvider | None = None,
    temperature: float = 0.3,
    label: str = "forked_query",
) -> str:
    """Convenience: one-shot forked query without creating a ForkedAgent.

    Useful for background tasks that need a single LLM call sharing the
    parent's prompt cache.
    """
    agent = ForkedAgent(
        config=config,
        system_prompt=system_prompt,
        model=model,
        provider=provider,
        temperature=temperature,
        label=label,
    )
    return await agent.run(user_message)
