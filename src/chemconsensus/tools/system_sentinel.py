"""System Sentinel for Health Checks and Graceful Degradation.

Performs startup checks on environment dependencies and provides 
real-time monitoring of system health.
"""

from __future__ import annotations

import logging
import shutil
from typing import Any, Dict

logger = logging.getLogger(__name__)

class SystemSentinel:
    """Monitors system health and dependency availability."""

    def __init__(self, config: Any):
        self.config = config
        self.health_record: Dict[str, bool] = {}

    async def run_startup_checks(self) -> Dict[str, bool]:
        """Verify all critical dependencies.
        
        Returns:
            Dictionary of check names and their pass/fail status.
        """
        # 1. Check RDKit
        try:
            from rdkit import Chem
            self.health_record["rdkit"] = True
        except ImportError:
            self.health_record["rdkit"] = False
            logger.error("🚨 RDKit not found! Chemical validation will be disabled.")

        # 2. Check xTB
        self.health_record["xtb_binary"] = bool(shutil.which("xtb"))
        if not self.health_record["xtb_binary"]:
            logger.warning("⚠️ xTB binary not found. High-fidelity physics will use ML surrogates.")

        # 3. Check LLM API
        api_key = getattr(self.config, "api_key", None)
        self.health_record["llm_api_key"] = bool(api_key and "empty" not in api_key.lower())
        
        # 4. Check Physics Config
        from chemconsensus.tools.physics_manager import PhysicsManager
        self.health_record["physics_config_loaded"] = bool(PhysicsManager().config)

        # 5. Check Disk Space (Basic)
        total, used, free = shutil.disk_usage("/")
        self.health_record["disk_space_ok"] = (free > 1024 * 1024 * 500) # > 500MB

        # 6. Decision Memory Cache — prune expired entries on startup
        try:
            from chemconsensus.consensus.decision_memory import DecisionMemoryCache
            cache_dir = getattr(self.config, "decision_memory_dir", "memory/decisions")
            cache_ttl = getattr(self.config, "decision_memory_ttl_days", 30)
            cache_enabled = getattr(self.config, "decision_memory_enabled", True)
            if cache_enabled:
                cache = DecisionMemoryCache(
                    memory_dir=cache_dir,
                    ttl_days=cache_ttl,
                    enabled=True,
                )
                pruned = await cache.prune()
                self.health_record["decision_cache_pruned"] = True
                if pruned > 0:
                    logger.info("🗑 Decision cache: pruned %d expired entries on startup.", pruned)
            else:
                self.health_record["decision_cache_pruned"] = True
        except Exception as exc:
            self.health_record["decision_cache_pruned"] = False
            logger.warning("⚠️ Decision cache prune failed: %s", exc)

        return self.health_record

    def get_health_report(self) -> str:
        """Return a formatted health status summary."""
        lines = ["--- ChemConsensus System Health Report ---"]
        criticals = ["rdkit", "llm_api_key", "physics_config_loaded"]
        
        for check, ok in self.health_record.items():
            icon = "✅" if ok else ("❌" if check in criticals else "⚠️")
            lines.append(f"{icon} {check.replace('_', ' ').title()}: {'READY' if ok else 'FAILED'}")
        
        return "\n".join(lines)

    def is_degraded(self) -> bool:
        """Check if any critical components are missing."""
        criticals = ["rdkit", "llm_api_key", "physics_config_loaded"]
        return any(not self.health_record.get(c, False) for c in criticals)
