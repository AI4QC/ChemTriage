"""Stoichiometry solvers — matrix-based and hybrid LLM/matrix balancing.

Extracted from simulator.py to reduce module size and improve single-responsibility.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False
    np = None

try:
    from scipy.linalg import null_space
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    null_space = None

try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None

from chemconsensus.config import Config
from chemconsensus.tools.physics_loader import physics_cfg

logger = logging.getLogger(__name__)


def _has_llm_api_key(config: Config) -> bool:
    return bool(getattr(config, "api_key", "") or getattr(config, "admin_api_key", ""))


class MatrixStoichiometrySolver:
    """Solves chemical equations using linear algebra (atom balancing)."""

    def __init__(self, physics_config: dict[str, Any]):
        self.physics_config = physics_config
        self.reagent_smiles = physics_config.get("common_reagents_smiles", {})

    def _get_atom_vector(self, smiles: str) -> dict[str, int]:
        """Convert SMILES to an atom count dictionary."""
        if not RDKIT_AVAILABLE:
            return {}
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
        if not NUMPY_AVAILABLE:
            return None
        A = np.zeros((len(unique_atoms), len(all_species)))
        for j, vec in enumerate(atom_vectors):
            for i, atom in enumerate(unique_atoms):
                count = vec.get(atom, 0)
                A[i, j] = count if j < len(reactant_names) else -count

        if not SCIPY_AVAILABLE:
            return None
        # We want to find a non-zero integer vector x such that Ax = 0
        ns = null_space(A)
        
        if ns.shape[1] == 0:
            return None  # No solution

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
        try:
            from openai import AsyncOpenAI
        except ImportError:
            AsyncOpenAI = None
        
        from chemconsensus.utils import to_str as _to_str

        if AsyncOpenAI is not None and _has_llm_api_key(self.config):
            self.client = AsyncOpenAI(
                api_key=_to_str(self.config.api_key),
                base_url=_to_str(self.config.base_url) if self.config.base_url else None
            )
        else:
            self.client = None
            logger.info("LLM-assisted stoichiometry disabled; openai SDK or API key is unavailable.")

    async def solve(self, reactants: list[str], environment: Any | None = None, allow_llm_fallback: bool = False, **kwargs: Any) -> dict[str, Any]:
        """Predict balanced products using deterministic rules first, LLM as last resort.
        
        Confidence levels:
        - 0.95: Deterministic SMARTS rule match
        - 0.80: Config-based hard rule match
        - 0.75: Matrix-balanced with LLM-predicted products
        - 0.40: Pure LLM fallback (requires allow_llm_fallback=True)
        """
        if len(reactants) < 2:
            return {"reaction_occurs": False, "reactants": [], "products": [], "confidence": 1.0}
            
        # 1. Deterministic Rule-Based Check (highest confidence)
        from chemconsensus.tools.reaction_engine import ReactionEngine
        engine = ReactionEngine(self.config)
        rule_match = await asyncio.to_thread(engine.match_reaction, reactants)
        if rule_match:
            logger.info(f"Stoichiometry resolved by deterministic rules: {rule_match['name']}")
            return {
                "reaction_occurs": True,
                "arrhenius_rate": rule_match.get("arrhenius_rate", "fast"),
                "equation": rule_match["name"],
                "reactants": [{"name": r, "coefficient": 1.0} for r in reactants],
                "products": [{"name": "product", "coefficient": 1.0, "is_gas": rule_match.get("is_gas_evolution", False)}],
                "deterministic": True,
                "enthalpy_kj_mol": rule_match.get("enthalpy_kj_mol", -50.0),
                "confidence": 0.95,
                "reference": rule_match.get("reference", "reaction_rules.json")
            }

        # 2. Config-Based Hard Rules
        low_reactants = sorted([r.lower().strip() for r in reactants])
        for entry in self.physics_config.get("stoichiometry_hard_rules", []):
            rule_reactants = entry.get("reactants", [])
            if all(r.lower() in low_reactants for r in rule_reactants):
                result = entry.get("rule", {})
                result["confidence"] = 0.80
                return result

        # 3. LLM-Assisted Path (only if explicitly enabled)
        if not allow_llm_fallback:
            logger.info("No deterministic match found. LLM fallback disabled (allow_llm_fallback=False).")
            return {
                "reaction_occurs": False,
                "reactants": [{"name": r, "coefficient": 1.0} for r in reactants],
                "products": [],
                "confidence": 0.0,
                "warning": "未在确定性数据库中找到匹配反应。如需 AI 推理，请启用 allow_llm_fallback 参数。"
            }

        # 4. LLM Intent Discovery + Matrix Balancing
        if self.client is None:
            logger.warning("LLM fallback requested but openai is not installed.")
            return {
                "reaction_occurs": False,
                "reactants": [{"name": r, "coefficient": 1.0} for r in reactants],
                "products": [],
                "confidence": 0.0,
                "warning": "⚠️ LLM 推理已启用但 openai 未安装。请安装: pip install chemconsensus[llm]"
            }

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
            coeffs = None
            if self.matrix_solver:
                coeffs = await asyncio.to_thread(self.matrix_solver.solve, reactants, product_names)
            
            if coeffs:
                # Successfully balanced!
                r_dicts = [{"name": reactants[i], "coefficient": coeffs[i]} for i in range(len(reactants))]
                p_dicts = [{"name": product_names[i], "coefficient": coeffs[i + len(reactants)], "is_gas": False} for i in range(len(product_names))]
                
                # Check for common gases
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
                    "deterministic_balancing": True,
                    "confidence": 0.75,
                    "warning": "⚠️ 产物由 AI 推理预测，化学计量系数由矩阵平衡验证。结果未经实验验证。"
                }
            
            # If matrix solver fails, fallback to pure LLM legacy way
            result = await self._solve_with_llm_fallback(reactants)
            result["confidence"] = 0.40
            result["warning"] = "⚠️ 本次反应预测完全由 AI 推理完成，未经确定性验证。请在实验前由专业人员复核。"
            return result
            
        except Exception as e:
            logger.warning(f"Hybrid stoichiometry solver failed: {e}")
            from chemconsensus.errors import failure_registry, FailureEvent
            failure_registry.record(FailureEvent(
                module="stoichiometry", function="solve",
                error_type=type(e).__name__,
                message=str(e),
                fallback_used="reaction_occurs=False",
            ))
            return {"reaction_occurs": False, "reactants": [], "products": [], "confidence": 0.0, "degraded": True, "error": str(e)}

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
            from chemconsensus.errors import failure_registry, FailureEvent
            failure_registry.record(FailureEvent(
                module="stoichiometry", function="_solve_with_llm_fallback",
                error_type=type(e).__name__,
                message=str(e),
                fallback_used="reaction_occurs=False",
            ))
            return {"reaction_occurs": False, "reactants": [], "products": [], "degraded": True, "error": str(e)}
