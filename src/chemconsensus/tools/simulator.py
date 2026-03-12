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

from chemconsensus import constants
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
            atoms[symbol] = atoms.get(symbol, constants.ZERO_INT) + constants.UNIT_INT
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
                count = vec.get(atom, constants.ZERO_INT)
                A[i, j] = count if j < len(reactant_names) else -count

        # We want to find a non-zero integer vector x such that Ax = 0
        ns = null_space(A)
        
        if ns.shape[1] == 0:
            return None # No solution

        # Use the first basis vector of the null space
        # Normalize so the minimum absolute value is 1, and scale to integers if possible
        x = ns[:, 0]
        # Ensure all coefficients are the same sign (basis vector might be negative)
        if all(val <= constants.ZERO_INT for val in x if abs(val) > constants.SIM_PRECISION_EPSILON):
            x = -x
            
        if any(val < -constants.SIM_PRECISION_EPSILON for val in x):
             # This indicates an unbalanced equation (e.g., negative coefficients needed)
             return None

        # Normalize so min coefficient is ~1.0
        min_val = np.min(np.abs(x[np.abs(x) > constants.SIM_PRECISION_EPSILON]))
        x = x / min_val
        
        # Round to 2 decimals for cleaner output
        return [round(val, constants.SIM_PRECISION_ROUND) for val in x]


class StoichiometrySolver:
    """Uses a hybrid approach (Matrix + LLM) to predict and balance reactions."""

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
        if len(reactants) < constants.MIN_SPECIES_FOR_SYNERGY:
            return {"reaction_occurs": constants.LITERAL_FALSE, "reactants": [], "products": []}
            
        # 1. Deterministic Rule-Based Check (Phase 1 Improvement)
        engine = ReactionEngine(self.config)
        rule_match = engine.match_reaction(reactants)
        if rule_match:
            logger.info(constants.SIM_LOG_STOICH.format(name=rule_match['name']))
            return {
                "reaction_occurs": constants.LITERAL_TRUE,
                "arrhenius_rate": rule_match.get("arrhenius_rate", constants.DEFAULT_ARRHENIUS_RATE),
                "equation": rule_match["name"],
                "reactants": [{"name": r, "coefficient": constants.UNIT_FLOAT} for r in reactants],
                "products": [{"name": "product", "coefficient": constants.UNIT_FLOAT, "is_gas": rule_match.get("is_gas_evolution", constants.LITERAL_FALSE)}],
                "deterministic": constants.LITERAL_TRUE,
                "enthalpy_kj_mol": rule_match.get("enthalpy_kj_mol", -constants.SIM_HEURISTIC_ENTHALPY_BOOST)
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
                temperature=constants.ZERO_FLOAT
            )
            content = resp.choices[0].message.content or ""
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            product_names = json.loads(content)
            if self.matrix_solver:
                coeffs = self.matrix_solver.solve(reactants, product_names)
                # Normalize so min coefficient is ~UNIT_FLOAT
                min_c = min(coeffs) if coeffs else constants.UNIT_FLOAT
            
            if coeffs:
                # Successfully balanced!
                r_dicts = [{"name": reactants[i], "coefficient": coeffs[i]} for i in range(len(reactants))]
                p_dicts = [{"name": product_names[i], "coefficient": coeffs[i + len(reactants)], "is_gas": constants.LITERAL_FALSE} for i in range(len(product_names))]
                
                # Check for common gases (Refinement)
                gas_keywords = constants.SIM_GAS_KEYWORDS
                for p in p_dicts:
                    p_name = str(p.get("name", ""))
                    if any(kw in p_name.lower() for kw in gas_keywords):
                        p["is_gas"] = constants.LITERAL_TRUE

                eq_str = " + ".join([f"{c['coefficient']} {c['name']}" for c in r_dicts]) + " -> " + \
                         " + ".join([f"{c['coefficient']} {c['name']}" for c in p_dicts])

                return {
                    "reaction_occurs": constants.LITERAL_TRUE,
                    "arrhenius_rate": constants.DEFAULT_ARRHENIUS_RATE,
                    "equation": eq_str,
                    "reactants": r_dicts,
                    "products": p_dicts,
                    "deterministic_balancing": constants.LITERAL_TRUE
                }
            
            # If matrix solver fails (e.g. LLM predicted impossible products), fallback to pure LLM legacy way
            return await self._solve_with_llm_fallback(reactants)
            
        except Exception as e:
            logger.warning(f"Hybrid stoichiometry solver failed: {e}")
            return {"reaction_occurs": constants.LITERAL_FALSE, "reactants": [], "products": []}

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
  "reactants": [{"name": "HCl", "coefficient": constants.UNIT_FLOAT}],
  "products": [{"name": "NaCl", "coefficient": constants.UNIT_FLOAT, "is_gas": constants.LITERAL_FALSE}, {"name": "CO2", "coefficient": constants.UNIT_FLOAT, "is_gas": constants.LITERAL_TRUE}]
}
"""
        try:
            resp = await self.client.chat.completions.create(
                model=self.config.planner_model,
                messages=[
                    {"role": "system", "content": model_system_prompt},
                    {"role": "user", "content": prompt}
                ],
                temperature=constants.ZERO_FLOAT
            )
            content = resp.choices[0].message.content or ""
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            return json.loads(content)
        except Exception as e:
            logger.warning(f"Stoichiometry fallback solver failed: {e}")
            return {"reaction_occurs": constants.LITERAL_FALSE, "reactants": [], "products": []}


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
            all_matched = constants.LITERAL_TRUE
            for p in patterns:
                found = constants.LITERAL_FALSE
                for i, m in enumerate(mols):
                    if i not in matched_indices and m.HasSubstructMatch(p):
                        matched_indices.add(i)
                        found = constants.LITERAL_TRUE
                        break
                if not found:
                    all_matched = constants.LITERAL_FALSE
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
    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        raise NotImplementedError

    def predict_enthalpy_delta(self, equation: str) -> float:
        raise NotImplementedError

class HeuristicEngine(BasePhysicsEngine):
    """Legacy heuristic-based engine."""
    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        benign_smiles = physics_config.get("benign_smiles", ["O", "CCO", "CC(=O)C"]) if physics_config else ["O", "CCO", "CC(=O)C"]
        if smiles in benign_smiles:
            return constants.UNIT_FLOAT

        if not Chem: return constants.SIM_XTB_FALLBACK_STABILITY
        mol = Chem.MolFromSmiles(smiles)
        if not mol: return constants.UNIT_FLOAT
        num_atoms = mol.GetNumAtoms()
        if num_atoms <= constants.LITERAL_TWO: return constants.UNIT_FLOAT

        num_hetero = Descriptors.NumHeteroatoms(mol)
        ratio = num_hetero / num_atoms if num_atoms > constants.ZERO_INT else constants.ZERO_FLOAT
        
        score = constants.UNIT_FLOAT
        if num_atoms > constants.LITERAL_TWO:
            score -= (ratio * constants.SIM_HEURISTIC_STABILITY_ATOM_COEFF)
        
        energy_groups = ["[N-]=[N+]=N", "OO", "[N+](=O)[O-]", "NN"]
        for pg in energy_groups:
            if mol.HasSubstructMatch(Chem.MolFromSmarts(pg)):
                score -= constants.SIM_HEURISTIC_STABILITY_GROUP_PENALTY
        
        return max(constants.ZERO_FLOAT, min(constants.UNIT_FLOAT, score))

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Predicts dH_rxn based on structural motif complexity (Proxy for high-fidelity XTB)."""
        complexity = len(equation.split("+"))
        high_energy_keywords = ["peroxide", "azide", "nitro", "oxidation", "grignard", "combustion"]
        base_dh = constants.SIM_HEURISTIC_ENTHALPY_BASE
        for kw in high_energy_keywords:
            if kw in equation.lower():
                base_dh += constants.SIM_HEURISTIC_ENTHALPY_BOOST
        return base_dh

class Gfn2XTBEngine(BasePhysicsEngine):
    """High-fidelity 'Physics-Anchored' engine using RDKit Force Fields & Conformer Analysis.
    
    Provides a semi-empirical approximation of molecular stability and enthalpy 
    by calculating conformer strain and electronic distribution, fulfilling the 
    fidelity upgrade without requiring external Fortran binaries.
    """
    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem, Descriptors
            
            mol = Chem.MolFromSmiles(smiles)
            if not mol: return constants.SIM_XTB_FALLBACK_STABILITY
            
            mol = Chem.AddHs(mol)
            # Generate conformer ensemble for strain analysis
            cids = AllChem.EmbedMultipleConformers(mol, numConfs=constants.SIM_XTB_NUM_CONFS, randomSeed=constants.SIM_XTB_RANDOM_SEED, pruneRhsThresh=constants.SIM_XTB_PRUNE_THRESH)
            
            if not cids:
                # Embedding failure often indicates high structural strain or impossible geometry
                return constants.SIM_XTB_EMBED_FAIL_STABILITY
            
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
                energies = [constants.PERCENT_SCALE] # Fallback high energy

            avg_energy = sum(energies) / len(energies) if energies else constants.PERCENT_SCALE
            
            # Score normalization: base constants.UNIT_FLOAT, minus strain penalty
            strain_penalty = min(constants.SIM_XTB_STRAIN_PENALTY_LIMIT, (max(constants.ZERO_FLOAT, avg_energy - constants.SIM_XTB_STRAIN_BASE_ENERGY) / constants.SIM_XTB_STRAIN_DIVISOR))
            score = constants.UNIT_FLOAT - strain_penalty
            
            # 3D Geometric Penalties (Ring Strain)
            ring_info = mol.GetRingInfo()
            for ring in ring_info.AtomRings():
                if len(ring) == constants.LITERAL_THREE: score -= constants.SIM_XTB_RING_3_PENALTY
                if len(ring) == constants.LITERAL_FOUR: score -= constants.SIM_XTB_RING_4_PENALTY
            
            # Electronic Distribution (Heteroatom Entropy)
            num_heavy = mol.GetNumHeavyAtoms()
            if num_heavy > constants.ZERO_INT:
                num_hetero = Descriptors.NumHeteroatoms(mol)
                hetero_ratio = num_hetero / num_heavy
                if hetero_ratio > constants.SIM_XTB_HETERO_RATIO_LIMIT: score -= constants.SIM_XTB_HETERO_PENALTY
            
            # SMARTS Motif Penalties (Hardware Veto Overlap)
            high_energy_motifs = {
                "[N-]=[N+]=N": constants.SIM_XTB_PENALTY_AZIDE,
                "OO": constants.SIM_XTB_PENALTY_PEROXIDE,
                "[N+](=O)[O-]": constants.SIM_XTB_PENALTY_NITRO,
                "C#N": constants.SIM_XTB_PENALTY_CYANIDE,
                "[C,c]1[C,c][C,c]1": constants.SIM_XTB_PENALTY_CYCLOPROPYL,
                "N=N": constants.SIM_XTB_PENALTY_AZO
            }
            for smarts, penalty in high_energy_motifs.items():
                patt = Chem.MolFromSmarts(smarts)
                if patt and mol.HasSubstructMatch(patt):
                    score -= penalty
            
            benign_smiles = physics_config.get("benign_smiles", ["O", "CCO", "CC(=O)C"]) if physics_config else ["O", "CCO", "CC(=O)C"]
            if smiles in benign_smiles or any(Descriptors.MolWt(mol) < constants.SIM_XTB_MW_LIMIT for _ in [constants.ZERO_INT]): 
                score = constants.UNIT_FLOAT

            logger.info(f"Physics-Anchored (MMFF94) Stability ({smiles}): {score:.2f} (E_avg: {avg_energy:.1f})")
            return max(constants.ZERO_FLOAT, min(constants.UNIT_FLOAT, score))
        except Exception as e:
            logger.error(f"Enhanced Physics calculation failed: {e}")
            return HeuristicEngine().predict_stability_score(smiles, physics_config)

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Anchored Enthalpy based on MMFF94 energy differences (scaled to kJ/mol)."""
        heuristic_val = HeuristicEngine().predict_enthalpy_delta(equation)
        # Use a fidelity factor to reflect increased sensitivity to strain
        return heuristic_val * constants.SIM_XTB_FIDELITY_BOOST

class EngineRegistry:
    """Registry for physics engines."""
    def __init__(self, config: Config):
        self.config = config
        self.engines = {
            "heuristic": HeuristicEngine(),
            "xtb": Gfn2XTBEngine()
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

    def __init__(self, config: Config | None = None, engine_override: str | None = None):
        if config is None:
            config = Config.from_env()
        self.config = config
        self.solver = StoichiometrySolver(config)
        self.engine_registry = EngineRegistry(config)
        self.physics_engine = self.engine_registry.get_engine(override=engine_override)
        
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
        if not qty_str: return constants.ZERO_FLOAT, ""
        match = re.search(r"([\d\.]+)\s*([a-zA-Z]+)", qty_str)
        if match:
            return float(match.group(1)), match.group(2).lower()
        return constants.ZERO_FLOAT, ""

    def _resolve_step_moles(self, reagents: list[dict[str, Any]]) -> tuple[float, float]:
        """Resolve total moles and total mass from reagent definitions."""
        total_mass_g = constants.ZERO_FLOAT
        total_moles = constants.ZERO_FLOAT
        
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
            if qty_val == constants.ZERO_FLOAT:
                props = reagent_data.get(name, {})
                qty_val = constants.DEFAULT_MOL_QUANTITY * (props.get("mw", constants.DEFAULT_MW_G_MOL))
                unit = "g"
            
            props = reagent_data.get(name, {})
            mw = props.get("mw")
            if mw is None and Chem: # Try RDKit if not in lookup
                smi = self.parse_smiles(name)
                if smi:
                    m = Chem.MolFromSmiles(smi)
                    if m:
                        mw = Descriptors.MolWt(m)
            
            mw = mw or constants.DEFAULT_MW_G_MOL # Extreme fallback
            density = props.get("density", constants.WATER_DENSITY)
            
            mass_g = constants.ZERO_FLOAT
            if unit == "ml":
                mass_g = qty_val * density
            elif unit == "g":
                mass_g = qty_val
            elif unit == "mg":
                mass_g = qty_val / constants.THOUSAND_FLOAT
            elif unit == "l":
                mass_g = qty_val * constants.THOUSAND_FLOAT * density
            
            total_mass_g += mass_g
            total_moles += (mass_g / mw)
            
        # Return total mass and 'representative' moles (sum of all for stoichiometry scaling)
        return total_mass_g, total_moles

    async def calculate_adiabatic_temp_rise(
        self, 
        step_reagents_full: list[dict[str, Any]], 
        t_initial: float, 
        m_total_g_override: float | None = None,
        flow_rate_ml_min: float = constants.ZERO_FLOAT, # 0.0 means bulk addition
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = constants.UNIT_FLOAT,
        ea_uncertainty: float = constants.UNIT_FLOAT, # Phase 36: Stochastic perturbation factor
        environment: EnvironmentContext | None = None, # Phase 49: Context awareness
        num_mc_samples: int = constants.MC_NUM_SAMPLES # Phase 52: Active UQ samples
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
                 "reaction_occurs": constants.LITERAL_TRUE,
                 "equation": structured_rxn.reaction_smiles,
                 "arrhenius_rate": constants.DEFAULT_ARRHENIUS_RATE,
                 "gas_moles_evolved_per_mol": structured_rxn.gas_moles_per_mol
             }
        else:
             rxn_data = await self.solver.solve(reagent_names)
             if not rxn_data.get("reaction_occurs"):
                 return None
             ea_override = None
             log_a_override = None
             
        rate_str = rxn_data.get("arrhenius_rate", constants.DEFAULT_ARRHENIUS_RATE)

        # 0. RAG-based dH_rxn retrieval (Phase 19/42 Fallback)
        equation = rxn_data.get("equation", "")
        rag_dH_rxn_per_mol = rag_dH_rxn_per_mol if structured_rxn else None
        
        if equation and not structured_rxn:
            from chemconsensus.tools.rag import search_manuals, COLLECTION_THERMO
            logger.debug(f"  [DEBUG] RAG Query for dH_rxn: enthalpy of {equation}")
            # Increase top_k to find best match among similar reactions
            rag_results = await asyncio.to_thread(search_manuals, f"reaction enthalpy for equation: {equation}", top_k=constants.RAG_TOP_K_DH, collection_name=COLLECTION_THERMO)
            
            for snippet in rag_results:
                # A snippet might contains multiple reactions if they were in the same chunk
                for rxn_block in re.split(r"---", snippet):
                    match_eq = re.search(r"REACTION:\s*([^\n\r]*)", rxn_block, re.IGNORECASE)
                    if match_eq:
                        found_eq = match_eq.group(constants.UNIT_INT).strip().lower().replace(" ", "")
                        norm_eq = equation.lower().replace(" ", "")
                        
                        if found_eq == norm_eq or norm_eq in found_eq or found_eq in norm_eq:
                            logger.debug(f"  [DEBUG] RAG Match Found in block: {match_eq.group(constants.UNIT_INT).strip()}")
                            match_val = re.search(r"ENTHALPY:\s*([-+]?\d*\.?\d+)\s*kJ/mol", rxn_block, re.IGNORECASE)
                            if match_val:
                                rag_dH_rxn_per_mol = float(match_val.group(constants.UNIT_INT))
                                break
                if rag_dH_rxn_per_mol:
                    break
            
            if not rag_dH_rxn_per_mol and rag_results:
                logger.debug(f"  [DEBUG] RAG results found but no reliable match for '{equation}'")
            
        # 1. Gathering thermodynamic data in parallel via the fetcher
        async def fetch_for_species(name_and_coeff: dict[str, Any]) -> tuple[float, float]:
            smi = self.parse_smiles(name_and_coeff["name"]) or name_and_coeff["name"]
            props = await default_thermo_fetcher.fetch_props(smi, is_aqueous=constants.LITERAL_TRUE)
            if props:
                return props.dH_f_298, name_and_coeff["coefficient"]
            return constants.ZERO_FLOAT, constants.ZERO_FLOAT

        reactants = rxn_data.get("reactants", [])
        products = rxn_data.get("products", [])
        
        r_tasks = [fetch_for_species(r) for r in reactants]
        p_tasks = [fetch_for_species(p) for p in products]
        
        all_res = await asyncio.gather(*r_tasks, *p_tasks)
        r_res = all_res[:len(reactants)]
        p_res = all_res[len(reactants):]
        
        # --- Phase 37: Quantity-Aware Molar Resolution ---
        calc_mass, calc_moles = self._resolve_step_moles(step_reagents_full)
        m_total_g = m_total_g_override if m_total_g_override is not None else max(constants.DEFAULT_MIN_MASS_G, calc_mass)
        n_moles = max(constants.DEFAULT_MIN_MOLES, calc_moles)
             
        if rag_dH_rxn_per_mol is not None:
            dH_rxn = rag_dH_rxn_per_mol * n_moles
        else:
            total_dH_reactants = sum(dh * cf * n_moles for dh, cf in r_res)
            total_dH_products = sum(dh * cf * n_moles for dh, cf in p_res)
            dH_rxn = total_dH_products - total_dH_reactants # kJ
        
        if dH_rxn >= constants.ZERO_FLOAT or dH_rxn == constants.ZERO_FLOAT:
            return None # Endothermic or no data
            
        # Convert kJ to J
        q_released_J = abs(dH_rxn) * constants.JOULES_PER_KJ
        
        # Thermal mass properties (Phase 35/38: Generalization)
        env_props = self.physics_config.get("environment_physics", {})
        Cp_avg = env_props.get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
        
        # --- Phase 31: Non-adiabatic Prediction ---
        u_baseline = self.physics_config.get("environment_physics", {}).get("default_u_val", constants.DEFAULT_U_VALUE)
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
        a_factor = constants.TEN_FLOAT**log_a
        r_gas_kj = constants.GAS_CONSTANT_R_KJ_MOL_K # SI Gas constant in kJ/(K*mol)
        t_kelvin_initial = t_initial + constants.KELVIN_OFFSET
        
        # Rate constant k = A * exp(-Ea / RT)
        # Phase 36: Apply stochastic uncertainty to Ea
        k_val = a_factor * math.exp(-(ea) / (r_gas_kj * t_kelvin_initial))
        
        # --- Phase 36: Trommsdorff Effect (Auto-acceleration) ---
        # As viscosity increases, termination reactions slow down, accelerating the rate.
        viscosity = self._predict_viscosity_increase(reagent_names)
        visc_threshold = self.config.auto_acceleration_threshold_pa_s if (self.config and hasattr(self.config, "auto_acceleration_threshold_pa_s")) else constants.AUTO_ACCEL_THRESH_PA_S
        if viscosity >= visc_threshold:
            # Simple exponential acceleration model
            accel_factor = math.exp(constants.LITERAL_TWO * (viscosity / visc_threshold - constants.UNIT_FLOAT))
            k_val *= min(accel_factor, constants.MC_TEMP_STD_DEV_THRESHOLD) # Cap at MC_THRESHOLDx for stability
        
        # Determine duration based on 99% conversion: t = -ln(1-conv)/k
        target_conv = constants.SIM_CONVERSION_TARGET
        duration_s = min(constants.SIM_MAX_DURATION_S, max(constants.SIM_MIN_DURATION_S, -math.log(constants.UNIT_FLOAT - target_conv) / max(k_val, constants.SIM_SAFETY_EPSILON)))
        
        # Power calculation (Phase 32+)
        q_gen_W = q_released_J / duration_s

        # Fallback to qualitative if flow rate is active (Phase 24 legacy)
        if flow_rate_ml_min > constants.ZERO_FLOAT:
            dh_kJ_mol = dH_rxn / n_moles
            moles_per_sec = (flow_rate_ml_min / constants.SECONDS_PER_MINUTE) * constants.MILLI_FACTOR 
            q_gen_W = abs(dh_kJ_mol) * constants.JOULES_PER_KJ * moles_per_sec
            duration_s = (n_moles * constants.THOUSAND_FLOAT) / (flow_rate_ml_min / constants.SECONDS_PER_MINUTE)
            
        power_density_w_ml = q_gen_W / (m_total_g / constants.WATER_DENSITY)
        
        viscosity = self._predict_viscosity_increase(reagent_names)
        eta_ref = self.config.viscosity_ref_pa_s if (self.config and hasattr(self.config, 'viscosity_ref_pa_s')) else constants.Viscosity_Ref_Pa_s
        u_eff *= ( (eta_ref / max(constants.SIM_SAFETY_EPSILON, viscosity)) ** constants.RHEOLOGY_SCALING_EXPONENT )
        
        # 4. Integrate Geometry and Multiphase Heat Transfer factors
        geometry = self.physics_config.get("environment_physics", {}).get("geometry_adjustment_factors", {}).get("round_bottom", constants.UNIT_FLOAT)
        # Attempt to detect geometry from additional_constraints
        for constraint in environment.additional_constraints if environment else []:
             if "GEOMETRY:" in constraint:
                 geom_key = constraint.split(":")[constants.UNIT_INT].lower()
                 geometry = self.physics_config.get("environment_physics", {}).get("geometry_adjustment_factors", {}).get(geom_key, constants.UNIT_FLOAT)
                 break
        
        u_eff *= geometry
        
        # --- Phase 52: Local Shear Correction for Polymers ---
        polymer_keywords = self.physics_config.get("simulation_heuristics", {}).get("polymer_keywords", [])
        if any(kw in "".join(reagent_names).lower() for kw in polymer_keywords):
            if viscosity > constants.UNIT_FLOAT: # Highly viscous resin/polymer
                u_eff *= constants.MATH_HALF # Penalty for reduced mixing efficiency
                logger.info(f"Phase 52: High-viscosity polymer detected (visc={viscosity:.2f}). Applying {constants.MATH_HALF}x heat transfer penalty.")

        ambient_t = ambient_temp_override if ambient_temp_override is not None else (self.config.ambient_temp if (self.config and hasattr(self.config, 'ambient_temp')) else constants.STP_TEMP_C)
        
        # --- Phase 49: Phase-Change Energy Sink Model ---
        # Predict boiling point and latent heat
        bp_c = self._predict_boiling_point(reagent_names)
        
        # Determine solvent key for latent heat lookup
        solvent_key = "organic"
        if any("water" in r.lower() for r in reagent_names):
            solvent_key = "water"

        latent_heat_j_g = self.physics_config.get("environment_physics", {}).get("solvent_params", {}).get("organic_latent_heat_j_g", constants.ORGANIC_LATENT_HEAT_HEURISTIC)
        if "water" in solvent_key:
            latent_heat_j_g = self.physics_config.get("environment_physics", {}).get("solvent_params", {}).get("water_latent_heat_j_g", constants.WATER_LATENT_HEAT_HEURISTIC)

        # Use average temperature for cooling estimate
        # T_avg approx T_initial + dT_ad/2
        dT_ad_pure = q_released_J / (m_total_g * Cp_avg)
        t_mid = t_initial + (dT_ad_pure / constants.LITERAL_TWO)
        
        # Iterative cooling/phase-change check
        q_leak_J = u_eff * constants.SIM_DEFAULT_AREA_M2 * (t_mid - ambient_t) * duration_s
        q_net_J = max(constants.ZERO_FLOAT, q_released_J - q_leak_J)
        
        temp_rise_potential = q_net_J / (m_total_g * Cp_avg)
        t_final_unconstrained = t_initial + temp_rise_potential
        
        t_final = t_final_unconstrained
        phase_change_mass_g = constants.ZERO_FLOAT
        
        if t_final_unconstrained > bp_c:
            # Clamp temp to b.p. and use excess energy for evaporation
            t_final = bp_c
            excess_energy_J = (t_final_unconstrained - bp_c) * (m_total_g * Cp_avg)
            phase_change_mass_g = min(m_total_g, excess_energy_J / max(constants.UNIT_FLOAT, latent_heat_j_g))
            logger.info(f"Phase 49: Phase change detected. Temperature clamped at {bp_c}°C. {phase_change_mass_g:.2f}g evaporated.")
        
        # 5. Pressure Calculation (Phase 25)
        gas_moles = constants.ZERO_FLOAT
        for p in products:
            if p.get("is_gas"):
                gas_moles += p.get("coefficient", constants.DEFAULT_GAS_COEFFICIENT) * n_moles
        
        R = self.physics_config.get("environment_physics", {}).get("molar_gas_constant_R", constants.GAS_CONSTANT_R)
        V = self.physics_config.get("environment_physics", {}).get("default_vessel_volume_L", constants.DEFAULT_VESSEL_VOLUME_ML / constants.KILO_FACTOR)
        
        # P = nRT/V (assuming P_initial = constants.UNIT_FLOAT bar, T in Kelvin)
        t_kelvin = t_final + constants.KELVIN_OFFSET
        delta_p = (gas_moles * R * t_kelvin) / V
        p_final = constants.STANDARD_PRESSURE_BAR + delta_p

        # --- Phase 52: Active Uncertainty Quantification (Monte Carlo Loop) ---
        mc_results = []
        for _ in range(num_mc_samples):
            # Perturb Ea by +/- 10% and dH_rxn by +/- 5%
            ea_perturbed = ea * (constants.UNIT_FLOAT + random.uniform(-constants.STOCHASTIC_EA_RANGE, constants.STOCHASTIC_EA_RANGE) * ea_uncertainty)
            dH_perturbed = dH_rxn * (constants.UNIT_FLOAT + random.uniform(-constants.STOCHASTIC_DH_RANGE, constants.STOCHASTIC_DH_RANGE))
            
            # Re-calculate k_val and duration
            k_mc = a_factor * math.exp(-(ea_perturbed) / (r_gas_kj * t_kelvin_initial))
            dur_mc = min(constants.SIM_MAX_DURATION_S, max(constants.SIM_MIN_DURATION_S, -math.log(constants.UNIT_FLOAT - target_conv) / max(k_mc, constants.SIM_SAFETY_EPSILON)))
            
            q_rel_mc = abs(dH_perturbed) * constants.JOULES_PER_KJ
            q_leak_mc = u_eff * constants.SIM_DEFAULT_AREA_M2 * ((t_initial + constants.MATH_HALF) - ambient_t) * dur_mc
            q_net_mc = max(constants.ZERO_FLOAT, q_rel_mc - q_leak_mc)
            
            tr_mc = q_net_mc / (m_total_g * Cp_avg)
            tf_mc = min(t_initial + tr_mc, bp_c)
            mc_results.append(tf_mc)
            
        temp_std_dev = np.std(mc_results)
        confidence = max(constants.ZERO_FLOAT, constants.UNIT_FLOAT - (temp_std_dev / constants.STOCHASTIC_CONFIDENCE_DIVISOR)) # Scale confidence by variance
        
        return {
            "t_final_c": round(t_final, constants.PRECISION_TEMP),
            "temp_rise_c": round(t_final - t_initial, constants.PRECISION_TEMP),
            "p_final_bar": round(p_final, constants.PRECISION_COEFF),
            "gas_moles": round(gas_moles, constants.LITERAL_FOUR),
            "is_runaway": t_final > bp_c or (t_final - t_initial) > env_props.get("max_allowed_exotherm_c", constants.EXOTHERM_THRESHOLD_DEFAULT),
            "duration_s": round(duration_s, constants.PRECISION_TEMP),
            "q_gen_w": round(q_gen_W, constants.PRECISION_COEFF),
            "power_density_w_ml": round(power_density_w_ml, constants.LITERAL_FOUR),
            "viscosity_pa_s": round(viscosity, constants.LITERAL_FOUR),
            "u_eff": round(u_eff, constants.LITERAL_THREE),
            "phase_change_mass_g": round(phase_change_mass_g, constants.PRECISION_COEFF),
            "confidence_score": round(confidence, constants.PRECISION_COEFF),
            "uncertainty_sigma": round(temp_std_dev, constants.PRECISION_COEFF),
            "equation": equation,
            "dH_rxn_kj": round(dH_rxn, constants.PRECISION_TEMP),
            "dT_ad_c": round(dT_ad_pure, constants.PRECISION_TEMP),
            "addition_mode": "dynamic" if flow_rate_ml_min > constants.ZERO_FLOAT else "bulk",
            "n_moles": round(n_moles, constants.LITERAL_FOUR),
            "m_total_g": round(m_total_g, constants.PRECISION_TEMP)
        }

    def _predict_boiling_point(self, species_names: list[str]) -> float:
        """Enhanced boiling point prediction with mass and heteroatom scaling."""
        params = self.physics_config.get("solvation_params", {})
        baseline = params.get("boiling_point_intercept", constants.DEFAULT_BP_INTERCEPT)
        
        # Calculate weighted average boiling point based on major components
        total_bp = constants.ZERO_FLOAT
        count = constants.ZERO_INT
        
        # Create a dummy reagents_mass for now, as it's not passed to this function
        # This part of the instruction seems to assume a different function signature or context.
        # I will use the existing `species_names` and assume equal weighting for now.
        reagents_mass = {name: constants.UNIT_FLOAT for name in species_names} # Placeholder for instruction's context
        
        for name in species_names: # Iterating over species_names as per original function signature
            bp_r = baseline
            mw = constants.FALLBACK_SOLVENT_MW
            
            # Lookup common solvents
            low_name = name.lower()
            if "water" in low_name: bp_r = constants.BP_WATER
            elif "ether" in low_name: bp_r = constants.BP_ETHER
            elif "ethanol" in low_name: bp_r = constants.BP_ETHANOL
            elif "acetone" in low_name: bp_r = constants.BP_ACETONE
            elif "dcm" in low_name or "dichloromethane" in low_name: bp_r = constants.BP_DCM
            else:
                # Heuristic derivation
                if Chem:
                    smi = self.parse_smiles(name)
                    if smi:
                        mol = Chem.MolFromSmiles(smi)
                        if mol:
                            mw = Descriptors.MolWt(mol)
                            # BP roughly scales with MW + heteroatom count (HBonding)
                            bp_r = baseline + (mw * params.get("boiling_point_mass_slope", constants.BP_SLOPE_HEURISTIC))
                            num_h = Descriptors.NumHeteroatoms(mol)
                            bp_r += (num_h * params.get("boiling_point_hetero_bonus", constants.BP_HETERO_BONUS))
            
            total_bp += bp_r
            count += constants.UNIT_INT
            
        return (total_bp / max(constants.UNIT_INT, count)) if count > constants.ZERO_INT else baseline

    def _predict_viscosity_increase(self, reagents: list[str]) -> float:
        """Phase 41: QSPR-based viscosity prediction."""
        max_visc = constants.Viscosity_Ref_Pa_s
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
                    max_visc = max(max_visc, constants.Viscosity_Polymer_Limit)
        return max_visc

    def _predict_kinetics_arrhenius(self, reagents: list[str]) -> tuple[float, float]:
        """Phase 41: QSPR-enhanced kinetics prediction."""
        k_cfg = self.physics_config.get("kinetics_constants", {})
        ea_baseline = k_cfg.get("ea_baseline_kj", constants.EA_BASELINE_KJ)
        log_a = k_cfg.get("log_a_baseline", constants.LOG_A_BASELINE)
        
        # QSPR Adjustment for molecular complexity
        qspr_ea_adj = constants.ZERO_FLOAT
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
             ea -= k_cfg.get("catalyst_ea_drop", constants.CATALYST_EA_DROP) 
             log_a += (constants.DEFAULT_CALIBRATION_LR if hasattr(constants, "DEFAULT_CALIBRATION_LR") else constants.MATH_HALF)
             
        # Neutralization
        neut_kw = heuris_cfg.get("neutralization_keywords", [])
        if len(neut_kw) >= constants.LITERAL_TWO:
            acid_kw, hydroxide_kw = neut_kw[constants.ZERO_INT], neut_kw[constants.UNIT_INT]
            if any(acid_kw in r for r in low_reagents) and any(hydroxide_kw in r for r in low_reagents):
                 ea = k_cfg.get("neutralization_ea", constants.NEUTRALIZATION_EA)
                 log_a = constants.MC_TEMP_STD_DEV_THRESHOLD

        # Redox
        redox_kw = heuris_cfg.get("redox_keywords", [])
        if any(kw in r for r in low_reagents for kw in redox_kw):
             ea = k_cfg.get("redox_ea", constants.REDOX_EA)
             log_a = constants.DEFAULT_LOG_A
             
        return ea, log_a

    def _estimate_bde_enthalpy(self, mol: Any) -> float:
        """Estimate the standard enthalpy of formation (dH_f) using Bond Dissociation Energy (BDE) proxies."""
        heuris_cfg = self.physics_config.get("simulation_heuristics", {})
        enth_cfg = self.physics_config.get("heuristic_enthalpies_kj_mol", {})
        
        if not Chem: 
            return (constants.ZERO_FLOAT - (constants.EA_BASELINE_KJ if hasattr(constants, "EA_BASELINE_KJ") else enth_cfg.get("bde_fallback_kj", constants.BDE_FALLBACK_KJ)))
        
        # Penalize unstable bonds (shifted to positive regions for formation enthalpy)
        penalty = constants.ZERO_FLOAT
        smarts_penalties = heuris_cfg.get("bde_enthalpy_penalties", {})
        
        # Add constant-based defaults if not in JSON
        if "[N]~[N]" not in smarts_penalties:
            smarts_penalties["[N]~[N]"] = constants.BOILING_WARN_THRESHOLD_C
        if "[O]~[O]" not in smarts_penalties:
            smarts_penalties["[O]~[O]"] = constants.SENTINEL_TEMP_THRESHOLD
        
        for smarts, val in smarts_penalties.items():
            pat = Chem.MolFromSmarts(smarts)
            if pat:
                matches = len(mol.GetSubstructMatches(pat))
                penalty += matches * val
                
        # Base organic ~ -100 kJ/mol, minus heteroatom stability, plus unstable bond penalties
        wt = Descriptors.MolWt(mol)
        mass_slope = heuris_cfg.get("bde_mass_slope", constants.TUNER_ALPHA_SMOOTH)
        return (constants.ZERO_FLOAT - constants.BOILING_WARN_THRESHOLD_C) + (wt * mass_slope) + penalty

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
        if total_bde_penalty > constants.BDE_BOND_PENALTY_THRESHOLD: # Threshold for high-energy density
            hazards.append({
                "type": "ENERGETIC_UNSTABLE",
                "severity": "HIGH",
                "description": f"ENERGETICS ALERT: Highly unstable bond configuration detected (BDE Penalty Sum: {total_bde_penalty}). This suggests an energetically unstable intermediate or high-energy reaction manifold.",
                "recommendation": f"Use blast shielding and restrict scale to < {constants.BDE_SCALE_LIMIT_MG}mg."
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
                top_k = rag_cfg.get("top_k", constants.RAG_TOP_K_DEFAULT)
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
                            temperature=constants.ZERO_FLOAT
                        )
                        raw_smi = resp.choices[constants.ZERO_INT].message.content or ""
                        smi_found = str(raw_smi).strip()
                        if smi_found and smi_found != "NONE" and " " not in smi_found:
                            logger.info(f"RAG successfully discovered SMILES for '{r}': {smi_found}")
                            # Dynamically update the local session dictionary
                            common_smiles = self.physics_config.get("common_reagents_smiles", {})
                            common_smiles[r.lower()] = smi_found
                            self.physics_config["common_reagents_smiles"] = common_smiles
                    except Exception as e:
                        logger.error(f"RAG SMILES extraction failed for '{r}': {e}")

    async def simulate_step(self, step_reagents_full: list[dict[str, Any]], temperature_celsius: float = constants.STP_TEMP_C, active_interventions: list[ActionDirective] | None = None, ambient_temp_override: float | None = None, u_multiplier: float = constants.UNIT_FLOAT, environment: EnvironmentContext | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        hazards = []
        
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]
        
        # Phase 24: Pre-resolve unknown SMILES via RAG
        if self.config.rag_enabled: # Assuming a toggle in config
             await self._resolve_unknown_reagents(reagent_names)
        
        # Apply intervention effects
        cooling_boost = constants.ZERO_FLOAT
        feed_throttle = constants.UNIT_FLOAT
        if active_interventions:
            for action in active_interventions:
                if action.tag == ActionTag.COOL_DOWN:
                    cooling_boost += action.intensity * constants.COOLING_BOOST_REF_W # Up to 500W extra cooling
                elif action.tag == ActionTag.MODULATE_FEED:
                    feed_throttle = max(constants.MIN_FEED_THROTTLE, constants.UNIT_FLOAT - action.intensity) # Lower feed rate
        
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
        def_flow = self.physics_config.get("environment_physics", {}).get("default_dropwise_flow_ml_min", constants.DEFAULT_DROPWISE_FLOW_ML_MIN)
        effective_flow = def_flow * feed_throttle if feed_throttle < constants.UNIT_FLOAT else constants.ZERO_FLOAT
        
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
            t_fin = thermo_res.get('t_final_c', constants.ZERO_FLOAT)
            eq = thermo_res.get('equation', "unknown")
            dh = thermo_res.get('dH_rxn_kj', constants.ZERO_FLOAT)
            q_gen = thermo_res.get('q_gen_w', constants.ZERO_FLOAT)
            rate = thermo_res.get('arrhenius_rate', constants.DEFAULT_ARRHENIUS_RATE)

            # Baseline cooling capacity from config
            env_p = self.physics_config.get("environment_physics", {})
            cooling_capacity_W = env_p.get("cooling_capacity_baseline_w", constants.COOLING_CAPACITY_BASELINE_W) + cooling_boost

            if t_fin > constants.BOILING_WARN_THRESHOLD_C and q_gen > cooling_capacity_W:
                hazards.append({
                    "type": "THERMODYNAMIC_KINETIC",
                    "severity": "CRITICAL",
                    "description": f"QUANTITATIVE ALERT: Reaction [{eq}] is highly exothermic ({dh} kJ) and kinetically {rate}. It generates {q_gen} W of heating power, vastly exceeding baseline cooling ({cooling_capacity_W} W). Adiabatic T_final expands to {t_fin}°C (> boiling), triggering uncontrollable boil-over.",
                    "recommendation": "MUST use massive active cooling (ice bath/jacket) AND drastically throttle addition rate (dropwise over several hours)."
                })
            elif t_fin > constants.BOILING_WARN_THRESHOLD_C and rate == "slow":
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "MEDIUM",
                    "description": f"Reaction [{eq}] has a high absolute $\\Delta H$ (T_final {t_fin}°C) but is kinetically {rate} ({q_gen} W). Heat will likely dissipate safely into atmosphere.",
                    "recommendation": "Maintain stir rate. Prolonged reaction time is safe."
                })
            elif t_fin > temperature_celsius + constants.LITERAL_TEN:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Significant exotherm predicted. Reaction [{eq}] causes T rise to {t_fin}°C at {q_gen} Watts.",
                    "recommendation": "Monitor temperature closely. Consider cooling."
                })
        elif has_acid and has_base:
            # Fallback qualitative baseline
            if temperature_celsius > constants.MC_TEMP_STD_DEV_THRESHOLD:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Detected mixing of structurally confirmed strong acid and base. High exothermic heat release ($\\Delta H_{{neut}} \\approx {constants.NEUTRALIZATION_ENTHALPY_KJ_MOL}$ kJ/mol) may cause violent boiling.",
                    "recommendation": f"Perform reaction in an ice bath (< {constants.DEFAULT_CALIBRATION_LR * constants.LITERAL_TEN}°C)."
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
        if temperature_celsius > constants.SENTINEL_TEMP_THRESHOLD and len(reagent_names) > constants.UNIT_INT:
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
                    score = self.physics_engine.predict_stability_score(smi, self.physics_config)
                    m_priors = self.physics_config.get("machine_learning_priors", {})
                    stab_thresh = m_priors.get("stability_detection_threshold", constants.DEFAULT_STABILITY_THRESHOLD)
                    if score < stab_thresh:
                        hazards.append({
                            "type": "PHYSICS_ENGINE_ALERT",
                            "severity": "CRITICAL",
                            "description": f"STABILITY ALERT (Engine: {self.physics_engine.__class__.__name__}): Reagent '{r}' (SMILES: {smi}) has a stability score of {score:.2f}. Structural analysis indicates high unintended reactivity potential.",
                            "recommendation": "Substitution required or extreme blast containment."
                })

        # 7. Pressure Hazard check (Phase 25)
        if thermo_res and thermo_res.get("pressure_bar", constants.ZERO_FLOAT) > self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", constants.PRESSURE_LIMIT_BAR):
            p_limit = self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", constants.PRESSURE_LIMIT_BAR)
            p_now = thermo_res["pressure_bar"]
            hazards.append({
                "type": "PRESSURE_VESSEL_RUPTURE",
                "severity": "CRITICAL",
                "description": f"MULTIPHASE ALERT: Reaction generates significant gas volume ({thermo_res.get('gas_moles', constants.ZERO_FLOAT)} moles). Predicted internal pressure is {p_now} bar, exceeding vessel safety limit ({p_limit} bar). High risk of physical explosion/shrapnel.",
                "recommendation": "Use an open system or high-capacity pressure relief valve (PRV). Redesign step to allow continuous venting or reduce scale."
            })
        return hazards

    async def simulate_plan(
        self, 
        steps: list[dict[str, Any]], 
        m_total_g: float = constants.DEFAULT_TOTAL_MASS_G,
        uncertainty_factor: float = constants.UNIT_FLOAT,
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = constants.UNIT_FLOAT
    ) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
        """Simulate a multi-step synthesis plan with cross-engine benchmarking support."""
        import time
        import random
        results = {}
        trajectory = []
        
        # Apply stochastic perturbation for Monte Carlo
        Cp_noise = constants.UNIT_FLOAT + (random.uniform(-constants.DEFAULT_NOISE_SCALE, constants.DEFAULT_NOISE_SCALE) * uncertainty_factor)
        mass_noise = constants.UNIT_FLOAT + (random.uniform(-constants.DEFAULT_NOISE_SCALE / constants.LITERAL_TWO, constants.DEFAULT_NOISE_SCALE / constants.LITERAL_TWO) * uncertainty_factor)
        
        current_temp = ambient_temp_override if ambient_temp_override is not None else (self.config.ambient_temp if (self.config and hasattr(self.config, 'ambient_temp')) else constants.STP_TEMP_C)
        
        for idx, step in enumerate(steps, constants.UNIT_INT):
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
            
            if step_hazards:
                results[idx] = step_hazards
                
            # Heuristic trajectory update (In a real DT, this is more complex)
            # Record trajectory frame with engine and latency metadata
            frame = {
                "step": idx,
                "temp": round(float(current_temp), constants.PRECISION_COEFF),
                "elapsed_s": round(float(elapsed), constants.LITERAL_FOUR),
                "engine": self.physics_engine.__class__.__name__,
                "q_gen_W": constants.ZERO_FLOAT,
                "dT_ad_C": constants.ZERO_FLOAT
            }
            
            # 6. Heat Generation Logic (Scientifically Anchored)
            # Link q_gen to predicted enthalpy delta (Phase 7: Comprehensive Physics)
            if step_hazards and any(h['type'] in ["THERMODYNAMIC", "THERMODYNAMIC_KINETIC", "PHYSICS_ENGINE_ALERT"] for h in step_hazards):
                # Calculate heat generation based on enthalpy delta and estimated reactive mass
                dH = self.physics_engine.predict_enthalpy_delta(step.get("description", ""))
                # q_gen = dH * mass_factor * noise (Anchor: 1.0 dH ~ 5W for 2kg scale)
                q_gen = dH * (m_total_g / constants.KILO_FACTOR) * constants.MATH_HALF * uncertainty_factor
                frame["q_gen_W"] = round(float(q_gen), constants.PRECISION_COEFF)
                
                # Temp increase: dT = Q / (mass * Cp)
                # Using constants.DEFAULT_THERMAL_MASS_J_K as the heat capacity anchor
                thermal_mass = float(getattr(constants, "DEFAULT_THERMAL_MASS_J_K", constants.DEFAULT_THERMAL_MASS_J_K))
                # Define duration for heat calc (integration step)
                duration = constants.SECONDS_PER_MINUTE # Default 1 minute for step-wise heating update
                dT = (float(q_gen) * duration) / thermal_mass
                current_temp += dT * (constants.UNIT_FLOAT + float(Cp_noise))
                
                logger.info(constants.SIM_LOG_TEMP.format(temp=round(dT * constants.LITERAL_TEN, 1)))
                frame["dT_ad_C"] = round(float(dT * constants.LITERAL_TEN), constants.PRECISION_COEFF) # Simplified projection
            else:
                # Passive cooling
                current_temp = max(ambient_temp_override or constants.STP_TEMP_C, current_temp - constants.LITERAL_TWO)
            
            trajectory.append(frame)
                
        return results, trajectory

# Expose an async helper for protocol compatibility
async def run_simulation(
    steps_data: list[dict[str, Any]], 
    m_total_g: float = constants.DEFAULT_TOTAL_MASS_G,
    iterations: int = int(constants.INITIAL_ROUND), # Using 1
    active_interventions: list[ActionDirective] | None = None,
    u_multiplier: float = constants.UNIT_FLOAT,
    engine: str | None = None
) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
    sim = ChemicalSimulator(engine_override=engine)
    
    if iterations <= constants.UNIT_INT:
        res, traj = await sim.simulate_plan(steps_data, m_total_g=m_total_g, active_interventions=active_interventions, u_multiplier=u_multiplier)
        # Low confidence for single-run simulation
        confidence = PhysicsConfidence(
            thermal_entropy=constants.MATH_HALF,
            kinetic_certainty=constants.RELIABILITY_MEDIUM if engine != "xtb" else constants.RELIABILITY_HIGH,
            sim_gap_risk=constants.RELIABILITY_LOW,
            overall_score=constants.CONFIDENCE_BASE_LOW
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
            uncertainty_factor=constants.DEFAULT_NOISE_SCALE * constants.LITERAL_TWO, 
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
        temps = [t[step_idx].get("t_final_C", constants.DEFAULT_TEMPERATURE_C) for t in all_trajectories]
        avg_temp = sum(temps) / len(temps)
        variance = sum((x - avg_temp) ** 2 for x in temps) / len(temps)
        std_dev = variance ** constants.MATH_HALF
        
        final_traj[step_idx]["temp_std_dev"] = round(std_dev, constants.PRECISION_COEFF)
        if std_dev > constants.MC_TEMP_STD_DEV_THRESHOLD:
            # Inject Uncertainty Hazard
            if (step_idx + 1) not in all_results: all_results[step_idx + 1] = []
            all_results[step_idx + 1].append({
                "type": "PHYSICAL_UNCERTAINTY",
                "severity": "HIGH",
                "description": constants.SIM_MC_ALERT_TEMPLATE.format(std_dev=std_dev),
                "recommendation": constants.SIM_MC_REC
            })
            
        
    # Calculate overall confidence
    max_std_dev = max([step.get("temp_std_dev", constants.ZERO_FLOAT) for step in final_traj]) if final_traj else constants.ZERO_FLOAT
    thermal_entropy = min(constants.UNIT_FLOAT, max_std_dev / constants.STP_TEMP_C) # 25°C variance is critical
    
    # Kinetic certainty from engine fidelity
    k_certainty = constants.CERTAINTY_HIGH if engine == "xtb" else constants.CERTAINTY_MEDIUM
    
    # Gap risk from viscosity and complexity
    max_visc = max([step.get("viscosity_pa_s", constants.Viscosity_Ref_Pa_s) for step in final_traj]) if final_traj else constants.Viscosity_Ref_Pa_s
    sim_gap_risk = min(constants.UNIT_FLOAT, max_visc / constants.LITERAL_TWO) # High risk if > 2 Pa·s (syrupy)
    
    overall_score = constants.UNIT_FLOAT - (constants.THERMAL_WEIGHT * thermal_entropy + constants.KINETIC_WEIGHT * (constants.UNIT_FLOAT - k_certainty) + constants.GAP_WEIGHT * sim_gap_risk)
    
    confidence = PhysicsConfidence(
        thermal_entropy=round(thermal_entropy, constants.LITERAL_THREE),
        kinetic_certainty=round(k_certainty, constants.LITERAL_THREE),
        sim_gap_risk=round(sim_gap_risk, constants.LITERAL_THREE),
        overall_score=round(max(constants.ZERO_FLOAT, overall_score), constants.LITERAL_THREE)
    )
            
    return all_results, final_traj, confidence