"""System Sentinel for Health Checks and Graceful Degradation."""

from __future__ import annotations

import logging
import shutil
from typing import Any

logger = logging.getLogger(__name__)


class SystemSentinel:
    """Monitors system health and dependency availability."""

    def __init__(self, config: Any):
        self.config = config
        self.health_record: dict[str, bool] = {}

    async def run_startup_checks(self) -> dict[str, bool]:
        """Verify critical dependencies and record their availability."""
        try:
            from rdkit import Chem  # noqa: F401

            self.health_record["rdkit"] = True
        except ImportError:
            self.health_record["rdkit"] = False
            logger.error("RDKit not found. Chemical validation will be disabled.")

        self.health_record["xtb_binary"] = bool(shutil.which("xtb"))
        if not self.health_record["xtb_binary"]:
            logger.warning("xTB binary not found. High-fidelity physics will use ML surrogates.")

        api_key = getattr(self.config, "api_key", None)
        self.health_record["llm_api_key"] = bool(api_key and "empty" not in api_key.lower())

        from chemconsensus.tools.physics_manager import PhysicsManager

        self.health_record["physics_config_loaded"] = bool(PhysicsManager().config)

        _, _, free = shutil.disk_usage("/")
        self.health_record["disk_space_ok"] = free > 1024 * 1024 * 500

        try:
            from chemconsensus.consensus.decision_memory import DecisionMemoryCache

            cache_dir = getattr(self.config, "decision_memory_dir", "memory/decisions")
            cache_ttl = getattr(self.config, "decision_memory_ttl_days", 30)
            cache_enabled = getattr(self.config, "decision_memory_enabled", False)
            if cache_enabled:
                cache = DecisionMemoryCache(
                    memory_dir=cache_dir,
                    ttl_days=cache_ttl,
                    enabled=True,
                )
                pruned = await cache.prune()
                self.health_record["decision_cache_pruned"] = True
                if pruned > 0:
                    logger.info("Decision cache: pruned %d expired entries on startup.", pruned)
            else:
                self.health_record["decision_cache_pruned"] = True
        except Exception as exc:
            self.health_record["decision_cache_pruned"] = False
            logger.warning("Decision cache prune failed: %s", exc)

        return self.health_record

    def get_health_report(self) -> str:
        """Return a formatted health status summary."""
        lines = ["--- ChemConsensus System Health Report ---"]
        criticals = {"rdkit", "llm_api_key", "physics_config_loaded"}

        for check, ok in self.health_record.items():
            if ok:
                status = "READY"
            elif check in criticals:
                status = "FAILED"
            else:
                status = "DEGRADED"
            lines.append(f"{check.replace('_', ' ').title()}: {status}")

        return "\n".join(lines)

    def is_degraded(self) -> bool:
        """Check if any critical components are missing."""
        criticals = ["rdkit", "llm_api_key", "physics_config_loaded"]
        return any(not self.health_record.get(check, False) for check in criticals)
