"""Centralized physics configuration loader for ChemConsensus."""

import logging
from typing import Any
from chemconsensus.tools.physics_manager import physics_manager

logger = logging.getLogger(__name__)

class PhysicsConfigLoader:
    """
    Singleton wrapper that delegates to PhysicsManager for backward compatibility.
    """
    
    def __init__(self):
        self._manager = physics_manager

    def get(self, key: str, default: Any = None) -> Any:
        return self._manager.get(key, default)

    @property
    def config(self) -> dict[str, Any]:
        return self._manager.config

    def get_all_config(self) -> dict[str, Any]:
        """Backward compatibility for old loader interface."""
        return self._manager.config

# Pre-instantiate singleton for legacy support
physics_cfg = PhysicsConfigLoader()
