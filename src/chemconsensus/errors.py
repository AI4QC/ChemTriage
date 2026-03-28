"""Structured error hierarchy and failure observability for ChemConsensus.

Provides typed exceptions and a FailureRegistry singleton that records
silent degradation events. The registry can be queried at the end of a
pipeline run to surface failures that would otherwise be invisible.
"""

import logging
import threading
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Exception hierarchy
# ---------------------------------------------------------------------------

class ChemConsensusError(Exception):
    """Base exception for all ChemConsensus errors."""


class RAGRetrievalError(ChemConsensusError):
    """A RAG query failed (ChromaDB unreachable, empty collection, etc.)."""


class PhysicsCalculatorError(ChemConsensusError):
    """A physics engine component failed to initialise or compute."""


class StoichiometryError(ChemConsensusError):
    """Stoichiometry resolution failed (matrix solver + LLM fallback)."""


class LLMProviderError(ChemConsensusError):
    """An LLM provider returned an unexpected error after retries."""


class ConfigConflictError(ChemConsensusError):
    """Configuration merge detected a conflicting value override."""


# ---------------------------------------------------------------------------
# Failure event recording
# ---------------------------------------------------------------------------

@dataclass
class FailureEvent:
    """A single recorded silent-failure occurrence."""

    module: str
    function: str
    error_type: str
    message: str
    fallback_used: str
    timestamp: float = field(default_factory=time.time)


class FailureRegistry:
    """Thread-safe singleton that accumulates FailureEvent records.

    Usage::

        from chemconsensus.errors import failure_registry

        failure_registry.record(FailureEvent(
            module="rag", function="search_manuals",
            error_type="ChromaConnectionError",
            message="ChromaDB unreachable",
            fallback_used="empty_list",
        ))

        # At the end of a pipeline run:
        report = failure_registry.get_report()
    """

    _instance: "FailureRegistry | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "FailureRegistry":
        with cls._lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._events: list[FailureEvent] = []
                inst._event_lock = threading.Lock()
                cls._instance = inst
            return cls._instance

    def record(self, event: FailureEvent) -> None:
        """Append a failure event and emit a structured log."""
        with self._event_lock:
            self._events.append(event)
        logger.warning(
            "DEGRADED %s.%s: %s (fallback=%s)",
            event.module, event.function, event.message, event.fallback_used,
        )

    def get_report(self) -> list[dict]:
        """Return all recorded events as serialisable dicts."""
        with self._event_lock:
            return [
                {
                    "module": e.module,
                    "function": e.function,
                    "error_type": e.error_type,
                    "message": e.message,
                    "fallback_used": e.fallback_used,
                    "timestamp": e.timestamp,
                }
                for e in self._events
            ]

    def clear(self) -> None:
        """Reset the registry (useful between test runs)."""
        with self._event_lock:
            self._events.clear()

    @property
    def count(self) -> int:
        with self._event_lock:
            return len(self._events)


# Module-level singleton
failure_registry = FailureRegistry()
