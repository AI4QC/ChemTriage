"""Module for managing modular physics configurations."""
from chemconsensus import constants

import json
import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

class PhysicsManager:
    """Manages loading, validation, and hot-swapping of modular physics configs."""
    
    _instance = None
    _lock = threading.Lock()
    _config: dict[str, Any] = {}
    
    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(PhysicsManager, cls).__new__(cls)
                cls._instance._initialized = constants.LITERAL_FALSE
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.root = Path(__file__).resolve().parent.parent.parent.parent
        self.config_dir = self.root / "data" / "physics"
        self._load_all()
        self._initialized = constants.LITERAL_TRUE

    def _load_all(self):
        """Load all JSON modules from the physics directory."""
        if not self.config_dir.exists():
            logger.error(f"Physics config directory not found: {self.config_dir}")
            return

        combined_config = {}
        for json_file in self.config_dir.glob("*.json"):
            try:
                with open(json_file, "r") as f:
                    module_data = json.load(f)
                    combined_config.update(module_data)
                logger.info(f"Loaded physics module: {json_file.name}")
            except Exception as e:
                logger.error(f"Failed to load physics module {json_file.name}: {e}")
        
        with self._lock:
            self._config = combined_config
        
        self._validate_integrity()

    def _validate_integrity(self):
        """Cross-module integrity checks."""
        # Check for essential baseline keys across all modules
        essential_keys = [
            "stoichiometry_hard_rules",
            "reagent_properties",
            "common_reagents_smiles",
            "environment_physics"
        ]
        missing = [k for k in essential_keys if k not in self._config]
        if missing:
            logger.error(f"CRITICAL: Modular physics config is missing essential keys: {missing}")
        else:
            logger.info(constants.PHYSICS_LOG_INTEGRITY)

    def reload(self):
        """Hot-reload the configuration from disk."""
        logger.info(constants.PHYSICS_LOG_RELOAD)
        self._load_all()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._config.get(key, default)

    @property
    def config(self) -> dict[str, Any]:
        with self._lock:
            return self._config.copy()

# Singleton instance
physics_manager = PhysicsManager()