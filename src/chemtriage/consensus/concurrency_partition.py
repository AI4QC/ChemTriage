"""Tool Concurrency Partitioning.

Automatically partitions agent calls into concurrent batches based on their
safety classification. Consecutive read-only agents are batched for parallel
execution; write/mutating agents force a serial barrier.

This is a finer-grained scheduler than TaskScheduler (which operates at the
phase level — READ/WRITE/VERIFY). ConcurrencyPartitioner operates at the
individual agent call level within a phase.

Usage::

    partitioner = ConcurrencyPartitioner()
    batches = partitioner.partition(agent_calls)
    for batch in batches:
        if batch.parallel:
            results = await asyncio.gather(*[call() for call in batch.calls])
        else:
            for call in batch.calls:
                result = await call()
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


# Agents whose output is purely observational (no side effects)
_READ_ONLY_AGENTS = frozenset({
    "toxicologist", "ethical_reviewer", "chemical_engineer",
    "fire_safety", "waste_disposal", "adversarial_auditor",
    "inconsistency_checker", "scale_up_risk", "property_predictor",
    "red_team", "vision_guard", "logistics_manager",
    "calibration", "instrument_manager",
})

# Agents that mutate shared state (plan, reports, decisions)
_MUTATING_AGENTS = frozenset({
    "planner", "arbiter", "corrector", "router",
})


@dataclass
class AgentCall:
    """A single agent invocation with its concurrency classification."""
    agent_key: str
    coro_factory: Callable[[], Awaitable[Any]]
    is_read_only: bool = True
    result: Any = None
    error: Exception | None = None
    duration_s: float = 0.0


@dataclass
class ExecutionBatch:
    """A batch of agent calls with a concurrency policy."""
    calls: list[AgentCall] = field(default_factory=list)
    parallel: bool = True


def classify_agent(agent_key: str) -> bool:
    """Return True if the agent is read-only (concurrency-safe)."""
    if agent_key in _MUTATING_AGENTS:
        return False
    if agent_key in _READ_ONLY_AGENTS:
        return True
    # Default: treat unknown agents as read-only (safety committee members)
    return True


class ConcurrencyPartitioner:
    """Partitions a sequence of agent calls into optimal execution batches.

    Consecutive read-only calls are merged into parallel batches.
    Any mutating call creates a serial barrier (batch of 1).
    """

    def __init__(self, max_concurrent: int | None = None) -> None:
        if max_concurrent is not None and max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1")
        self.max_concurrent = max_concurrent

    def partition(self, calls: list[AgentCall]) -> list[ExecutionBatch]:
        """Partition calls into execution batches."""
        if not calls:
            return []

        batches: list[ExecutionBatch] = []
        current_batch = ExecutionBatch(parallel=calls[0].is_read_only)

        for call in calls:
            if call.is_read_only == current_batch.parallel:
                current_batch.calls.append(call)
            else:
                if current_batch.calls:
                    batches.append(current_batch)
                current_batch = ExecutionBatch(
                    calls=[call],
                    parallel=call.is_read_only,
                )

        if current_batch.calls:
            batches.append(current_batch)

        return batches

    async def execute(self, calls: list[AgentCall]) -> list[AgentCall]:
        """Partition and execute all calls, returning them with results populated."""
        batches = self.partition(calls)

        for batch in batches:
            if batch.parallel and len(batch.calls) > 1:
                await self._run_parallel(batch)
            else:
                await self._run_serial(batch)

        return calls

    async def _run_parallel(self, batch: ExecutionBatch) -> None:
        """Run all calls in a batch concurrently."""
        semaphore = (
            asyncio.Semaphore(self.max_concurrent)
            if self.max_concurrent is not None
            else None
        )

        async def _run_one(call: AgentCall) -> None:
            start = time.monotonic()
            try:
                if semaphore is None:
                    call.result = await call.coro_factory()
                else:
                    async with semaphore:
                        call.result = await call.coro_factory()
            except Exception as exc:
                call.error = exc
                logger.warning("Agent %s failed: %s", call.agent_key, exc)
            call.duration_s = time.monotonic() - start

        await asyncio.gather(*[_run_one(c) for c in batch.calls])
        logger.info(
            "Parallel batch (%d agents) completed in %.1fs",
            len(batch.calls),
            max(c.duration_s for c in batch.calls),
        )

    async def _run_serial(self, batch: ExecutionBatch) -> None:
        """Run calls sequentially."""
        for call in batch.calls:
            start = time.monotonic()
            try:
                call.result = await call.coro_factory()
            except Exception as exc:
                call.error = exc
                logger.warning("Agent %s failed: %s", call.agent_key, exc)
            call.duration_s = time.monotonic() - start
