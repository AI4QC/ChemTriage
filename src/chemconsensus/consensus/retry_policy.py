"""Auto-Diagnostics & Self-Repair (P2-B).

Borrowed from AI assistant's ``LSPDiagnosticRegistry`` and
``PostToolUseFailureHookInput`` patterns: tool-call-level retry with
exponential backoff plus a bounded diagnostic registry that records
failures for injection into subsequent LLM prompts.

Usage::

    policy = RetryPolicy(max_retries=3, backoff_base=1.0)
    registry = DiagnosticRegistry(max_entries=500)

    # In AsyncTaskEngine._execute():
    result = await execute_with_retry(coro, policy, registry, tool_name="pubchem")
"""

from __future__ import annotations

import asyncio
import logging
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class RetryPolicy:
    """Configurable retry policy with exponential backoff."""

    max_retries: int = 3
    backoff_base: float = 1.0
    backoff_max: float = 30.0
    retryable_exceptions: tuple[type[Exception], ...] = (
        TimeoutError,
        ConnectionError,
        OSError,
    )
    on_retry: Callable[[int, Exception], Awaitable[None]] | None = None

    def backoff_delay(self, attempt: int) -> float:
        """Calculate delay for the given attempt number (0-indexed)."""
        delay = self.backoff_base * (2 ** attempt)
        return min(delay, self.backoff_max)

    def is_retryable(self, exc: Exception) -> bool:
        """Check if the exception type is configured as retryable."""
        return isinstance(exc, self.retryable_exceptions)


@dataclass
class DiagnosticEntry:
    """A single recorded tool failure."""

    tool_name: str
    error_type: str
    message: str
    timestamp: float
    traceback_summary: str = ""
    context: dict[str, Any] = field(default_factory=dict)


class DiagnosticRegistry:
    """LRU-bounded registry of tool-call failures.

    Records recent failures and provides formatted output suitable for
    injection into LLM prompts so agents can learn from prior errors.

    Inspired by AI assistant's ``LSPDiagnosticRegistry`` which uses an
    LRU cache (max 500 files) for cross-turn deduplication.
    """

    def __init__(self, max_entries: int = 500) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[str, list[DiagnosticEntry]] = OrderedDict()
        self._total_count: int = 0

    @property
    def total_count(self) -> int:
        return self._total_count

    def record(
        self,
        tool_name: str,
        error: Exception,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Record a tool failure.

        Evicts oldest entries when the total exceeds ``max_entries``.
        """
        entry = DiagnosticEntry(
            tool_name=tool_name,
            error_type=type(error).__name__,
            message=str(error)[:500],
            timestamp=time.time(),
            traceback_summary=_format_traceback(error),
            context=context or {},
        )

        if tool_name not in self._entries:
            self._entries[tool_name] = []
        self._entries[tool_name].append(entry)
        self._entries.move_to_end(tool_name)
        self._total_count += 1

        # LRU eviction
        while self._total_count > self._max_entries:
            oldest_key = next(iter(self._entries))
            evicted = self._entries[oldest_key].pop(0)
            self._total_count -= 1
            if not self._entries[oldest_key]:
                del self._entries[oldest_key]

    def get_recent(self, tool_name: str, limit: int = 3) -> list[DiagnosticEntry]:
        """Get the most recent failures for a given tool."""
        entries = self._entries.get(tool_name, [])
        return entries[-limit:]

    def format_for_prompt(self, tool_name: str | None = None) -> str:
        """Format recent diagnostics as Markdown for LLM prompt injection.

        If ``tool_name`` is given, only include that tool's failures.
        Otherwise include the 10 most recent across all tools.
        """
        if tool_name:
            entries = self.get_recent(tool_name, limit=5)
        else:
            # Flatten and sort by timestamp, take 10 most recent
            all_entries = []
            for entries_list in self._entries.values():
                all_entries.extend(entries_list)
            all_entries.sort(key=lambda e: e.timestamp, reverse=True)
            entries = all_entries[:10]

        if not entries:
            return ""

        lines = ["## Recent Tool Failures", ""]
        for e in entries:
            lines.append(f"- **{e.tool_name}** ({e.error_type}): {e.message[:200]}")
            if e.traceback_summary:
                lines.append(f"  ```\n  {e.traceback_summary[:300]}\n  ```")
        return "\n".join(lines)

    def clear(self, tool_name: str | None = None) -> None:
        """Clear entries for a specific tool or all entries."""
        if tool_name:
            if tool_name in self._entries:
                self._total_count -= len(self._entries[tool_name])
                del self._entries[tool_name]
        else:
            self._entries.clear()
            self._total_count = 0


# Module-level singleton
_global_registry: DiagnosticRegistry | None = None


def get_diagnostic_registry() -> DiagnosticRegistry:
    """Get or create the global diagnostic registry singleton."""
    global _global_registry
    if _global_registry is None:
        _global_registry = DiagnosticRegistry()
    return _global_registry


async def execute_with_retry(
    coro_factory: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    registry: DiagnosticRegistry | None = None,
    tool_name: str = "unknown",
) -> T:
    """Execute an async callable with retry logic.

    Args:
        coro_factory: A zero-arg callable that returns a fresh awaitable each time.
        policy: The retry policy to apply.
        registry: Optional diagnostic registry to record failures.
        tool_name: Name of the tool for diagnostic tracking.

    Returns:
        The result of the successful call.

    Raises:
        The last exception if all retries are exhausted.
    """
    last_exc: Exception | None = None

    for attempt in range(policy.max_retries + 1):
        try:
            return await coro_factory()
        except Exception as exc:
            last_exc = exc

            if registry:
                registry.record(tool_name, exc, {"attempt": attempt})

            if not policy.is_retryable(exc) or attempt >= policy.max_retries:
                raise

            delay = policy.backoff_delay(attempt)
            logger.warning(
                "Tool '%s' failed (attempt %d/%d): %s. Retrying in %.1fs...",
                tool_name, attempt + 1, policy.max_retries, exc, delay,
            )

            if policy.on_retry:
                await policy.on_retry(attempt, exc)

            await asyncio.sleep(delay)

    # Should not reach here, but satisfy type checker
    raise last_exc  # type: ignore[misc]


def _format_traceback(exc: Exception) -> str:
    """Extract a compact traceback summary."""
    try:
        tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
        # Take last 5 lines for brevity
        return "".join(tb_lines[-5:]).strip()
    except Exception:
        return ""
