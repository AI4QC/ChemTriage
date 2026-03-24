"""xTB-based High-Fidelity Physics Solver for ChemConsensus."""

from __future__ import annotations
import asyncio
import logging
import shutil
import subprocess
import tempfile
import os
from typing import Any
try:
    from rdkit import Chem
    from rdkit.Chem import AllChem, Descriptors
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    AllChem = None
    Descriptors = None
    
from chemconsensus.tools.physics.base import BasePhysicsSolver
from chemconsensus.tools.physics.heuristic import HeuristicSolver

logger = logging.getLogger(__name__)

class XTBSolver(BasePhysicsSolver):
    """High-fidelity solver using xTB binary and MMFF94 force fields."""
    
    def __init__(self, physics_config: dict[str, Any] | None = None):
        self.xtb_path = shutil.which("xtb")
        self.physics_config = physics_config or {}
        # Delayed import to avoid circularity if any
        from chemconsensus.tools.surrogate_model import surrogate_registry
        self.surrogate = surrogate_registry.enthalpy_surrogate
        
        if self.xtb_path:
            logger.info(f"xTB binary detected at {self.xtb_path}. Enabling semi-empirical fidelity.")
        else:
            logger.info("xTB binary not found. Falling back to GNN Surrogate model for fidelity.")

    async def apredict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        return await asyncio.to_thread(self.predict_stability_score, smiles, physics_config)

    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        try:
            p_cfg = physics_config or self.physics_config
            sim_const = p_cfg.get("simulation_constants", p_cfg)
            xtb_energy = self._call_xtb(smiles, sim_const)
            
            if xtb_energy is not None:
                mol = Chem.MolFromSmiles(smiles)
                s_min = float(sim_const.get("xtb_min_stability", 0.0))
                if not mol: return s_min
                mw = Descriptors.MolWt(mol)
                
                e_slope = sim_const.get("xtb_expected_energy_slope", -1.0)
                e_ref = sim_const.get("xtb_expected_energy_mass_ref", 100.0)
                s_base = sim_const.get("xtb_stability_base", 1.0)
                s_coeff = sim_const.get("xtb_stability_penalty_coeff", 0.5)
                
                expected = -(mw / float(e_ref)) * abs(float(e_slope))
                rel_diff = (xtb_energy - expected) / abs(expected)
                stability = max(s_min, float(s_base) - max(0.0, rel_diff * float(s_coeff)))
                logger.debug(f"xTB (GFN2) Energy: {xtb_energy:.4f} Eh | Stability: {stability:.2f}")
                return stability
            
            # Fallback to MMFF94 Ensemble
            return self._predict_stability_mmff(smiles, sim_const, p_cfg)
            
        except Exception as e:
            logger.error(f"Enhanced Physics calculation failed: {e}")
            return HeuristicSolver().predict_stability_score(smiles, physics_config)

    def _predict_stability_mmff(self, smiles: str, sim_const: dict[str, Any], physics_config: dict[str, Any] | None) -> float:
        mol = Chem.MolFromSmiles(smiles)
        if not mol: return float(sim_const.get("xtb_min_stability", 0.0))
        mol = Chem.AddHs(mol)
        
        num_confs = sim_const.get("conformer_num_confs", 10)
        seed = sim_const.get("conformer_seed", 42)
        prune = sim_const.get("conformer_prune_thresh", 0.1)
        
        cids = AllChem.EmbedMultipleConformers(mol, numConfs=int(num_confs), randomSeed=int(seed), pruneRhsThresh=float(prune))
        if not cids:
            return float(sim_const.get("xtb_min_stability", 0.0))
            
        energies = []
        try:
            mp = AllChem.MMFFGetMoleculeProperties(mol)
            for cid in cids:
                ff = AllChem.MMFFGetMoleculeForceField(mol, mp, confId=cid)
                if ff:
                    ff.Minimize()
                    energies.append(ff.CalcEnergy())
        except Exception:
            energies = [float(sim_const.get("mmff_max_energy_fallback", 1000.0))]
            
        avg_energy = sum(energies) / len(energies) if energies else float(sim_const.get("mmff_max_energy_fallback", 1000.0))
        
        s_base_en = sim_const.get("mmff_strain_base_energy", 0.0)
        s_div = sim_const.get("mmff_strain_div", 100.0)
        s_max_p = sim_const.get("mmff_max_strain_penalty", 0.8)
        
        strain_penalty = min(float(s_max_p), (max(0.0, avg_energy - float(s_base_en)) / float(s_div)))
        score = 1.0 - strain_penalty
        
        # Rig strain
        ring_info = mol.GetRingInfo()
        for ring in ring_info.AtomRings():
            if len(ring) == 3: score -= float(sim_const.get("ring_3_penalty", 0.3))
            if len(ring) == 4: score -= float(sim_const.get("ring_4_penalty", 0.1))
            
        # Electronic
        num_heavy = mol.GetNumHeavyAtoms()
        if num_heavy > 0:
            num_hetero = Descriptors.NumHeteroatoms(mol)
            hetero_ratio = num_hetero / num_heavy
            if hetero_ratio > float(sim_const.get("hetero_ratio_threshold", 0.5)): 
                score -= float(sim_const.get("hetero_ratio_penalty", 0.2))
                
        # Motifs
        high_energy_motifs = sim_const.get("high_energy_motif_penalties", {})
        for smarts, penalty in high_energy_motifs.items():
            patt = Chem.MolFromSmarts(smarts)
            if patt and mol.HasSubstructMatch(patt):
                score -= float(penalty)
                
        return max(0.0, min(1.0, score))

    async def apredict_enthalpy_delta(self, equation: str) -> float:
        return await asyncio.to_thread(self.predict_enthalpy_delta, equation)

    def predict_enthalpy_delta(self, equation: str) -> float:
        try:
            if "->" not in equation:
                return HeuristicSolver().predict_enthalpy_delta(equation, self.physics_config)
                
            parts = equation.split("->")
            reactants = [p.strip().split()[-1] for p in parts[0].split("+")]
            products = [p.strip().split()[-1] for p in parts[1].split("+")]
            
            e_react = sum([self._get_energy_with_fallback(r) for r in reactants])
            e_prod = sum([self._get_energy_with_fallback(p) for p in products])
            
            # dH (Hartree) -> kJ/mol (1 Hartree = 2625.5 kJ/mol)
            # 2625.5 is a Physical Constant (Hartree to kJ/mol)
            hartree_to_kj_mol = 2625.5
            delta_h_kj = (e_prod - e_react) * hartree_to_kj_mol
            logger.debug(f"XTBSolver (with Surrogate) predicted dH_rxn: {delta_h_kj:.1f} kJ/mol")
            return delta_h_kj
            
        except Exception as e:
            logger.warning(f"XTBSolver enthalpy prediction error: {e}")
            return HeuristicSolver().predict_enthalpy_delta(equation, self.physics_config)

    def _get_energy_with_fallback(self, smiles: str) -> float:
        p_cfg = self.physics_config
        sim_const = p_cfg.get("simulation_constants", p_cfg)
        energy = self._call_xtb(smiles, sim_const)
        if energy is not None:
            return energy
        return self.surrogate.predict_total_energy(smiles)

    def _call_xtb(self, smiles: str, sim_const: dict[str, Any], attempt: int = 1) -> float | None:
        if not self.xtb_path:
            return None
        
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                mol = Chem.MolFromSmiles(smiles)
                if not mol: return None
                mol = Chem.AddHs(mol)
                seed = int(sim_const.get("conformer_seed", 42)) + attempt
                
                # Try embedding with increased patience
                params = AllChem.ETKDGv3()
                params.randomSeed = seed
                if AllChem.EmbedMolecule(mol, params) == -1:
                    # Try fallback to random coordinates if ETKDG fails
                    if AllChem.EmbedMolecule(mol, randomSeed=seed, useRandomCoords=True) == -1:
                        logger.warning(f"Failed to embed molecule: {smiles}")
                        return None
                
                # Pre-optimization with MMFF for better initial guess
                try:
                    AllChem.MMFFOptimizeMolecule(mol)
                except Exception:
                    pass
                
                xyz_path = os.path.join(tmpdir, "mol.xyz")
                Chem.MolToXYZFile(mol, xyz_path)
                
                timeout = sim_const.get("xtb_timeout_s", 30.0)
                # GFN2 is the standard, but GFN-FF can be used as a faster fallback if needed
                result = subprocess.run(
                    [self.xtb_path, xyz_path, "--gfn", "2", "--opt"], # Enabled --opt for stability
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=float(timeout)
                )
                
                if result.returncode == 0:
                    for line in result.stdout.splitlines():
                        if "| TOTAL ENERGY" in line:
                            energy = float(line.split()[-3])
                            return energy
                else:
                    logger.debug(f"xTB failed with return code {result.returncode}. Output: {result.stderr}")
                    # If optimization failed, try again without --opt if it was a convergence issue
                    if "GEOMETRY OPTIMIZATION FAILED" in result.stdout and attempt < 2:
                        return self._call_xtb(smiles, sim_const, attempt + 1)
                        
            return None
        except subprocess.TimeoutExpired:
            logger.warning(f"xTB timed out for {smiles}")
            return None
        except Exception as e:
            logger.warning(f"xTB binary call failed: {e}")
            return None

    def get_detailed_failure_context(self, smiles: str) -> dict[str, Any]:
        """Provides context for the CorrectorAgent to suggest fixes."""
        p_cfg = self.physics_config
        sim_const = p_cfg.get("simulation_constants", p_cfg)
        
        ctx = {"smiles": smiles, "failure_mode": "unknown"}
        
        mol = Chem.MolFromSmiles(smiles)
        if not mol:
            ctx["failure_mode"] = "invalid_smiles"
            return ctx
            
        if AllChem.EmbedMolecule(mol) == -1:
            ctx["failure_mode"] = "embedding_failed"
            ctx["reason"] = "Highly strained or disjointed geometry"
            return ctx
            
        # If we are here, xTB likely failed during calculation
        ctx["failure_mode"] = "calculation_error"
        ctx["suggestion"] = "Check for metal centers or hypervalent atoms not supported by GFN2"
        return ctx
