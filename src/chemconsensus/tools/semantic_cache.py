"""Exact-context caching for chemical synthesis plans.

Caches safety reports and arbiter decisions only when the complete review
context is unchanged, reducing latency and API costs without approximate hits.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
from typing import Any, Dict, Optional

from chemconsensus.consensus.decision_memory import DecisionMemoryCache
from chemconsensus.models.schemas import ConsensusResult, SynthesisPlan

logger = logging.getLogger(__name__)

class SemanticCache:
    """Caching layer for synthesis plans."""

    def __init__(
        self,
        cache_file: str | None = None,
        simulator: Any | None = None,
        ttl_days: int = 30,
    ):
        self.cache_file = cache_file
        self.cache: Dict[str, Any] = {}
        self.simulator = simulator
        self.ttl_days = ttl_days
        self._enabled = True
        
        from chemconsensus.tools.surrogate_model import surrogate_registry
        self.surrogate = surrogate_registry.enthalpy_surrogate
        
        if cache_file:
            self.load()

    def _generate_key(
        self,
        plan: SynthesisPlan,
        environment: Any | None = None,
        namespace: str = "",
    ) -> str:
        """Generate the same structured-input key as Decision Memory."""
        from chemconsensus.models.schemas import EnvironmentContext

        resolved_environment = environment or EnvironmentContext()
        return DecisionMemoryCache.plan_cache_key(
            plan, resolved_environment, namespace,
        )

    def get_result(
        self,
        plan: SynthesisPlan,
        environment: Any | None = None,
        namespace: str = "",
    ) -> Optional[ConsensusResult]:
        """Retrieve a cached consensus result."""
        # Evaluation and tests must be able to disable semantic replay.
        if not self._enabled or os.environ.get("PYTEST_CURRENT_TEST"):
            return None
            
        key = self._generate_key(plan, environment, namespace)
        if key in self.cache:
            data = self.cache[key]
            try:
                created_at = datetime.datetime.fromisoformat(data["timestamp"])
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                age = datetime.datetime.now(datetime.timezone.utc) - created_at
                if age > datetime.timedelta(days=self.ttl_days):
                    return None
            except (KeyError, TypeError, ValueError):
                return None
            if "decision_result" in data:
                logger.info(f"Semantic cache HIT for plan: {plan.title}")
                return ConsensusResult.model_validate(data["decision_result"])
        return None

    def set_result(
        self,
        plan: SynthesisPlan,
        environment: Any | None,
        result: ConsensusResult,
        namespace: str = "",
    ):
        """Store a consensus result in cache."""
        if not self._enabled:
            return
        now = datetime.datetime.now(datetime.timezone.utc)
            
        key = self._generate_key(plan, environment, namespace)
        self.cache[key] = {
            "decision_result": result.model_dump(),
            "timestamp": now.isoformat()
        }
        if self.cache_file:
            self.save()

    def load(self):
        """Load cache from disk."""
        try:
            if self.cache_file and os.path.exists(self.cache_file):
                with open(self.cache_file, "r", encoding="utf-8-sig") as f:
                    self.cache = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load semantic cache: {e}")

    def save(self):
        """Save cache to disk."""
        try:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(self.cache, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save semantic cache: {e}")

# Global singleton
cache_instance = SemanticCache(cache_file=".chemconsensus_cache.json")
