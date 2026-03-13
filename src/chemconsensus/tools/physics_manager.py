"""Module for managing modular physics configurations."""
import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List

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
                cls._instance._initialized = False
                # Initialize with baseline to ensure Absolute Zero compliance even if files are missing
                cls._instance._config = {
                    "hazard_seeds": {},
                    "similarity_thresholds": {"critical": 0.8, "high": 0.5},
                    "classification_thresholds": {
                        "xlogp_organic_fallback": 0.7,
                        "low_concentration_m": 0.1,
                        "low_concentration_keywords": ["dilute", "dil."]
                    },
                    "routing_parameters": {
                        "weight_high": 1.0,
                        "weight_medium": 0.5,
                        "weight_complexity": 0.3,
                        "weight_low": 0.1,
                        "complexity_reagent_count": 5,
                        "fast_path_sif_floor": 0.1,
                        "skepticism_threshold": 1.1,
                        "sif_lite_threshold": 0.3,
                        "mandatory_experts_chemical": ["toxicologist", "fire_safety"]
                    },
                    "noise_simulation_parameters": {
                        "max_synonyms_to_check": 20,
                        "fallback_reagent_moles": 0.5,
                        "fallback_mol_weight": 50.0,
                        "fallback_density": 1.0
                    },
                    "heuristic_enthalpies_kj_mol": {
                        "acid_base": 50.0,
                        "oxidizer_organic": 800.0,
                        "water_reactive": 400.0,
                        "grignard": 300.0
                    },
                    "energy_estimation_keywords": {
                        "acid": ["acid", "hcl", "h2so4", "nitric", "acetic"],
                        "base": ["base", "naoh", "koh", "amine", "pyridine"],
                        "oxidizer": ["oxidizer", "permanganate", "peroxide", "nitrate", "chlorite"],
                        "organic": ["organic", "solvent", "ethanol", "acetone", "thf"],
                        "water_reactive": ["sodium", "lithium", "hydride", "grignard"]
                    }
                }
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.root = Path(__file__).resolve().parent.parent.parent.parent
        self.config_dir = self.root / "data" / "physics"
        self._load_all()
        self._initialized = True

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
            logger.info("Physics engine integrity check passed.")

    def reload(self):
        """Hot-reload the configuration from disk."""
        logger.info("Hot-reloading physics modules from data/physics/...")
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