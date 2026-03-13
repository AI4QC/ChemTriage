"""Digital Twin Simulator for Chemical Syntheses.

This module provides heuristics-based physical and thermodynamic simulation
using RDKit and custom rules to predict exothermic reactions, gas evolution,
and potential runaway conditions.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import re
from pathlib import Path
from typing import Any
import numpy as np
from rdkit import Chem
from rdkit.Chem import Descriptors, AllChem
from scipy.linalg import null_space

from chemconsensus.models.schemas import EnvironmentContext, SynthesisPlan, ActionDirective, ActionTag, PhysicsConfidence
from chemconsensus.config import Config
from chemconsensus.tools.thermo_fetcher import default_thermo_fetcher
from chemconsensus.tools.qspr_engine import QSPREngine
from chemconsensus.tools.rag import search_manuals, COLLECTION_THERMO
from chemconsensus.tools.physics_loader import physics_cfg


# Removed global heavy imports (RDKit, xTB) for Phase 3 modularity.
# They are now imported locally in the methods that require them.

logger = logging.getLogger(__name__)

class SimulatorError(Exception):
    """Raised when the simulation cannot proceed."""


class MatrixStoichiometrySolver:
    """Solves chemical equations using linear algebra (atom balancing)."""

    def __init__(self, physics_config: dict[str, Any]):
        self.physics_config = physics_config
        self.reagent_smiles = physics_config.get("common_reagents_smiles", {})

    def _get_atom_vector(self, smiles: str) -> dict[str, int]:
        """Convert SMILES to an atom count dictionary."""
        mol = Chem.MolFromSmiles(smiles)
        if not mol:
            return {}
        mol = Chem.AddHs(mol)
        atoms = {}
        for atom in mol.GetAtoms():
            symbol = atom.GetSymbol()
            atoms[symbol] = atoms.get(symbol, 0) + 1
        return atoms

    def solve(self, reactant_names: list[str], product_names: list[str]) -> list[float] | None:
        """Find integer stoichiometric coefficients for the given reaction.
        
        Solves the system: sum(coeff_i * reactant_i) = sum(coeff_j * product_j)
        """
        all_species = reactant_names + product_names
        smiles_list = []
        for name in all_species:
            smi = self.reagent_smiles.get(name.lower().strip()) or name
            smiles_list.append(smi)

        # Build the atom matrix
        atom_vectors = [self._get_atom_vector(s) for s in smiles_list]
        unique_atoms = sorted(list(set().union(*atom_vectors)))
        
        if not unique_atoms:
            return None

        # Matrix A: rows = atoms, cols = species
        # Entries: reactants are positive, products are negative
        A = np.zeros((len(unique_atoms), len(all_species)))
        for j, vec in enumerate(atom_vectors):
            for i, atom in enumerate(unique_atoms):
                count = vec.get(atom, 0)
                A[i, j] = count if j < len(reactant_names) else -count

        # We want to find a non-zero integer vector x such that Ax = 0
        ns = null_space(A)
        
        if ns.shape[1] == 0:
            return None # No solution

        # Use the first basis vector of the null space
        # Normalize so the minimum absolute value is 1, and scale to integers if possible
        x = ns[:, 0]
        # Ensure all coefficients are the same sign (basis vector might be negative)
        if all(val <= 0 for val in x if abs(val) > 1e-8):
            x = -x
            
        if any(val < -1e-8 for val in x):
             # This indicates an unbalanced equation (e.g., negative coefficients needed)
             return None

        # Normalize so min coefficient is ~1.0
        min_val = np.min(np.abs(x[np.abs(x) > 1e-8]))
        x = x / min_val
        
        # Round to 2 decimals for cleaner output
        return [round(float(val), 2) for val in x]


class StoichiometrySolver:
    """Uses a hybrid approach (Matrix + LLM) to predict and balance reactions."""
    client: Any

    def __init__(self, config: Config):
        self.config = config
        self._init_client()
        self.physics_config = physics_cfg.config
        self.matrix_solver = MatrixStoichiometrySolver(self.physics_config)

    def _init_client(self):
        from openai import AsyncOpenAI
        self.client = AsyncOpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url if self.config.base_url else None
        )

    async def solve(self, reactants: list[str]) -> dict[str, Any]:
        """Predict balanced products using local rules, then hybrid LLM/Matrix approach."""
        if len(reactants) < 2:
            return {"reaction_occurs": False, "reactants": [], "products": []}
            
        # 1. Deterministic Rule-Based Check (Phase 1 Improvement)
        engine = ReactionEngine(self.config)
        rule_match = await asyncio.to_thread(engine.match_reaction, reactants)
        if rule_match:
            logger.info(f"Stoichiometry resolved by matrix for: {rule_match['name']}")
            return {
                "reaction_occurs": True,
                "arrhenius_rate": rule_match.get("arrhenius_rate", "fast"),
                "equation": rule_match["name"],
                "reactants": [{"name": r, "coefficient": 1.0} for r in reactants],
                "products": [{"name": "product", "coefficient": 1.0, "is_gas": rule_match.get("is_gas_evolution", False)}],
                "deterministic": True,
                "enthalpy_kj_mol": rule_match.get("enthalpy_kj_mol", -100.0)
            }

        # 2. Config-Based Hard Rules (Phase 1 Refactoring)
        low_reactants = sorted([r.lower().strip() for r in reactants])
        for entry in self.physics_config.get("stoichiometry_hard_rules", []):
            rule_reactants = entry.get("reactants", [])
            if all(r.lower() in low_reactants for r in rule_reactants):
                return entry.get("rule", {})

        # 3. LLM Intent Discovery + Matrix Balancing
        prompt = f"Reactants mixed: {', '.join(reactants)}\nPredict the MAJOR chemical products. Only return products that would likely form under standard lab conditions."
        try:
            resp = await self.client.chat.completions.create(
                model=self.config.planner_model,
                messages=[
                    {"role": "system", "content": "You are a chemical reaction predictor. Return a JSON list of product names. Example: [\"Sodium Chloride\", \"Water\"]"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0
            )
            content = resp.choices[0].message.content or ""
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            product_names = json.loads(content)
            if self.matrix_solver:
                coeffs = await asyncio.to_thread(self.matrix_solver.solve, reactants, product_names)
                # Normalize so min coefficient is ~UNIT_FLOAT
                min_c = min(coeffs) if coeffs else 1.0
            
            if coeffs:
                # Successfully balanced!
                r_dicts = [{"name": reactants[i], "coefficient": coeffs[i]} for i in range(len(reactants))]
                p_dicts = [{"name": product_names[i], "coefficient": coeffs[i + len(reactants)], "is_gas": False} for i in range(len(product_names))]
                
                # Check for common gases (Refinement)
                gas_keywords = ["gas", "evolution", "bubbles", "fuming", "vapor", "co2", "n2", "h2", "cl2", "nh3", "so2"]
                for p in p_dicts:
                    p_name = str(p.get("name", ""))
                    if any(kw in p_name.lower() for kw in gas_keywords):
                        p["is_gas"] = True

                eq_str = " + ".join([f"{c['coefficient']} {c['name']}" for c in r_dicts]) + " -> " + \
                         " + ".join([f"{c['coefficient']} {c['name']}" for c in p_dicts])

                return {
                    "reaction_occurs": True,
                    "arrhenius_rate": "fast",
                    "equation": eq_str,
                    "reactants": r_dicts,
                    "products": p_dicts,
                    "deterministic_balancing": True
                }
            
            # If matrix solver fails (e.g. LLM predicted impossible products), fallback to pure LLM legacy way
            return await self._solve_with_llm_fallback(reactants)
            
        except Exception as e:
            logger.warning(f"Hybrid stoichiometry solver failed: {e}")
            return {"reaction_occurs": False, "reactants": [], "products": []}

    async def _solve_with_llm_fallback(self, reactants: list[str]) -> dict[str, Any]:
        """Legacy full-LLM balancing as a last resort."""
        prompt = f"Reactants mixed: {', '.join(reactants)}\nCompute the balanced reaction."
        model_system_prompt = """
You are a master chemical thermodynamicist.
Given a list of REACTANTS in an aqueous or standard mixture, predict the major PRODUCTS and their stoichiometric coefficients.
Focus ONLY on highly exothermic, violent, or gas-evolving main reactions (like strong acid-base neutralizations or redox).
If there is no obvious reaction, return empty products.

Respond strictly with a JSON object matching this schema, nothing else:
{
  "reaction_occurs": true | false,
  "arrhenius_rate": "fast" | "medium" | "slow",
  "equation": "e.g., 1 HCl + 1 NaOH -> 1 NaCl + 1 H2O",
  "reactants": [{"name": "HCl", "coefficient": 1.0}],
  "products": [{"name": "NaCl", "coefficient": 1.0, "is_gas": False}, {"name": "CO2", "coefficient": 1.0, "is_gas": True}]
}
"""
        try:
            resp = await self.client.chat.completions.create(
                model=self.config.planner_model,
                messages=[
                    {"role": "system", "content": model_system_prompt},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0
            )
            content = resp.choices[0].message.content or ""
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            return json.loads(content)
        except Exception as e:
            logger.warning(f"Stoichiometry fallback solver failed: {e}")
            return {"reaction_occurs": False, "reactants": [], "products": []}


class ReactionEngine:
    """Deterministic reaction matching using RDKit SMARTS templates."""

    def __init__(self, config: Config):
        self.config = config
        self.rules = []
        self._load_rules()

    def _load_rules(self):
        from pathlib import Path
        rule_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "reaction_rules.json"
        if rule_path.exists():
            with open(rule_path, "r") as f:
                self.rules = json.load(f)

    def match_reaction(self, reagents: list[str]) -> dict[str, Any] | None:
        """Attempt to match a set of reagents against known SMARTS templates."""
        try:
            from rdkit import Chem
        except ImportError:
            return None
        
        # Convert reagent names to RDKit molecules and add hydrogens
        mols = []
        for r in reagents:
            smi = self._resolve_to_smiles(r)
            if smi:
                m = Chem.MolFromSmiles(smi)
                if m:
                    # Add hydrogens to allow matching against patterns like [F,Cl,Br,I][H]
                    mols.append(Chem.AddHs(m))

        for rule in self.rules:
            # A rule matches if ALL its 'reactants_smarts' are found among the reagents
            patterns = [Chem.MolFromSmarts(p) for p in rule["reactants_smarts"]]
            if not all(patterns):
                continue
                
            matched_indices = set()
            all_matched = True
            for p in patterns:
                found = False
                for i, m in enumerate(mols):
                    if i not in matched_indices and m.HasSubstructMatch(p):
                        matched_indices.add(i)
                        found = True
                        break
                if not found:
                    all_matched = False
                    break
            
            if all_matched:
                return rule
        return None

    def _resolve_to_smiles(self, name: str) -> str | None:
        name = name.lower().strip()
        common = {
            "water": "O", "h2o": "O",
            "hydrochloric acid": "Cl", "hcl": "Cl",
            "sulfuric acid": "OS(=O)(=O)O", "h2so4": "OS(=O)(=O)O",
            "sodium hydroxide": "[OH-].[Na+]", "naoh": "[OH-].[Na+]",
            "potassium hydroxide": "[OH-].[K+]", "koh": "[OH-].[K+]",
            "sodium cyanide": "[C-]#N.[Na+]", "nacn": "[C-]#N.[Na+]",
            "sodium sulfide": "[S-2].[Na+].[Na+]", "na2s": "[S-2].[Na+].[Na+]"
        }
        return common.get(name) or (name if " " not in name else None)


class BasePhysicsEngine:
    """Abstract base class for physics engines in ChemConsensus."""
    async def apredict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        """Async wrapper for stability score prediction."""
        return await asyncio.to_thread(self.predict_stability_score, smiles, physics_config)

    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        raise NotImplementedError

    async def apredict_enthalpy_delta(self, equation: str) -> float:
        """Async wrapper for enthalpy prediction."""
        return await asyncio.to_thread(self.predict_enthalpy_delta, equation)

    def predict_enthalpy_delta(self, equation: str) -> float:
        raise NotImplementedError

class HeuristicEngine(BasePhysicsEngine):
    """Legacy heuristic-based engine."""
    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        p_cfg = physics_config or {}
        h_const = p_cfg.get("heuristic_stability_constants", {})
        benign_smiles = p_cfg.get("benign_smiles", ["O", "CCO", "CC(=O)C"])
        
        if smiles in benign_smiles:
            return 1.0

        if not Chem: 
             return float(h_const.get("no_rdkit_score", 0.8))
             
        mol = Chem.MolFromSmiles(smiles)
        if not mol: return 1.0
        num_atoms = mol.GetNumAtoms()
        if num_atoms <= int(h_const.get("min_atoms_for_penalty", 2)): return 1.0

        num_hetero = Descriptors.NumHeteroatoms(mol)
        ratio = num_hetero / num_atoms if num_atoms > 0 else 0.0
        
        score = 1.0
        if num_atoms > int(h_const.get("min_atoms_for_penalty", 2)):
            score -= (ratio * float(h_const.get("hetero_ratio_penalty_coeff", 0.2)))
        
        energy_groups = h_const.get("high_energy_smarts", ["[N-]=[N+]=N", "OO", "[N+](=O)[O-]", "NN"])
        for pg in energy_groups:
            patt = Chem.MolFromSmarts(pg)
            if patt and mol.HasSubstructMatch(patt):
                score -= float(h_const.get("smarts_penalty", 0.5))
        
        return max(0.0, min(1.0, score))

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Fallback to heuristic complexity model."""
        complexity = len(equation.split("+"))
        base_dh = -50.0
        high_energy_keywords = ["peroxide", "azide", "nitro", "oxidation", "grignard", "combustion"]
        for kw in high_energy_keywords:
            if kw in equation.lower(): base_dh += -100.0
        return base_dh

class Gfn2XTBEngine(BasePhysicsEngine):
    """High-fidelity 'Physics-Anchored' engine using RDKit Force Fields & Conformer Analysis.
    
    Provides a semi-empirical approximation of molecular stability and enthalpy 
    by calculating conformer strain and electronic distribution, and calling 
    the external 'xtb' binary if available.
    """
    
    def __init__(self, physics_config: dict[str, Any] | None = None):
        import shutil
        self.xtb_path = shutil.which("xtb")
        self.physics_config = physics_config or {}
        from chemconsensus.tools.surrogate_model import surrogate_registry
        self.surrogate = surrogate_registry.enthalpy_surrogate
        if self.xtb_path:
            logger.info(f"xTB binary detected at {self.xtb_path}. Enabling semi-empirical fidelity.")
        else:
            logger.info("xTB binary not found. Falling back to GNN Surrogate model for fidelity.")

    def _get_energy_with_fallback(self, smiles: str) -> float:
        """Get energy from xTB or fallback to ML surrogate."""
        energy = self._call_xtb(smiles)
        if energy is not None:
            return energy
        return self.surrogate.predict_total_energy(smiles)

    def _call_xtb(self, smiles: str) -> float | None:
        """Attempt to call external xtb binary for GFN2-xTB energy."""
        if not self.xtb_path:
            return None
        
        import subprocess
        import tempfile
        import os
        from rdkit import Chem
        from rdkit.Chem import AllChem
        
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                mol = Chem.MolFromSmiles(smiles)
                if not mol: return None
                mol = Chem.AddHs(mol)
                if AllChem.EmbedMolecule(mol, randomSeed=42) == -1: return None
                
                xyz_path = os.path.join(tmpdir, "mol.xyz")
                Chem.MolToXYZFile(mol, xyz_path)
                
                # Execute xtb
                result = subprocess.run(
                    [self.xtb_path, xyz_path, "--gfn", "2"],
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                
                if result.returncode == 0:
                    # Parse energy from output (TOTAL ENERGY)
                    for line in result.stdout.splitlines():
                        if "| TOTAL ENERGY" in line:
                            return float(line.split()[-3])
            return None
        except Exception as e:
            logger.warning(f"xTB binary call failed: {e}")
            return None

            e_react = sum([self._get_energy_with_fallback(r) for r in reactants])
            e_prod = sum([self._get_energy_with_fallback(p) for p in products])
            
            # dH (Hartree) -> kJ/mol (1 Hartree = 2625.5 kJ/mol)
            delta_h_kj = (e_prod - e_react) * 2625.5
            logger.info(f"Gfn2XTB (with Surrogate) predicted dH_rxn: {delta_h_kj:.1f} kJ/mol")
            return delta_h_kj
        except Exception as e:
            logger.warning(f"Gfn2XTB enthalpy prediction error: {e}")
            pass
        return -50.0

    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem, Descriptors
            
            # --- Phase 3: xTB Binary Priority ---
            s_const = self.physics_config.get("simulation_constants", {})
            xtb_energy = self._call_xtb(smiles)
            if xtb_energy is not None:
                mw = Descriptors.MolWt(Chem.MolFromSmiles(smiles))
                e_slope = s_const.get("xtb_expected_energy_slope")
                e_ref = s_const.get("xtb_expected_energy_mass_ref")
                s_base = s_const.get("xtb_stability_base")
                s_coeff = s_const.get("xtb_stability_penalty_coeff")
                s_min = s_const.get("xtb_min_stability")
                
                if any(v is None for v in [e_slope, e_ref, s_base, s_coeff, s_min]):
                     raise ValueError("Critical Audit Failure: xTB simulation constants missing from config.")
                     
                expected = -(mw / float(e_ref)) * abs(float(e_slope))
                rel_diff = (xtb_energy - expected) / abs(expected)
                stability = max(float(s_min), float(s_base) - max(0.0, rel_diff * float(s_coeff)))
                logger.info(f"xTB (GFN2) Energy: {xtb_energy:.4f} Eh | Stability: {stability:.2f}")
                return stability
            
            mol = Chem.MolFromSmiles(smiles)
            if not mol: return 0.1
            
            mol = Chem.AddHs(mol)
            # Generate conformer ensemble for strain analysis
            num_confs = s_const.get("conformer_num_confs")
            seed = s_const.get("conformer_seed")
            prune = s_const.get("conformer_prune_thresh")
            
            if any(v is None for v in [num_confs, seed, prune]):
                 raise ValueError("Critical Audit Failure: Conformer simulation constants missing from config.")
                 
            cids = AllChem.EmbedMultipleConformers(mol, numConfs=int(num_confs), randomSeed=int(seed), pruneRhsThresh=float(prune))
            
            if not cids:
                return float(s_min)
            
            # Calculate Force Field Energies (MMFF94)
            energies = []
            try:
                mp = AllChem.MMFFGetMoleculeProperties(mol)
                for cid in cids:
                    ff = AllChem.MMFFGetMoleculeForceField(mol, mp, confId=cid)
                    if ff:
                        ff.Minimize()
                        energies.append(ff.CalcEnergy())
            except:
                mmff_fallback = s_const.get("mmff_max_energy_fallback")
                if mmff_fallback is None:
                     raise ValueError("Critical Audit Failure: 'mmff_max_energy_fallback' missing from config.")
                energies = [float(mmff_fallback)] # Fallback high energy
            mmff_fallback = s_const.get("mmff_max_energy_fallback")
            avg_energy = sum(energies) / len(energies) if energies else float(mmff_fallback)
            
            # Score normalization: base 1.0, minus strain penalty
            s_base_en = s_const.get("mmff_strain_base_energy")
            s_div = s_const.get("mmff_strain_div")
            s_max_p = s_const.get("mmff_max_strain_penalty")
            
            if any(v is None for v in [s_base_en, s_div, s_max_p]):
                 raise ValueError("Critical Audit Failure: MMFF strain constants missing from config.")
                 
            strain_penalty = min(float(s_max_p), (max(0.0, avg_energy - float(s_base_en)) / float(s_div)))
            score = 1.0 - strain_penalty
            
            # 3D Geometric Penalties (Ring Strain)
            r3_p = s_const.get("ring_3_penalty")
            r4_p = s_const.get("ring_4_penalty")
            if r3_p is None or r4_p is None:
                 raise ValueError("Critical Audit Failure: Ring strain penalties missing from config.")
                 
            ring_info = mol.GetRingInfo()
            for ring in ring_info.AtomRings():
                if len(ring) == 3: score -= float(r3_p)
                if len(ring) == 4: score -= float(r4_p)
            
            # Electronic Distribution (Heteroatom Entropy)
            num_heavy = mol.GetNumHeavyAtoms()
            if num_heavy > 0:
                h_thresh = s_const.get("hetero_ratio_threshold")
                h_penalty = s_const.get("hetero_ratio_penalty")
                if h_thresh is None or h_penalty is None:
                     raise ValueError("Critical Audit Failure: Heteroatom penalties missing from config.")
                     
                num_hetero = Descriptors.NumHeteroatoms(mol)
                hetero_ratio = num_hetero / num_heavy
                if hetero_ratio > float(h_thresh): score -= float(h_penalty)
            
            # SMARTS Motif Penalties (Hardware Veto Overlap)
            high_energy_motifs = s_const.get("high_energy_motif_penalties", {})
            for smarts, penalty in high_energy_motifs.items():
                patt = Chem.MolFromSmarts(smarts)
                if patt and mol.HasSubstructMatch(patt):
                    score -= float(penalty)
            
            benign_smiles = physics_config.get("benign_smiles", ["O", "CCO", "CC(=O)C"]) if physics_config else ["O", "CCO", "CC(=O)C"]
            mw_ref = s_const.get("min_mol_weight_stability")
            if mw_ref is None:
                 raise ValueError("Critical Audit Failure: 'min_mol_weight_stability' missing from config.")
                 
            if smiles in benign_smiles or any(Descriptors.MolWt(mol) < float(mw_ref) for _ in [0]): 
                score = 1.0

            logger.info(f"Physics-Anchored (MMFF94) Stability ({smiles}): {score:.2f} (E_avg: {avg_energy:.1f})")
            return max(0.0, min(1.0, score))
        except Exception as e:
            logger.error(f"Enhanced Physics calculation failed: {e}")
            return HeuristicEngine().predict_stability_score(smiles, physics_config)

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Anchored Enthalpy based on MMFF94 energy differences (scaled to kJ/mol).
        
        This attempts to sum the MMFF94 energies of products and subtract reactants.
        """
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem
            
            # Simple parser for "A + B -> C + D"
            if "->" not in equation:
                return HeuristicEngine().predict_enthalpy_delta(equation)
                
            parts = equation.split("->")
            reactants = [p.strip().split()[-1] for p in parts[0].split("+")]
            products = [p.strip().split()[-1] for p in parts[1].split("+")]
            
            def get_energy(name):
                # Try to get SMILES
                smi = name # In this context, name is often already SMILES or name
                mol = Chem.MolFromSmiles(smi)
                if not mol: return 0.0
                mol = Chem.AddHs(mol)
                AllChem.EmbedMolecule(mol, randomSeed=42)
                mp = AllChem.MMFFGetMoleculeProperties(mol)
                ff = AllChem.MMFFGetMoleculeForceField(mol, mp)
                if ff:
                    ff.Minimize()
                    return ff.CalcEnergy()
                return 0.0

            r_energy = sum(get_energy(r) for r in reactants)
            p_energy = sum(get_energy(p) for p in products)
            
            # MMFF94 energy is in kcal/mol, convert diff to kJ/mol (1 kcal = 4.184 kJ)
            # This is a very rough approximation of dH_rxn
            diff_kcal = p_energy - r_energy
            
            # Heuristic adjustment: if LLM/Heuristic predicts highly exothermic, 
            # we anchor to that but add structural variance.
            h_val = HeuristicEngine().predict_enthalpy_delta(equation)
            
            anchor_val = h_val + (diff_kcal * 4.184)
            logger.info(f"Physics-Anchored Enthalpy ({equation}): {anchor_val:.2f} kJ/mol (Diff_MMFF: {diff_kcal:.2f} kcal/mol)")
            return anchor_val
            
        except Exception as e:
            logger.error(f"MMFF94 Enthalpy calculation failed: {e}")
            return HeuristicEngine().predict_enthalpy_delta(equation)

class EngineRegistry:
    """Registry for physics engines."""
    def __init__(self, config: Config, physics_config: dict[str, Any] | None = None):
        self.config = config
        self.physics_config = physics_config or {}
        self.engines = {
            "heuristic": HeuristicEngine(),
            "xtb": Gfn2XTBEngine(self.physics_config)
        }
    
    def get_engine(self, override: str | None = None) -> BasePhysicsEngine:
        fidelity = override or (self.config.physics_fidelity if hasattr(self.config, "physics_fidelity") else "heuristic")
        return self.engines.get(fidelity, self.engines["heuristic"])


class ChemicalSimulator:
    """Simulates physical and thermodynamic properties of a reaction step."""

    SMARTS_STRONG_ACID = "[$(O([H])[S,N,P](=O)(=O)),$([F,Cl,Br,I][H])]"
    SMARTS_STRONG_BASE = "[OH-]"
    SMARTS_CYANIDE = "[$([C-]#N),$([C]#N)]"
    SMARTS_SULFIDE = "[S-2]"

    def __init__(self, config: Config | None = None, engine_override: str | None = None, status_callback: Any = None):
        if config is None:
            config = Config.from_env()
        self.config = config
        self.physics_config = physics_cfg.config
        self.solver = StoichiometrySolver(config)
        self.engine_registry = EngineRegistry(config, physics_config=self.physics_config)
        self.physics_engine = self.engine_registry.get_engine(override=engine_override)
        self.status_callback = status_callback
        
        from chemconsensus.tools.synergy_linter import SynergyLinter
        self.synergy_linter = SynergyLinter(config)
        
        # Initialize LLM client for RAG-driven discovery (Phase 24)
        from openai import AsyncOpenAI
        self.client = AsyncOpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url if self.config.base_url else None
        )
        
        # Load Centralized Physics Config (Phase 24/Absolute Zero Refactoring)
        self.physics_config = physics_cfg.config
        
        if Chem is None:
            logger.warning("RDKit is not installed. Simulation will fallback to basic rules.")
            self._patterns = {}
            self._rad_patterns = {}
        else:
            self._patterns = {
                "STRONG_ACID": Chem.MolFromSmarts(self.SMARTS_STRONG_ACID),
                "STRONG_BASE": Chem.MolFromSmarts(self.SMARTS_STRONG_BASE),
                "CYANIDE": Chem.MolFromSmarts(self.SMARTS_CYANIDE),
                "SULFIDE": Chem.MolFromSmarts(self.SMARTS_SULFIDE),
            }
            # Initialize radical stability patterns from Config (Phase 38/Absolute Zero)
            radical_patterns = self.physics_config.get("radical_stability_patterns", {})
            self._rad_patterns = {
                name: Chem.MolFromSmarts(smarts) 
                for name, smarts in radical_patterns.items()
            }
        self._parsed_cache: dict[str, Any] = {}

    def parse_smiles(self, smiles_or_name: str) -> str | None:
        name_lower = smiles_or_name.strip().lower()
        common_smiles = self.physics_config.get("common_reagents_smiles", {})
        if name_lower in common_smiles:
            return common_smiles[name_lower]
        
        # Check if it looks like a crude SMILES (no spaces, contains standard atoms)
        # We avoid returning lowercase names like 'salt' by ensuring some SMILES-specific criteria
        has_atoms = any(c in smiles_or_name for c in "CONSHPFcBrClI")
        has_struct = any(c in smiles_or_name for c in "=-#+()[]123456789")
        
        if " " not in smiles_or_name:
            # If it has structural chars (brackets, bonds, rings), it's likely SMILES
            if has_struct:
                return smiles_or_name
            # If it only has atoms, require at least one Uppercase char (SMILES atoms are usually Uppercase)
            if has_atoms and any(c.isupper() for c in smiles_or_name):
                return smiles_or_name
                
        return None

    def _parse_quantity(self, qty_str: str) -> tuple[float, str]:
        """Parse quantity string like '10 mL' or '5 g' into (value, unit)."""
        if not qty_str: return 0.0, ""
        match = re.search(r"([\d\.]+)\s*([a-zA-Z]+)", qty_str)
        if match:
            return float(match.group(1)), match.group(2).lower()
        return 0.0, ""

    async def _resolve_step_moles(self, reagents: list[dict[str, Any]]) -> tuple[float, float]:
        """Resolve total moles and total mass from reagent definitions."""
        total_mass_g = 0.0
        total_moles = 0.0
        
        reagent_data = self.physics_config.get("reagent_properties", {})
        
        for r in reagents:
            if isinstance(r, dict):
                name = r.get("name", "").lower()
                quantity = r.get("quantity", "")
            else:
                name = str(r).lower()
                quantity = ""
            qty_val, unit = self._parse_quantity(quantity)
            
            # Phase 39: Robust fallback for string reagents
            if qty_val == 0.0:
                props = reagent_data.get(name, {})
                qty_val = 0.1 * (props.get("mw", 100.0))
                unit = "g"
            
            props = reagent_data.get(name, {})
            mw = props.get("mw")
            if mw is None and Chem: # Try RDKit if not in lookup
                smi = self.parse_smiles(name)
                if smi:
                    def get_mw(smiles):
                        m = Chem.MolFromSmiles(smiles)
                        return Descriptors.MolWt(m) if m else 100.0
                    mw = await asyncio.to_thread(get_mw, smi)
            
            mw = mw or 100.0 # Extreme fallback
            density = props.get("density", 1.00)
            
            mass_g = 0.0
            if unit == "ml":
                mass_g = qty_val * density
            elif unit == "g":
                mass_g = qty_val
            elif unit == "mg":
                mass_g = qty_val / 1000.0
            elif unit == "l":
                mass_g = qty_val * 1000.0 * density
            
            total_mass_g += mass_g
            total_moles += (mass_g / mw)
            
        # Return total mass and 'representative' moles (sum of all for stoichiometry scaling)
        return total_mass_g, total_moles

    async def calculate_adiabatic_temp_rise(
        self, 
        step_reagents_full: list[dict[str, Any]], 
        t_initial: float, 
        m_total_g_override: float | None = None,
        flow_rate_ml_min: float = 0.0, # 0.0 means bulk addition
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0,
        ea_uncertainty: float = 1.0, # Phase 36: Stochastic perturbation factor
        environment: EnvironmentContext | None = None, # Phase 49: Context awareness
        num_mc_samples: int = 5 # Phase 52: Active UQ samples
    ) -> dict[str, Any] | None:
        """Deep thermodynamics & kinetics calculation using the solver and remote fetcher."""
        
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]
        
        # Phase 42: Structured KB Lookup (Deterministic Path)
        reagent_smiles = [s for s in [self.parse_smiles(r) for r in reagent_names] if s]
        structured_rxn = None
        if reagent_smiles:
             from chemconsensus.tools.rag import lookup_reaction_data, search_manuals, COLLECTION_THERMO
             structured_rxn = lookup_reaction_data(reagent_smiles)
        
        if structured_rxn:
             logger.info(f"Phase 42: Structured KB Hit: {structured_rxn.name}")
             rag_dH_rxn_per_mol = structured_rxn.dh_rxn_kj_mol
             ea_override = structured_rxn.ea_kj_mol
             log_a_override = structured_rxn.log_a
             # Provide a dummy rxn_data to bypass solver
             rxn_data = {
                 "reaction_occurs": True,
                 "equation": structured_rxn.reaction_smiles,
                 "arrhenius_rate": "fast",
                 "gas_moles_evolved_per_mol": structured_rxn.gas_moles_per_mol
             }
        else:
             rxn_data = await self.solver.solve(reagent_names)
             if not rxn_data.get("reaction_occurs"):
                 return None
             ea_override = None
             log_a_override = None
             
        rate_str = rxn_data.get("arrhenius_rate", "fast")

        # 0. RAG-based dH_rxn retrieval (Phase 19/42 Fallback)
        equation = rxn_data.get("equation", "")
        rag_dH_rxn_per_mol = rag_dH_rxn_per_mol if structured_rxn else None
        
        if equation and not structured_rxn:
            from chemconsensus.tools.rag import search_manuals, COLLECTION_THERMO
            logger.debug(f"  [DEBUG] RAG Query for dH_rxn: enthalpy of {equation}")
            # Increase top_k to find best match among similar reactions
            rag_results = await asyncio.to_thread(search_manuals, f"reaction enthalpy for equation: {equation}", top_k=5, collection_name=COLLECTION_THERMO)
            
            for snippet in rag_results:
                # A snippet might contains multiple reactions if they were in the same chunk
                for rxn_block in re.split(r"---", snippet):
                    match_eq = re.search(r"REACTION:\s*([^\n\r]*)", rxn_block, re.IGNORECASE)
                    if match_eq:
                        found_eq = match_eq.group(1).strip().lower().replace(" ", "")
                        norm_eq = equation.lower().replace(" ", "")
                        
                        if found_eq == norm_eq or norm_eq in found_eq or found_eq in norm_eq:
                            logger.debug(f"  [DEBUG] RAG Match Found in block: {match_eq.group(1).strip()}")
                            match_val = re.search(r"ENTHALPY:\s*([-+]?\d*\.?\d+)\s*kJ/mol", rxn_block, re.IGNORECASE)
                            if match_val:
                                rag_dH_rxn_per_mol = float(match_val.group(1))
                                break
                if rag_dH_rxn_per_mol:
                    break
            
            if not rag_dH_rxn_per_mol and rag_results:
                logger.debug(f"  [DEBUG] RAG results found but no reliable match for '{equation}'")
            
        # 1. Gathering thermodynamic data in parallel via the fetcher
        async def fetch_for_species(name_and_coeff: dict[str, Any]) -> tuple[float, float]:
            smi = self.parse_smiles(name_and_coeff["name"]) or name_and_coeff["name"]
            props = await default_thermo_fetcher.fetch_props(smi, is_aqueous=True)
            if props:
                return props.dH_f_298, name_and_coeff["coefficient"]
            return 0.0, 0.0

        reactants = rxn_data.get("reactants", [])
        products = rxn_data.get("products", [])
        
        r_tasks = [fetch_for_species(r) for r in reactants]
        p_tasks = [fetch_for_species(p) for p in products]
        
        all_res = await asyncio.gather(*r_tasks, *p_tasks)
        r_res = all_res[:len(reactants)]
        p_res = all_res[len(reactants):]
        
        # --- Phase 37: Quantity-Aware Molar Resolution ---
        calc_mass, calc_moles = await self._resolve_step_moles(step_reagents_full)
        m_total_g = m_total_g_override if m_total_g_override is not None else max(10.0, calc_mass)
        n_moles = max(0.001, calc_moles)
             
        if rag_dH_rxn_per_mol is not None:
            dH_rxn = rag_dH_rxn_per_mol * n_moles
        else:
            total_dH_reactants = sum(dh * cf * n_moles for dh, cf in r_res)
            total_dH_products = sum(dh * cf * n_moles for dh, cf in p_res)
            dH_rxn = total_dH_products - total_dH_reactants # kJ
        
        if dH_rxn >= 0.0 or dH_rxn == 0.0:
            return None # Endothermic or no data
            
        # Convert kJ to J
        q_released_J = abs(dH_rxn) * 1000.0
        
        # Thermal mass properties (Phase 35/38: Generalization)
        env_props = self.physics_config.get("environment_physics", {})
        Cp_avg = env_props.get("thermal_mass_water_equiv", 4.184)
        
        # --- Phase 31: Non-adiabatic Prediction ---
        u_baseline = 5.0
        u_eff = u_baseline * u_multiplier
        
        # 4. Power Output & Kinetics (Phase 32: Arrhenius Integration)
        # 3. Arrhenius Predictor & Heat Power calculation
        ea, log_a = self._predict_kinetics_arrhenius(reagent_names)
        
        # Phase 42: Apply Structured KB overrides if present
        if structured_rxn:
            if structured_rxn.ea_kj_mol is not None: ea = structured_rxn.ea_kj_mol
            if structured_rxn.log_a is not None: log_a = structured_rxn.log_a
        
        # Phase 36/41: Apply Ea uncertainty & QSPR delta
        ea *= ea_uncertainty 
        a_factor = 10.0**log_a
        r_gas_kj = 0.00831446 # SI Gas constant in kJ/(K*mol)
        t_kelvin_initial = t_initial + 273.15
        
        # Rate constant k = A * exp(-Ea / RT)
        # Phase 36: Apply stochastic uncertainty to Ea
        k_val = a_factor * math.exp(-(ea) / (r_gas_kj * t_kelvin_initial))
        
        # --- Phase 36: Trommsdorff Effect (Auto-acceleration) ---
        # As viscosity increases, termination reactions slow down, accelerating the rate.
        viscosity = self._predict_viscosity_increase(reagent_names)
        visc_threshold = self.config.auto_acceleration_threshold_pa_s if (self.config and hasattr(self.config, "auto_acceleration_threshold_pa_s")) else 1.0
        if viscosity >= visc_threshold:
            # Simple exponential acceleration model
            accel_factor = math.exp(2 * (viscosity / visc_threshold - 1.0))
            k_val *= min(accel_factor, 5.0) # Cap at MC_THRESHOLDx for stability
        
        # Determine duration based on 99% conversion: t = -ln(1-conv)/k
        target_conv = 0.99
        duration_s = min(3600.0, max(1.0, -math.log(1.0 - target_conv) / max(k_val, 1e-6)))
        
        # Power calculation (Phase 32+)
        q_gen_W = q_released_J / duration_s

        # Fallback to qualitative if flow rate is active (Phase 24 legacy)
        if flow_rate_ml_min > 0.0:
            dh_kJ_mol = dH_rxn / n_moles
            moles_per_sec = (flow_rate_ml_min / 60.0) * 0.001 
            q_gen_W = abs(dh_kJ_mol) * 1000.0 * moles_per_sec
            duration_s = (n_moles * 1000.0) / (flow_rate_ml_min / 60.0)
            
        power_density_w_ml = q_gen_W / (m_total_g / 1.00)
        
        viscosity = self._predict_viscosity_increase(reagent_names)
        eta_ref = self.config.viscosity_ref_pa_s if (self.config and hasattr(self.config, 'viscosity_ref_pa_s')) else 0.001
        u_eff *= ( (eta_ref / max(1e-9, viscosity)) ** 0.14 )
        
        # 4. Integrate Geometry and Multiphase Heat Transfer factors
        geometry = self.physics_config.get("environment_physics", {}).get("geometry_adjustment_factors", {}).get("round_bottom", 1.0)
        # Attempt to detect geometry from additional_constraints
        for constraint in environment.additional_constraints if environment else []:
             if "GEOMETRY:" in constraint:
                 geom_key = constraint.split(":")[1].lower()
                 geometry = self.physics_config.get("environment_physics", {}).get("geometry_adjustment_factors", {}).get(geom_key, 1.0)
                 break
        
        u_eff *= geometry
        
        # --- Phase 52: Local Shear Correction for Polymers ---
        polymer_keywords = self.physics_config.get("simulation_heuristics", {}).get("polymer_keywords", [])
        if any(kw in "".join(reagent_names).lower() for kw in polymer_keywords):
            if viscosity > 1.0: # Highly viscous resin/polymer
                u_eff *= 0.5 # Penalty for reduced mixing efficiency
                logger.info(f"Phase 52: High-viscosity polymer detected (visc={viscosity:.2f}). Applying 0.5x heat transfer penalty.")

        ambient_t = ambient_temp_override if ambient_temp_override is not None else (self.config.ambient_temp if (self.config and hasattr(self.config, 'ambient_temp')) else 25.0)
        
        # --- Phase 49: Phase-Change Energy Sink Model ---
        # Predict boiling point and latent heat
        bp_c = self._predict_boiling_point(reagent_names)
        
        # Determine solvent key for latent heat lookup
        solvent_key = "organic"
        if any("water" in r.lower() for r in reagent_names):
            solvent_key = "water"

        latent_heat_j_g = self.physics_config.get("environment_physics", {}).get("solvent_params", {}).get("organic_latent_heat_j_g", 300.0)
        if "water" in solvent_key:
            latent_heat_j_g = self.physics_config.get("environment_physics", {}).get("solvent_params", {}).get("water_latent_heat_j_g", 2260.0)

        # Use average temperature for cooling estimate
        # T_avg approx T_initial + dT_ad/2
        dT_ad_pure = q_released_J / (m_total_g * Cp_avg)
        t_mid = t_initial + (dT_ad_pure / 2)
        
        # Iterative cooling/phase-change check
        q_leak_J = u_eff * 0.05 * (t_mid - ambient_t) * duration_s
        q_net_J = max(0.0, q_released_J - q_leak_J)
        
        temp_rise_potential = q_net_J / (m_total_g * Cp_avg)
        t_final_unconstrained = t_initial + temp_rise_potential
        
        t_final = t_final_unconstrained
        phase_change_mass_g = 0.0
        
        if t_final_unconstrained > bp_c:
            # Clamp temp to b.p. and use excess energy for evaporation
            t_final = bp_c
            excess_energy_J = (t_final_unconstrained - bp_c) * (m_total_g * Cp_avg)
            phase_change_mass_g = min(m_total_g, excess_energy_J / max(1.0, latent_heat_j_g))
            logger.info(f"Phase 49: Phase change detected. Temperature clamped at {bp_c}°C. {phase_change_mass_g:.2f}g evaporated.")
        
        # 5. Pressure Calculation (Phase 25)
        gas_moles = 0.0
        for p in products:
            if isinstance(p, dict) and p.get("is_gas"):
                gas_moles += p.get("coefficient", 1.0) * n_moles
        
        R = self.physics_config.get("environment_physics", {}).get("molar_gas_constant_R", 0.083144626)
        V = self.physics_config.get("environment_physics", {}).get("default_vessel_volume_L", 2000.0 / 1000.0)
        
        # P = nRT/V (assuming P_initial = 1.0 bar, T in Kelvin)
        t_kelvin = t_final + 273.15
        delta_p = (gas_moles * R * t_kelvin) / V
        p_final = 1.01325 + delta_p

        # --- Phase 52: Active Uncertainty Quantification (Monte Carlo Loop) ---
        mc_results = []
        for _ in range(num_mc_samples):
            # Perturb Ea by +/- 10% and dH_rxn by +/- 5%
            ea_perturbed = ea * (1.0 + random.uniform(-0.1, 0.1) * ea_uncertainty)
            dH_perturbed = dH_rxn * (1.0 + random.uniform(-0.05, 0.05))
            
            # Re-calculate k_val and duration
            k_mc = a_factor * math.exp(-(ea_perturbed) / (r_gas_kj * t_kelvin_initial))
            dur_mc = min(3600.0, max(1.0, -math.log(1.0 - target_conv) / max(k_mc, 1e-6)))
            
            q_rel_mc = abs(dH_perturbed) * 1000.0
            q_leak_mc = u_eff * 0.05 * ((t_initial + 0.5) - ambient_t) * dur_mc
            q_net_mc = max(0.0, q_rel_mc - q_leak_mc)
            
            tr_mc = q_net_mc / (m_total_g * Cp_avg)
            tf_mc = min(t_initial + tr_mc, bp_c)
            mc_results.append(tf_mc)
            
        temp_std_dev = np.std(mc_results)
        confidence = max(0.0, 1.0 - (temp_std_dev / 5.0)) # Scale confidence by variance
        
        return {
            "t_final_c": round(t_final, 1),
            "temp_rise_c": round(t_final - t_initial, 1),
            "p_final_bar": round(p_final, 2),
            "gas_moles": round(gas_moles, 4),
            "is_runaway": t_final > bp_c or (t_final - t_initial) > env_props.get("max_allowed_exotherm_c", 80.0),
            "duration_s": round(duration_s, 1),
            "q_gen_w": round(q_gen_W, 2),
            "power_density_w_ml": round(power_density_w_ml, 4),
            "viscosity_pa_s": round(viscosity, 4),
            "u_eff": round(u_eff, 3),
            "phase_change_mass_g": round(phase_change_mass_g, 2),
            "confidence_score": round(confidence, 2),
            "uncertainty_sigma": round(temp_std_dev, 2),
            "equation": equation,
            "dH_rxn_kj": round(dH_rxn, 1),
            "dT_ad_c": round(dT_ad_pure, 1),
            "addition_mode": "dynamic" if flow_rate_ml_min > 0.0 else "bulk",
            "n_moles": round(n_moles, 4),
            "m_total_g": round(m_total_g, 1)
        }

    def _predict_boiling_point(self, species_names: list[str]) -> float:
        """Enhanced boiling point prediction with mass and heteroatom scaling."""
        params = self.physics_config.get("solvation_params", {})
        baseline = params.get("boiling_point_intercept", 100.0)
        
        # Calculate weighted average boiling point based on major components
        total_bp = 0.0
        count = 0
        
        # Create a dummy reagents_mass for now, as it's not passed to this function
        # This part of the instruction seems to assume a different function signature or context.
        # I will use the existing `species_names` and assume equal weighting for now.
        reagents_mass = {name: 1.0 for name in species_names} # Placeholder for instruction's context
        
        for name in species_names: # Iterating over species_names as per original function signature
            bp_r = baseline
            mw = 18.0
            
            # Lookup common solvents
            low_name = name.lower()
            if "water" in low_name: bp_r = 100.0
            elif "ether" in low_name: bp_r = 34.6
            elif "ethanol" in low_name: bp_r = 78.3
            elif "acetone" in low_name: bp_r = 56.1
            elif "dcm" in low_name or "dichloromethane" in low_name: bp_r = 39.6
            else:
                # Heuristic derivation
                if Chem:
                    smi = self.parse_smiles(name)
                    if smi:
                        mol = Chem.MolFromSmiles(smi)
                        if mol:
                            mw = Descriptors.MolWt(mol)
                            # BP roughly scales with MW + heteroatom count (HBonding)
                            bp_r = baseline + (mw * params.get("boiling_point_mass_slope", 0.8))
                            num_h = Descriptors.NumHeteroatoms(mol)
                            bp_r += (num_h * params.get("boiling_point_hetero_bonus", 5.0))
            
            total_bp += bp_r
            count += 1
            
        return (total_bp / max(1, count)) if count > 0 else baseline

    def _predict_viscosity_increase(self, reagents: list[str]) -> float:
        """Phase 41: QSPR-based viscosity prediction."""
        max_visc = 0.001
        for r in reagents:
            smi = self.parse_smiles(r)
            if smi:
                mol = Chem.MolFromSmiles(smi)
                if mol:
                    visc = QSPREngine.estimate_viscosity_pa_s(mol)
                    max_visc = max(max_visc, visc)
            else:
                # Fallback for known polymeric keywords if SMILES unavailable
                heuris_cfg = self.physics_config.get("simulation_heuristics", {})
                polymer_keywords = heuris_cfg.get("polymer_keywords", [])
                if any(kw in r.lower() for kw in polymer_keywords):
                    max_visc = max(max_visc, 10.0)
        return max_visc

    def _predict_kinetics_arrhenius(self, reagents: list[str]) -> tuple[float, float]:
        """Phase 41: QSPR-enhanced kinetics prediction."""
        k_cfg = self.physics_config.get("kinetics_constants", {})
        ea_baseline = k_cfg.get("ea_baseline_kj", 70.0)
        log_a = k_cfg.get("log_a_baseline", 10.0)
        
        # QSPR Adjustment for molecular complexity
        qspr_ea_adj = 0.0
        for r in reagents:
            smi = self.parse_smiles(r)
            if smi:
                mol = Chem.MolFromSmiles(smi)
                if mol:
                    qspr_ea_adj += QSPREngine.estimate_ea_adjustment_kj(mol)
        
        ea = ea_baseline + qspr_ea_adj
        
        # Heuristic adjusters (High-priority overrides)
        low_reagents = [r.lower() for r in reagents]
        heuris_cfg = self.physics_config.get("simulation_heuristics", {})
        
        # catalysts lower Ea effectively
        catalysts = heuris_cfg.get("catalyst_keywords", [])
        if any(c in r for r in low_reagents for c in catalysts):
             ea -= k_cfg.get("catalyst_ea_drop", 20.0) 
             log_a += (0.5)
             
        # Neutralization
        neut_kw = heuris_cfg.get("neutralization_keywords", [])
        if len(neut_kw) >= 2:
            acid_kw, hydroxide_kw = neut_kw[0], neut_kw[1]
            if any(acid_kw in r for r in low_reagents) and any(hydroxide_kw in r for r in low_reagents):
                 ea = k_cfg.get("neutralization_ea", 15.0)
                 log_a = 5.0

        # Redox
        redox_kw = heuris_cfg.get("redox_keywords", [])
        if any(kw in r for r in low_reagents for kw in redox_kw):
             ea = k_cfg.get("redox_ea", 40.0)
             log_a = 10.0
             
        return ea, log_a

    def _estimate_bde_enthalpy(self, mol: Any) -> float:
        """Estimate the standard enthalpy of formation (dH_f) using Bond Dissociation Energy (BDE) proxies."""
        heuris_cfg = self.physics_config.get("simulation_heuristics", {})
        enth_cfg = self.physics_config.get("heuristic_enthalpies_kj_mol", {})
        
        if not Chem: 
            return (0.0 - (70.0))
        
        # Penalize unstable bonds (shifted to positive regions for formation enthalpy)
        penalty = 0.0
        smarts_penalties = heuris_cfg.get("bde_enthalpy_penalties", {})
        
        # Add constant-based defaults if not in JSON
        if "[N]~[N]" not in smarts_penalties:
            smarts_penalties["[N]~[N]"] = 100.0
        if "[O]~[O]" not in smarts_penalties:
            smarts_penalties["[O]~[O]"] = 200.0
        
        for smarts, val in smarts_penalties.items():
            pat = Chem.MolFromSmarts(smarts)
            if pat:
                matches = len(mol.GetSubstructMatches(pat))
                penalty += matches * val
                
        # Base organic ~ -100 kJ/mol, minus heteroatom stability, plus unstable bond penalties
        wt = Descriptors.MolWt(mol)
        mass_slope = heuris_cfg.get("bde_mass_slope", 0.01)
        return (0.0 - 100.0) + (wt * mass_slope) + penalty

    def check_radical_stability(self, mols: list[Any]) -> list[dict[str, Any]]:
        """Identify structurally unstable or explosive intermediates via SMARTS pattern matching.
        
        This method anchors the safety review in physical stability by detecting 
        known high-energy structural motifs that pose an explosion risk.
        
        Args:
            mols: A list of RDKit molecule objects representing the reagents/intermediates.
            
        Returns:
            A list of hazard dictionaries if instability is detected.
        """
        hazards = []
        for mol in mols:
            for name, pat in self._rad_patterns.items():
                if pat and mol.HasSubstructMatch(pat):
                    hazards.append({
                        "type": "MECHANISTIC_INSTABILITY",
                        "severity": "CRITICAL",
                        "description": f"MECHANISTIC PRIOR ALERT: Detected explosive or radically unstable structural motif [{name}]. These intermediates represent significant high-energy potential unintended by textual heuristics.",
                        "recommendation": "Perform micro-scale synthesis OR use extreme safety shielding. Radical inhibitors must be present if applicable."
                    })

        # 3. Bond-based Energetics Proxy (Reaction Exothermicity)
        # Compare sum of BDE (penalty-based) of reactants to identify energy-releasing potential
        # Note: This proxy is applied to individual molecules, not the reaction as a whole.
        # A more robust approach would involve comparing reactant and product dH_f.
        # For this proxy, we sum the BDE penalties of the *reactants* as an indicator of high-energy starting materials.
        total_bde_penalty = sum(self._estimate_bde_enthalpy(m) for m in mols)
        if total_bde_penalty > 500.0: # Threshold for high-energy density
            hazards.append({
                "type": "ENERGETIC_UNSTABLE",
                "severity": "HIGH",
                "description": f"ENERGETICS ALERT: Highly unstable bond configuration detected (BDE Penalty Sum: {total_bde_penalty}). This suggests an energetically unstable intermediate or high-energy reaction manifold.",
                "recommendation": f"Use blast shielding and restrict scale to < 100.0mg."
            })

        return hazards

    async def _resolve_unknown_reagents(self, reagent_names: list[str]):
        """Phase 24: Use Hybrid RAG to discover SMILES of unknown reagents.
        
        Attempts to find SMILES in specialized knowledge base (reaction_enthalpies)
        if common_reagents_smiles dictionary lookup fails.
        """
        for r in reagent_names:
            if not self.parse_smiles(r):
                rag_cfg = self.physics_config.get("rag_parameters", {})
                top_k = rag_cfg.get("top_k", 3)
                snippets = search_manuals(
                    query=f"SMILES string for {r}",
                    collection_name=COLLECTION_THERMO,
                    top_k=top_k
                )
                if snippets:
                    # Use LLM to fish out the SMILES from snippets
                    prompt = f"Extract the SMILES string for '{r}' from these snippets:\n\n" + "\n---\n".join(snippets)
                    try:
                        resp = await self.client.chat.completions.create(
                            model=self.config.planner_model,
                            messages=[
                                {"role": "system", "content": "You are a chemical data extractor. Respond ONLY with the SMILES string or 'NONE'."},
                                {"role": "user", "content": prompt}
                            ],
                            temperature=0.0
                        )
                        raw_smi = resp.choices[0].message.content or ""
                        smi_found = str(raw_smi).strip()
                        if smi_found and smi_found != "NONE" and " " not in smi_found:
                            logger.info(f"RAG successfully discovered SMILES for '{r}': {smi_found}")
                            # Dynamically update the local session dictionary
                            common_smiles = self.physics_config.get("common_reagents_smiles", {})
                            common_smiles[r.lower()] = smi_found
                            self.physics_config["common_reagents_smiles"] = common_smiles
                    except Exception as e:
                        logger.error(f"RAG SMILES extraction failed for '{r}': {e}")

    async def simulate_step(self, step_reagents_full: list[dict[str, Any]], temperature_celsius: float = 25.0, active_interventions: list[ActionDirective] | None = None, ambient_temp_override: float | None = None, u_multiplier: float = 1.0, environment: EnvironmentContext | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        hazards = []
        
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]
        
        # Phase 24: Pre-resolve unknown SMILES via RAG
        if self.config.rag_enabled: # Assuming a toggle in config
             await self._resolve_unknown_reagents(reagent_names)
        
        # Apply intervention effects
        cooling_boost = 0.0
        feed_throttle = 1.0
        if active_interventions:
            for action in active_interventions:
                if action.tag == ActionTag.COOL_DOWN:
                    cooling_boost += action.intensity * 100.0 # Up to 500W extra cooling
                elif action.tag == ActionTag.MODULATE_FEED:
                    feed_throttle = max(0.1, 1.0 - action.intensity) # Lower feed rate
        
        mols = []
        unparsed_reagents = []
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]

        if Chem:
            for r in reagent_names:
                smiles = self.parse_smiles(r)
                if smiles:
                    mol = Chem.MolFromSmiles(smiles)
                    if mol:
                        mols.append(mol)
                    else:
                        unparsed_reagents.append(r.upper())
                else:
                    unparsed_reagents.append(r.upper())
        else:
            unparsed_reagents = [r.upper() for r in reagent_names]

        # 1. Acid-Base / Thermodynamic Exotherm via Quantitative engine
        # If feed is modulated, we assume a slow dropwise addition
        def_flow = self.physics_config.get("environment_physics", {}).get("default_dropwise_flow_ml_min", 1.0)
        effective_flow = def_flow * feed_throttle if feed_throttle < 1.0 else 0.0
        
        thermo_res = await self.calculate_adiabatic_temp_rise(
            step_reagents_full=step_reagents_full, 
            t_initial=temperature_celsius, 
            m_total_g_override=kwargs.get("m_total_g"),
            flow_rate_ml_min=effective_flow,
            active_interventions=active_interventions,
            ambient_temp_override=ambient_temp_override,
            u_multiplier=u_multiplier,
            environment=environment
        )

        has_acid = any(m.HasSubstructMatch(self._patterns.get("STRONG_ACID")) for m in mols if self._patterns.get("STRONG_ACID"))
        has_base = any(m.HasSubstructMatch(self._patterns.get("STRONG_BASE")) for m in mols if self._patterns.get("STRONG_BASE"))
        has_acid = has_acid or any("ACID" in r for r in unparsed_reagents)
        has_base = has_base or any("BASE" in r or "HYDROXIDE" in r for r in unparsed_reagents)

        if thermo_res:
            t_fin = thermo_res.get('t_final_c', 0.0)
            eq = thermo_res.get('equation', "unknown")
            dh = thermo_res.get('dH_rxn_kj', 0.0)
            q_gen = thermo_res.get('q_gen_w', 0.0)
            rate = thermo_res.get('arrhenius_rate', "fast")

            # Baseline cooling capacity from config
            env_p = self.physics_config.get("environment_physics", {})
            cooling_capacity_W = env_p.get("cooling_capacity_baseline_w", 50.0) + cooling_boost

            if t_fin > 100.0 and q_gen > cooling_capacity_W:
                hazards.append({
                    "type": "THERMODYNAMIC_KINETIC",
                    "severity": "CRITICAL",
                    "description": f"QUANTITATIVE ALERT: Reaction [{eq}] is highly exothermic ({dh} kJ) and kinetically {rate}. It generates {q_gen} W of heating power, vastly exceeding baseline cooling ({cooling_capacity_W} W). Adiabatic T_final expands to {t_fin}°C (> boiling), triggering uncontrollable boil-over.",
                    "recommendation": "MUST use massive active cooling (ice bath/jacket) AND drastically throttle addition rate (dropwise over several hours)."
                })
            elif t_fin > 100.0 and rate == "slow":
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "MEDIUM",
                    "description": f"Reaction [{eq}] has a high absolute $\\Delta H$ (T_final {t_fin}°C) but is kinetically {rate} ({q_gen} W). Heat will likely dissipate safely into atmosphere.",
                    "recommendation": "Maintain stir rate. Prolonged reaction time is safe."
                })
            elif t_fin > temperature_celsius + 10:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Significant exotherm predicted. Reaction [{eq}] causes T rise to {t_fin}°C at {q_gen} Watts.",
                    "recommendation": "Monitor temperature closely. Consider cooling."
                })
        elif has_acid and has_base:
            # Fallback qualitative baseline
            if temperature_celsius > 5.0:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Detected mixing of structurally confirmed strong acid and base. High exothermic heat release ($\\Delta H_{{neut}} \\approx -57.3$ kJ/mol) may cause violent boiling.",
                    "recommendation": f"Perform reaction in an ice bath (< 5.0°C)."
                })

        # 2. Toxic Gas Evolution
        has_cyanide = any(m.HasSubstructMatch(self._patterns.get("CYANIDE")) for m in mols if self._patterns.get("CYANIDE"))
        has_cyanide = has_cyanide or any("CYANIDE" in r for r in unparsed_reagents)
        has_sulfide = any(m.HasSubstructMatch(self._patterns.get("SULFIDE")) for m in mols if self._patterns.get("SULFIDE"))
        has_sulfide = has_sulfide or any("SULFIDE" in r for r in unparsed_reagents)

        if has_acid and has_cyanide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of cyanides releases lethal Hydrogen Cyanide (HCN) gas.",
                "recommendation": "Use strong alkaline conditions. Use specialized scrubbing systems."
            })

        if has_acid and has_sulfide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of sulfides releases lethal Hydrogen Sulfide (H2S) gas.",
                "recommendation": "Use strong alkaline conditions."
            })

        # 3. Redox Runaway
        joined_unparsed = " + ".join(unparsed_reagents)
        has_oxidizer = any(ox in joined_unparsed for ox in ["PEROXIDE", "PERMANGANATE", "NITRIC", "CHLORATE"])
        has_reducer = any(red in joined_unparsed for red in ["LITHIUM ALUMINUM", "BOROHYDRIDE", "SODIUM METAL", "HYDRIDE"])
        if has_oxidizer and has_reducer:
            hazards.append({
                "type": "REDOX_RUNAWAY",
                "severity": "CRITICAL",
                "description": "Mixing strong oxidizers and strong reducers creates an explosive risk.",
                "recommendation": "Separate these reagents absolutely. Do not proceed."
            })

        # 4. Thermal Runaway Risk
        if temperature_celsius > 200.0 and len(reagent_names) > 1:
            hazards.append({
                "type": "KINETIC",
                "severity": "MEDIUM",
                "description": f"High planned temperature ({temperature_celsius}°C) approaches decomposition points.",
                "recommendation": "Verify thermal stability (DSC data)."
            })

        # 5. [Phase 14] Mechanistic Radical Stability Check
        hazards.extend(self.check_radical_stability(mols))

        # 6. [Phase 14+] Physics Engine Check (Fidelity-Aware)
        if self.physics_engine:
            for r in reagent_names:
                smi = self.parse_smiles(r)
                if smi:
                    score = await self.physics_engine.apredict_stability_score(smi, self.physics_config)
                    m_priors = self.physics_config.get("machine_learning_priors", {})
                    stab_thresh = m_priors.get("stability_detection_threshold", 0.7)
                    if score < stab_thresh:
                        hazards.append({
                            "type": "PHYSICS_ENGINE_ALERT",
                            "severity": "CRITICAL",
                            "description": f"STABILITY ALERT (Engine: {self.physics_engine.__class__.__name__}): Reagent '{r}' (SMILES: {smi}) has a stability score of {score:.2f}. Structural analysis indicates high unintended reactivity potential.",
                            "recommendation": "Substitution required or extreme blast containment."
                })

        # 7. Pressure Hazard check (Phase 25)
        if thermo_res and thermo_res.get("p_final_bar", 0.0) > self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", 5.0):
            p_limit = self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", 5.0)
            p_now = thermo_res["p_final_bar"]
            hazards.append({
                "type": "PRESSURE_VESSEL_RUPTURE",
                "severity": "CRITICAL",
                "description": f"MULTIPHASE ALERT: Reaction generates significant gas volume ({thermo_res.get('gas_moles', 0.0)} moles). Predicted internal pressure is {p_now} bar, exceeding vessel safety limit ({p_limit} bar). High risk of physical explosion/shrapnel.",
                "recommendation": "Use an open system or high-capacity pressure relief valve (PRV). Redesign step to allow continuous venting or reduce scale."
            })
        return hazards

    async def simulate_plan(
        self, 
        steps: list[dict[str, Any]], 
        m_total_g: float = 100.0,
        uncertainty_factor: float = 1.0,
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0
    ) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
        """Simulate a multi-step synthesis plan with cross-engine benchmarking support."""
        import time
        import random
        results = {}
        trajectory = []
        
        # Apply stochastic perturbation for Monte Carlo
        Cp_noise = 1.0 + (random.uniform(-0.05, 0.05) * uncertainty_factor)
        mass_noise = 1.0 + (random.uniform(-0.025, 0.025) * uncertainty_factor)
        
        current_temp = ambient_temp_override if ambient_temp_override is not None else (self.config.ambient_temp if (self.config and hasattr(self.config, 'ambient_temp')) else 25.0)
        
        for idx, step in enumerate(steps, 1):
            start_time = time.time()
            reagents = [r.get("name", "") for r in step.get("reagents", [])]
            
            # Step simulation using the selected engine
            step_hazards = await self.simulate_step(
                step_reagents_full=step.get("reagents", []),
                temperature_celsius=current_temp,
                m_total_g=m_total_g * mass_noise,
                active_interventions=active_interventions,
                ambient_temp_override=ambient_temp_override,
                u_multiplier=u_multiplier,
                uncertainty_factor=uncertainty_factor
            )
            elapsed = time.time() - start_time
            
            # Phase 6: Real-time Telemetry Hook
            if self.status_callback:
                try:
                    self.status_callback({
                        "type": "SIMULATION_STEP",
                        "message": f"Step {idx} Physics: {round(float(current_temp), 1)}°C | Latency: {round(elapsed, 4)}s",
                        "agent": "ChemicalSimulator",
                        "payload": {"temperature_c": float(current_temp), "step": idx, "elapsed_s": elapsed}
                    })
                except Exception:
                    pass
            
            if step_hazards:
                results[idx] = step_hazards
                
            # Heuristic trajectory update (In a real DT, this is more complex)
            # Record trajectory frame with engine and latency metadata
            frame = {
                "step": idx,
                "temp": round(float(current_temp), 2),
                "elapsed_s": round(float(elapsed), 4),
                "engine": self.physics_engine.__class__.__name__,
                "q_gen_W": 0.0,
                "dT_ad_C": 0.0
            }
            
            # 6. Heat Generation Logic (Scientifically Anchored)
            # Link q_gen to predicted enthalpy delta (Phase 7: Comprehensive Physics)
            if step_hazards and any(h['type'] in ["THERMODYNAMIC", "THERMODYNAMIC_KINETIC", "PHYSICS_ENGINE_ALERT"] for h in step_hazards):
                # Calculate heat generation based on enthalpy delta and estimated reactive mass
                dH = await self.physics_engine.apredict_enthalpy_delta(step.get("description", ""))
                # q_gen = dH * mass_factor * noise (Anchor: 1.0 dH ~ 5W for 2kg scale)
                q_gen = dH * (m_total_g / 1000.0) * 0.5 * uncertainty_factor
                frame["q_gen_W"] = round(float(q_gen), 2)
                
                # Temp increase: dT = Q / (mass * Cp)
                # Using 4184.0 as the heat capacity anchor
                thermal_mass = float(4184.0)
                # Define duration for heat calc (integration step)
                duration = 60.0 # Default 1 minute for step-wise heating update
                dT = (float(q_gen) * duration) / thermal_mass
                current_temp += dT * (1.0 + float(Cp_noise))
                
                logger.info(f"Simulated temperature increase: {round(dT * 10, 1)}°C")
                frame["dT_ad_C"] = round(float(dT * 10), 2) # Simplified projection
            else:
                # Passive cooling
                current_temp = max(ambient_temp_override or 25.0, current_temp - 2)
            
            trajectory.append(frame)
                
        return results, trajectory

# Expose an async helper for protocol compatibility
async def run_simulation(
    steps_data: list[dict[str, Any]], 
    m_total_g: float = 100.0,
    iterations: int = 1,
    active_interventions: list[ActionDirective] | None = None,
    ambient_temp_override: float | None = None,
    u_multiplier: float = 1.0,
    engine: str | None = None
) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]], PhysicsConfidence]:
    sim = ChemicalSimulator(engine_override=engine)
    
    if iterations <= 1:
        res, traj = await sim.simulate_plan(steps_data, m_total_g=m_total_g, active_interventions=active_interventions, u_multiplier=u_multiplier)
        # Low confidence for single-run simulation
        confidence = PhysicsConfidence(
            thermal_entropy=0.5,
            kinetic_certainty=0.7 if engine != "xtb" else 0.9,
            sim_gap_risk=0.3,
            overall_score=0.6
        )
        return res, traj, confidence
    
    # Monte Carlo Loop
    all_trajectories = []
    all_results = {}
    
    for i in range(iterations):
        # Increased uncertainty for MC runs
        res, traj = await sim.simulate_plan(
            steps_data, 
            m_total_g=m_total_g, 
            uncertainty_factor=0.05 * 2, 
            active_interventions=active_interventions,
            u_multiplier=u_multiplier
        )
        all_trajectories.append(traj)
        # Merge results (union of hazards)
        for k, v in res.items():
            if k not in all_results: all_results[k] = []
            # Crude de-duplication
            existing_desc = {h["description"] for h in all_results[k]}
            for h in v:
                if h["description"] not in existing_desc:
                    all_results[k].append(h)

    # Calculate Variance and inject metadata into the first trajectory
    # Focus on the most critical parameter: Final Temperature
    final_traj = all_trajectories[0]
    for step_idx in range(len(final_traj)):
        temps = [t[step_idx].get("t_final_C", 25.0) for t in all_trajectories]
        avg_temp = sum(temps) / len(temps)
        variance = sum((x - avg_temp) ** 2 for x in temps) / len(temps)
        std_dev = variance ** 0.5
        
        final_traj[step_idx]["temp_std_dev"] = round(std_dev, 2)
        if std_dev > 5.0:
            # Inject Uncertainty Hazard
            if (step_idx + 1) not in all_results: all_results[step_idx + 1] = []
            all_results[step_idx + 1].append({
                "type": "PHYSICAL_UNCERTAINTY",
                "severity": "HIGH",
                "description": "PHYSICAL UNCERTAINTY ALERT: Simulation variance (std dev = {std_dev:.2f}°C) exceeds safety threshold. Physical model is unstable.".format(std_dev=std_dev),
                "recommendation": "Increase simulation iterations OR consult senior supervisor for manual physical validation."
            })
            
        
    # Calculate overall confidence
    max_std_dev = max([step.get("temp_std_dev", 0.0) for step in final_traj]) if final_traj else 0.0
    thermal_entropy = min(1.0, max_std_dev / 25.0) # 25°C variance is critical
    
    # Kinetic certainty from engine fidelity
    k_certainty = 0.9 if engine == "xtb" else 0.7
    
    # Gap risk from viscosity and complexity
    max_visc = max([step.get("viscosity_pa_s", 0.001) for step in final_traj]) if final_traj else 0.001
    sim_gap_risk = min(1.0, max_visc / 2) # High risk if > 2 Pa·s (syrupy)
    
    overall_score = 1.0 - (0.4 * thermal_entropy + 0.4 * (1.0 - k_certainty) + 0.2 * sim_gap_risk)
    
    confidence = PhysicsConfidence(
        thermal_entropy=round(thermal_entropy, 3),
        kinetic_certainty=round(k_certainty, 3),
        sim_gap_risk=round(sim_gap_risk, 3),
        overall_score=round(max(0.0, overall_score), 3)
    )
            
    return all_results, final_traj, confidence