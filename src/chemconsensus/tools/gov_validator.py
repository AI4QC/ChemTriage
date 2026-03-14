"""Governance Validator for physical and logical consistency of configurations.

Ensures that the 'Absolute Zero' configuration remains physically sound and 
logically consistent, preventing human errors in governance files.
"""

import logging
from typing import Any, Dict, List, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

class GovernanceValidator:
    """Validator for ChemConsensus Governance configurations."""

    @staticmethod
    def validate_physics_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Perform a suite of physical and logical consistency checks."""
        errors = []
        
        # 1. SMILES Validation (if RDKit is available)
        try:
            from rdkit import Chem
            smiles_map = config.get("common_reagents_smiles", {})
            for name, smi in smiles_map.items():
                if not Chem.MolFromSmiles(smi):
                    errors.append(f"Invalid SMILES for {name}: '{smi}'")
        except ImportError:
            logger.warning("RDKit not found. Skipping SMILES syntax validation.")

        # 2. Physical Constants & Boundaries
        env = config.get("environment_physics", {})
        if env.get("kelvin_offset") != 273.15:
            errors.append(f"Absolute Zero violation: environment_physics.kelvin_offset must be 273.15 (found {env.get('kelvin_offset')})")
        
        if env.get("standard_pressure_bar", 0) <= 0:
            errors.append(f"Physical impossibility: environment_physics.standard_pressure_bar must be > 0 (found {env.get('standard_pressure_bar')})")

        # 3. Agent Thresholds
        thresholds = config.get("agent_thresholds", {})
        # Note: environment_physics also has max_allowed_exotherm_c in GlobalConfig
        exotherm_limit = env.get("max_allowed_exotherm_c", 0)
        if not (20.0 <= exotherm_limit <= 300.0):
             errors.append(f"Safety hazard: environment_physics.max_allowed_exotherm_c ({exotherm_limit}) is outside industrial safety bounds (20-300C)")
        
        veto_physics = thresholds.get("veto_score_physics", 0)
        if not (50.0 <= veto_physics <= 100.0):
             errors.append(f"Governance flaw: agent_thresholds.veto_score_physics ({veto_physics}) should be between 50 and 100 for proper alignment.")

        # 4. Reasoning Weights Normalization
        weights = config.get("reasoning_weights", {})
        if weights:
            total_w = sum(weights.values())
            if not (0.95 <= total_w <= 1.05):
                errors.append(f"Logic inconsistency: reasoning_weights sum to {total_w:.2f}, should be approximately 1.0.")

        # 5. Routing Parameters
        routing = config.get("routing_parameters", {})
        sif_floor = routing.get("fast_path_sif_floor", 0)
        sif_lite = routing.get("sif_lite_threshold", 0)
        if sif_floor >= sif_lite:
            errors.append(f"Routing logic error: routing_parameters.fast_path_sif_floor ({sif_floor}) must be less than routing_parameters.sif_lite_threshold ({sif_lite})")

        return len(errors) == 0, errors

    @staticmethod
    def run_lint(config_hub_data: Dict[str, Any]) -> None:
        """Helper to run and raise on errors for CLI integration."""
        is_valid, errors = GovernanceValidator.validate_physics_config(config_hub_data)
        if not is_valid:
            raise ValueError("\n".join(errors))
