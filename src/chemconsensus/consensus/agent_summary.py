"""Agent Progress Summarisation.

Generates short (3-5 word) progress labels for running agents using a fast
LLM model. These summaries are pushed to the Live Dashboard for real-time
observability during long consensus rounds.

The summariser runs periodically (every ~30s) as a background task. It uses
a forked agent call that shares the parent's prompt cache for minimal cost.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

_SUMMARY_INTERVAL_S = 30.0

_SUMMARY_PROMPT = """Describe the agent's most recent action in 3-5 words using present
continuous tense (-ing form). Name the specific chemical, reagent, or
safety concern — not generic actions.

Good: "Analysing ethanol toxicity"
Good: "Checking exotherm limits"
Good: "Reviewing CWC compliance"

Bad (too vague): "Processing data"
Bad (past tense): "Reviewed the plan"
Bad (too long): "Checking all reagent compatibility and thermal limits"

Respond with ONLY the summary label, nothing else."""


class AgentSummariser:
    """Periodically summarises agent progress for dashboard display.

    Each running agent gets a 3-5 word status label updated every
    ``interval_s`` seconds.
    """

    def __init__(
        self,
        config: Any,
        interval_s: float = _SUMMARY_INTERVAL_S,
    ) -> None:
        self.config = config
        self.interval_s = interval_s
        self._tasks: dict[str, asyncio.Task] = {}
        self._summaries: dict[str, str] = {}
        self._stop_event = asyncio.Event()

    def start_tracking(
        self,
        agent_key: str,
        context_fn: Any = None,
    ) -> None:
        """Start periodic summarisation for an agent.

        Args:
            agent_key: Unique agent identifier.
            context_fn: Optional callable returning current agent context string.
        """
        if agent_key in self._tasks:
            return

        self._summaries[agent_key] = "Starting..."
        task = asyncio.get_event_loop().create_task(
            self._summarise_loop(agent_key, context_fn),
        )
        self._tasks[agent_key] = task

    def stop_tracking(self, agent_key: str) -> None:
        """Stop summarisation for an agent."""
        task = self._tasks.pop(agent_key, None)
        if task and not task.done():
            task.cancel()

    def get_summary(self, agent_key: str) -> str:
        """Get the latest summary for an agent."""
        return self._summaries.get(agent_key, "")

    def get_all_summaries(self) -> dict[str, str]:
        """Get all current agent summaries."""
        return dict(self._summaries)

    async def stop_all(self) -> None:
        """Stop all tracking tasks."""
        self._stop_event.set()
        for task in self._tasks.values():
            if not task.done():
                task.cancel()
        self._tasks.clear()

    async def _summarise_loop(
        self,
        agent_key: str,
        context_fn: Any,
    ) -> None:
        """Periodically generate summaries for an agent."""
        previous_summary: str | None = None

        while not self._stop_event.is_set():
            try:
                await asyncio.sleep(self.interval_s)

                if self._stop_event.is_set():
                    break

                context = ""
                if context_fn:
                    try:
                        ctx = context_fn()
                        if asyncio.iscoroutine(ctx):
                            ctx = await ctx
                        context = str(ctx)[:500]
                    except Exception:
                        pass

                summary = await self._generate_summary(
                    agent_key, context, previous_summary,
                )
                if summary:
                    self._summaries[agent_key] = summary
                    previous_summary = summary

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Summary generation failed for %s: %s", agent_key, exc)

    async def _generate_summary(
        self,
        agent_key: str,
        context: str,
        previous_summary: str | None,
    ) -> str | None:
        """Generate a single summary label using a fast LLM call."""
        try:
            from chemconsensus.agents.forked_agent import run_forked_query

            user_msg = f"Agent: {agent_key}\n"
            if context:
                user_msg += f"Current context: {context}\n"
            if previous_summary:
                user_msg += f'Previous: "{previous_summary}" — say something NEW.\n'

            result = await run_forked_query(
                config=self.config,
                system_prompt=_SUMMARY_PROMPT,
                user_message=user_msg,
                model=getattr(self.config, "lite_model", None) or "claude-haiku-4-5-20251001",
                temperature=0.3,
                label=f"summary_{agent_key}",
            )

            # Clean up response
            summary = result.strip().strip('"').strip("'")
            if len(summary) > 50:
                summary = summary[:47] + "..."
            return summary if summary else None

        except Exception as exc:
            logger.debug("Summary LLM call failed for %s: %s", agent_key, exc)
            return None
