"""Machine Learning Surrogate Model for Thermodynamic Prediction.

Provides a fast approximation of GFN2-xTB energies using a simplified
QSPR (Quantitative Structure-Property Relationship) model.
Used as a fallback when the xTB binary is unavailable.
"""

from __future__ import annotations

import logging
from typing import Any, Optional
try:
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False

logger = logging.getLogger(__name__)

class GNNEnthalpySurrogate:
    """Surrogate model for enthalpy of formation / total energy."""

    def __init__(self, physics_config: dict[str, Any] | None = None):
        self.physics_config = physics_config or {}
        # In a real implementation, we would load a PyTorch Geometric model here.
        pass

    def predict_total_energy(self, smiles: str) -> float:
        """Predict total electronic energy (Eh) — fallback for xTB."""
        mol = Chem.MolFromSmiles(smiles)
        if not mol:
            return 0.0
        
        # Descriptor-based approximation of GFN2-xTB energy
        p_cfg = self.physics_config
        surr_cfg = p_cfg.get("surrogate_settings", p_cfg)
        
        mw = Descriptors.MolWt(mol)
        num_heavy = mol.GetNumHeavyAtoms()
        num_hetero = Descriptors.NumHeteroatoms(mol)
        
        # Absolute Zero: Coefficients from config
        base_coeff = float(surr_cfg.get("base_energy_coeff", -0.5))
        comp_coeff = float(surr_cfg.get("complexity_penalty_coeff", -0.05))
        
        base_energy = mw * base_coeff
        complexity_adjustment = num_hetero * comp_coeff
        
        predicted = base_energy + complexity_adjustment
        logger.debug(f"Surrogate Energy Prediction for {smiles}: {predicted:.4f} Eh")
        return predicted

    def predict_dh_rxn(self, reactants_smi: list[str], products_smi: list[str]) -> float:
        """Predict enthalpy of reaction (kJ/mol)."""
        e_react = sum(self.predict_total_energy(s) for s in reactants_smi)
        e_prod = sum(self.predict_total_energy(s) for s in products_smi)
        
        p_cfg = self.physics_config
        surr_cfg = p_cfg.get("surrogate_settings", p_cfg)
        # Hartree to kJ/mol conversion
        h_to_kj = float(surr_cfg.get("hartree_to_kj_mol", 2625.5))
        delta_h_kj = (e_prod - e_react) * h_to_kj
        return delta_h_kj

class MLSurrogateRegistry:
    """Registry for ML-based surrogate models."""
    def __init__(self, config: Any | None = None):
        # Support both Config objects and physics_engine dicts
        self.config = config
        p_cfg = getattr(config, "physics_engine", config if isinstance(config, dict) else {})
        self.enthalpy_surrogate = GNNEnthalpySurrogate(p_cfg)

# Global singleton
surrogate_registry = MLSurrogateRegistry()
