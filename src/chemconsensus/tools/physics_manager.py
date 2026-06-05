"""Module for managing modular physics configurations."""
import json
import logging
import threading
import yaml
from pathlib import Path
from typing import Any

from chemconsensus.paths import PHYSICS_DIR

logger = logging.getLogger(__name__)

class PhysicsManager:
    """Manages loading, validation, and hot-swapping of modular physics configs."""
    
    _instance = None
    _lock = threading.Lock()
    _config: dict[str, Any] = {}
    
    @staticmethod
    def _deep_merge(base: dict, update: dict) -> dict:
        """Deep merge two dictionaries."""
        for key, value in update.items():
            if isinstance(value, dict) and key in base and isinstance(base[key], dict):
                base[key] = PhysicsManager._deep_merge(base[key], value)
            else:
                base[key] = value
        return base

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
                    "stoichiometry_hard_rules": [],
                    "reagent_properties": {
                        "water": {"mw": 18.02, "density": 1.0, "cp_j_gk": 4.18},
                        "ethanol": {"mw": 46.07, "density": 0.789, "cp_j_gk": 2.44},
                        "acetone": {"mw": 58.08, "density": 0.791, "cp_j_gk": 2.15}
                    },
                    "common_reagents_smiles": {
                        "water": "O",
                        "h2o": "O",
                        "ethanol": "CCO",
                        "acetone": "CC(=O)C"
                    },
                    "environment_physics": {
                        "u_val_baseline": 15.0,
                        "standard_pressure_bar": 1.0,
                        "kelvin_offset": 273.15,
                        "molar_gas_constant_R": 0.08314
                    },
                    "hazard_rules": [
                        ["Strong Oxidizer", ["permanganate", "peroxide", "nitrate", "chlorite"]],
                        ["Acid", ["sulfuric acid", "hydrochloric acid", "hcl", "nitric acid", "acetic acid", "sulfuric", "nitric"]],
                        ["Base", ["sodium hydroxide", "naoh", "potassium hydroxide", "koh", "amine", "pyridine"]],
                        ["Water Reactive", ["sodium metal", "lithium metal", "potassium metal", "butyl lithium", "grignard", "hydride"]],
                        ["Organic Solvent", ["ethanol", "acetone", "tetrahydrofuran", "thf", "chloroform", "trichloromethane"]],
                        ["Polar Organic", ["ethylene glycol", "glycerol", "dmso", "dmf"]],
                        ["Water", ["water", "dihydrogen monoxide", "h2o"]]
                    ],
                    "auto_acceleration_cap": 10.0,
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
                    "radical_stability_patterns": {
                        "AZIDE": "[N-]=[N+]=N",
                        "PEROXIDE": "[O,o]~[O,o]",
                        "SULFIDE": "[S-2]"
                    },
                    "simulation_heuristics": {
                        "autocatalytic_keywords": ["peroxide", "autocatalytic", "runaway"],
                        "explosive_keywords": ["azide", "explosive", "detonator", "tnt", "nitrate"],
                        "polymer_keywords": ["polymer", "monomer", "resin", "viscous"],
                        "catalyst_keywords": ["pd", "pt", "ni", "catalyst"],
                        "neutralization_keywords": ["acid", "hydroxide"],
                        "redox_keywords": ["oxidizer", "reducer"],
                        "bde_enthalpy_penalties": {
                            "[N]~[N]": 100.0,
                            "[O]~[O]": 200.0
                        },
                        "bde_mass_slope": 0.01
                    },
                    "kinetics_settings": {
                        "ea_baseline_kj": 70.0,
                        "log_a_baseline": 10.0,
                        "catalyst_ea_drop": 20.0,
                        "catalyst_log_a_bonus": 0.5,
                        "neutralization_ea": 30.0,
                        "neutralization_log_a": 12.0,
                        "redox_ea": 40.0,
                        "redox_log_a": 10.0,
                        "target_conversion_standard": 0.99,
                        "auto_acceleration_cap": 10.0,
                        "gas_constant_r": 0.008314,
                        "viscosity_power_law_index": 0.14,
                        "mixing_efficiency_penalty": 0.5,
                        "single_run_confidence_defaults": {"entropy": 0.5, "certainty": 0.7, "gap": 0.3, "score": 0.6},
                        "monte_carlo_settings": {
                            "mc_run_uncertainty": 0.1,
                            "ea_uncertainty_factor": 0.1,
                            "dh_uncertainty_factor": 0.05,
                            "variance_alert_threshold_c": 5.0
                        },
                        "confidence_variance_scale": 5.0,
                        "confidence_weighting": {"thermal": 0.4, "kinetic": 0.3, "gap": 0.3},
                        "critical_variance_c": 5.0,
                        "viscosity_risk_limit_pa_s": 2.0,
                        "engine_fidelity_weights": {"heuristic": 0.7, "xtb": 0.9, "ase": 0.8},
                        "safe_ice_bath_temp_c": 5.0,
                        "heat_of_neutralization_kj_mol": -57.3
                    },
                    "boiling_point_settings": {
                        "boiling_point_intercept": 100.0,
                        "boiling_point_mass_slope": 0.5,
                        "boiling_point_hetero_bonus": 20.0,
                        "boiling_points_known": {
                            "water": 100.0,
                            "ethanol": 78.0,
                            "acetone": 56.0,
                            "thf": 66.0,
                            "sulfuric acid": 337.0
                        }
                    },
                    "agent_thresholds": {
                        "activity_detector_sensitivity": 0.5,
                        "vision_confidence_default": 0.8,
                        "vlm_temperature": 0.0,
                        "vision_confidence_threshold_override": 0.4,
                        "mc_variance_threshold": 5.0,
                        "max_allowed_exotherm_c": 50.0,
                        "pressure_limit_bar": 10.0,
                        "academic_exotherm_limit_c": 10.0,
                        "veto_score_redteam": 90.0,
                        "veto_score_physics": 85.0,
                        "veto_score_synergy": 80.0,
                        "confidence_variance_coefficient": 0.1,
                        "stability_detection_threshold": 0.7,
                        "rheo_risk_threshold_pa_s": 0.1,
                        "anomaly_threshold_w": 5.0,
                        "ml_hazard_alert_threshold": 0.7,
                        "chemical_engineer_temperature": 0.0,
                        "default_budget_usd": 1.0,
                        "cost_precision": 4
                    },
                    "reasoning_weights": {
                        "physical_risk": 0.4,
                        "toxicological_risk": 0.3,
                        "regulatory_risk": 0.3
                    },
                    "arbiter_parameters": {
                        "entropy_normalization_factor": 100.0,
                        "jury_required_on_critical": True,
                        "consensus_threshold": 0.8
                    },
                    "recalibrator_parameters": {
                        "u_baseline": 15.0,
                        "learning_rate": 0.05,
                        "q_gen_w_min": 0.1,
                        "u_min": 5.0,
                        "u_max": 100.0,
                        "adjustment_log_threshold": 0.5,
                        "error_divergence_threshold": 10.0
                    },
                    "recalibration_settings": {
                        "u_baseline": 15.0,
                        "learning_rate": 0.05,
                        "q_gen_w_min": 0.1,
                        "u_min": 5.0,
                        "u_max": 100.0,
                        "adjustment_log_threshold": 0.5,
                        "error_divergence_threshold": 10.0
                    },
                    "simulation_iterations_default": 100.0,
                    "machine_learning_priors": {
                        "entropy_threshold": 0.7,
                        "score_threshold_high": 0.7
                    },
                    "scale_thresholds": {
                        "master_researcher_micro_mg": 50.0,
                        "micro_joules": 500.0,
                        "lab_joules_max": 5000.0
                    },
                    "protocol_parameters": {
                        "simulation_iterations_default": 100,
                        "default_temp_std_dev": 5.0
                    },
                    "security_parameters": {
                        "master_secret_hash": "MOCK_SECRET_2025"
                    }
                }
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.root = Path(__file__).resolve().parent.parent.parent.parent
        self.config_dir = PHYSICS_DIR
        self._load_all()
        self._initialized = True

    def _load_all(self):
        """Load all JSON modules from the physics directory."""
        # Initialize with the hardcoded baseline from __new__ if not already set
        with self._lock:
            combined_config = self._config.copy()

        if self.config_dir.exists():
            # Support both JSON and YAML
            for ext in ["*.json", "*.yaml", "*.yml"]:
                for config_file in self.config_dir.glob(ext):
                    try:
                        with open(config_file, "r", encoding="utf-8") as f:
                            if config_file.suffix in [".yaml", ".yml"]:
                                module_data = yaml.safe_load(f)
                            else:
                                module_data = json.load(f)
                                
                            if module_data:
                                combined_config = self._deep_merge(combined_config, module_data)
                            logger.info(f"Loaded physics module: {config_file.name}")
                    except Exception as e:
                        logger.error(f"Failed to load physics module {config_file.name}: {e}")
        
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
        logger.info("Hot-reloading physics modules from data/knowledge_base/physics/...")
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
