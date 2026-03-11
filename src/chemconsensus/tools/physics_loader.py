"""Centralized physics configuration loader for ChemConsensus."""

import json
import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

class PhysicsConfigLoader:
    """Singleton loader for physics_engine.json with validation."""
    
    _instance = None
    _lock = threading.Lock()
    _config: dict[str, Any] = {}

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(PhysicsConfigLoader, cls).__new__(cls)
                cls._instance._load_config()
        return cls._instance

    def _load_config(self):
        """Load and validate the physics engine configuration."""
        root = Path(__file__).resolve().parent.parent.parent.parent
        config_path = root / "data" / "physics_engine.json"
        
        if not config_path.exists():
            logger.error(f"Physics engine config not found at {config_path}")
            self._config = {}
            return

        try:
            with open(config_path, "r") as f:
                self._config = json.load(f)
            logger.info("Physics engine configuration loaded successfully.")
            self._validate_config()
        except Exception as e:
            logger.error(f"Failed to load physics engine config: {e}")
            self._config = {}

    def _validate_config(self):
        """Perform basic structural validation."""
        required_keys = [
            "stoichiometry_hard_rules", 
            "reagent_properties", 
            "radical_stability_patterns",
            "common_reagents_smiles"
        ]
        missing = [k for k in required_keys if k not in self._config]
        if missing:
            logger.warning(f"Physics config is missing keys: {missing}")

    def get(self, key: str, default: Any = None) -> Any:
        return self._config.get(key, default)

    @property
    def config(self) -> dict[str, Any]:
        return self._config

# Pre-instantiate singleton
physics_cfg = PhysicsConfigLoader()
