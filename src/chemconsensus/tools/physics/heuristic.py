"""Heuristic-based Physics Solver for ChemConsensus."""

from __future__ import annotations
import asyncio
import logging
from typing import Any
try:
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    Descriptors = None
from chemconsensus.tools.physics.base import BasePhysicsSolver

logger = logging.getLogger(__name__)

class HeuristicSolver(BasePhysicsSolver):
    """Legacy heuristic-based solver using RDKit and SMARTS rules."""
    
    def __init__(self, physics_config: dict[str, Any] | None = None):
        self.physics_config = physics_config or {}

    async def apredict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        return await asyncio.to_thread(self.predict_stability_score, smiles, physics_config)

    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        p_cfg = physics_config or self.physics_config
        # Support both old flat dict and new nested GlobalConfig structure
        sim_const = p_cfg.get("simulation_constants", p_cfg)
        benign_smiles = p_cfg.get("benign_whitelist") or []

        if smiles in benign_smiles:
            return 1.0

        if not RDKIT_AVAILABLE:
            logger.warning("RDKit unavailable — returning conservative stability 0.5")
            return 0.5

        mol = Chem.MolFromSmiles(smiles)
        if not mol:
            logger.warning(f"Invalid SMILES '{smiles}' — returning conservative stability 0.5")
            return 0.5
        num_atoms = mol.GetNumAtoms()
        min_atoms = int(sim_const.get("heuristic_min_atoms_for_penalty", 5))
        if num_atoms <= min_atoms: return 1.0

        num_hetero = Descriptors.NumHeteroatoms(mol)
        ratio = num_hetero / num_atoms if num_atoms > 0 else 0.0
        
        score = 1.0
        if num_atoms > min_atoms:
            score -= (ratio * float(sim_const.get("heuristic_hetero_ratio_penalty_coeff", 0.1)))
        
        energy_groups = sim_const.get("heuristic_high_energy_smarts", [])
        for pg in energy_groups:
            patt = Chem.MolFromSmarts(pg)
            if patt and mol.HasSubstructMatch(patt):
                score -= float(sim_const.get("heuristic_smarts_penalty", 0.2))
        
        return max(0.0, min(1.0, score))

    async def apredict_enthalpy_delta(self, equation: str) -> float:
        return await asyncio.to_thread(self.predict_enthalpy_delta, equation, self.physics_config)

    def predict_enthalpy_delta(self, equation: str, physics_config: dict[str, Any] | None = None) -> float:
        """Fallback to heuristic complexity model."""
        p_cfg = physics_config or self.physics_config
        sim_const = p_cfg.get("simulation_constants", p_cfg)
        
        complexity = len(equation.split("+"))
        base_dh = float(sim_const.get("heuristic_base_enthalpy_kj_mol", 0.0))
        high_energy_keywords = sim_const.get("heuristic_high_energy_keywords", [])
        penalty = float(sim_const.get("heuristic_keyword_penalty_kj_mol", 100.0))
        
        for kw in high_energy_keywords:
            if kw in equation.lower(): 
                base_dh += penalty
        return base_dh
