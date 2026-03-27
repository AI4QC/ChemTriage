"""Hazard Heuristic Engine for pre-routing safety assessment.

Calculates a 'Safety Importance Factor' (SIF) based on chemical properties 
without invoking heavy LLMs, allowing for 'Global Modulation' of expert routing.
"""

import logging
from typing import Any, Dict, List

from chemconsensus.models.schemas import SynthesisPlan
from chemconsensus.tools.deep_sif import DeepSIF

logger = logging.getLogger(__name__)

class HazardHeuristic:
    """Calculates Safety Importance Factor (SIF) [0.0 - 1.0]."""

    @staticmethod
    def _calculate_structural_similarity(smiles: str, seeds: List[str]) -> float:
        """Calculate the maximum Tanimoto similarity between a SMILES and a set of hazard seeds."""
        try:
            from rdkit import Chem, DataStructs
            from rdkit.Chem import rdFingerprintGenerator

            morgan_gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)

            mol = Chem.MolFromSmiles(smiles)
            if not mol:
                return 0.0

            fp = morgan_gen.GetFingerprint(mol)

            max_sim = 0.0
            for seed_smiles in seeds:
                seed_mol = Chem.MolFromSmiles(seed_smiles)
                if not seed_mol:
                    continue
                seed_fp = morgan_gen.GetFingerprint(seed_mol)
                sim = DataStructs.TanimotoSimilarity(fp, seed_fp)
                max_sim = max(max_sim, sim)
            
            return max_sim
        except ImportError:
            # RDKit not available, fallback to 0.0
            return 0.0
        except Exception as e:
            logger.error(f"Error calculating structural similarity: {e}")
            return 0.0

    @staticmethod
    def calculate_sif(plan: SynthesisPlan, physics_config: Dict[str, Any] | None = None) -> float:
        """Analyze reagent names and objective to determine safety priority.
        
        0.0 = Benign (e.g., Water, Salt)
        1.0 = Critical (e.g., Sodium Azide, Nitroglycerin)
        """
        if not physics_config:
            from chemconsensus.tools.physics_manager import physics_manager
            physics_config = physics_manager.config
        
        p_cfg = physics_config or {}
        r_cfg = p_cfg.get("routing_parameters", {})
        h_map = p_cfg.get("hazard_severity_map", {})
        h_seeds = p_cfg.get("hazard_seeds")
        if not h_seeds:
            logger.critical("Critical Audit Failure: 'hazard_seeds' missing from physics_config. 'Absolute Zero' violation. Using empty fallback.")
            h_seeds = {}
        
        h_thresholds = p_cfg.get("similarity_thresholds")
        if not h_thresholds:
            logger.critical("Critical Audit Failure: 'similarity_thresholds' missing from physics_config. Using safety-pessimistic defaults.")
            h_thresholds = {"critical": 0.8, "high": 0.5}
        
        # Merge keywords from routing_parameters and hazard_severity_map
        high_kws = set(r_cfg.get("high_hazard_keywords", []))
        if not high_kws:
             # Look in hazard_severity_map as secondary source
             high_kws.update([k.lower() for k in h_map.get("critical_keywords", [])])
             high_kws.update([k.lower() for k in h_map.get("high_keywords", [])])
             
        if not high_kws:
            logger.critical("Critical Audit Failure: 'high_hazard_keywords' missing from physics_config. Using minimal safety set.")
            high_kws = {"cyanide", "peroxide", "azide", "permanganate"}

        mod_kws = set(r_cfg.get("moderate_hazard_keywords", []))
        if not mod_kws:
             # Look in hazard_severity_map as secondary source
             mod_kws.update([k.lower() for k in h_map.get("moderate_keywords", [])])
             
        if not mod_kws:
            logger.critical("Critical Audit Failure: 'moderate_hazard_keywords' missing from physics_config. Using minimal safety set.")
            mod_kws = {"acid", "base", "solvent"}
        
        w_high = r_cfg.get("weight_high")
        w_mod = r_cfg.get("weight_medium")
        w_complex = r_cfg.get("weight_complexity")
        w_low = r_cfg.get("weight_low")
        complex_count = r_cfg.get("complexity_reagent_count")
        
        if any(v is None for v in [w_high, w_mod, w_complex, w_low, complex_count]):
             logger.critical("Critical Audit Failure: One or more routing weights/counts missing from physics_config. Using safety-pessimistic defaults.")
             w_high = w_high or 1.0
             w_mod = w_mod or 0.5
             w_complex = w_complex or 0.3
             w_low = w_low or 0.1
             complex_count = complex_count or 5

        all_text = (plan.title + " " + plan.objective).lower()
        reagent_names = []
        reagent_smiles_list = []
        
        common_smiles = p_cfg.get("common_reagents_smiles", {})
        
        for r in plan.all_reagents:
            if isinstance(r, dict):
                name = r.get("name", "").lower()
            else:
                name = str(r).lower()
            reagent_names.append(name)
            all_text += " " + name
            
            # Try to resolve to SMILES for structural check
            smi = common_smiles.get(name) or (name if " " not in name else None)
            if smi:
                reagent_smiles_list.append(smi)
        
        # --- NEW: Structural Fingerprint Check ---
        all_hazards = []
        for category in h_seeds.values():
            if isinstance(category, list):
                all_hazards.extend(category)
        
        max_similarity = 0.0
        if reagent_smiles_list and all_hazards:
            for smi in reagent_smiles_list:
                sim = HazardHeuristic._calculate_structural_similarity(smi, all_hazards)
                max_similarity = max(max_similarity, sim)
                
        if max_similarity >= h_thresholds.get("critical", 0.8):
             if h_thresholds.get("critical") is None:
                  logger.critical("Critical Audit Failure: 'critical' similarity threshold missing from config.")
             logger.info(f"SIF Critical boost: Max similarity {max_similarity:.2f} >= threshold")
             return w_high
        
        # --- NEW: Neural SIF (ChemBERTa) ---
        deep_scores = []
        if reagent_smiles_list:
             for smi in reagent_smiles_list:
                  deep_scores.append(DeepSIF.calculate_score(smi))
        
        avg_deep_sif = sum(deep_scores) / len(deep_scores) if deep_scores else 0.0
        if avg_deep_sif > 0.7:
             logger.info(f"SIF Neural boost: Avg DeepSIF {avg_deep_sif:.2f} indicates high risk.")
             # Boost to high if neural model is very confident
             return max(w_high * 0.8, avg_deep_sif)
        
        # --- Keyword Checks ---
        if any(kw in all_text for kw in high_kws):
            return w_high
        
        if max_similarity >= h_thresholds.get("high", 0.5):
            if h_thresholds.get("high") is None:
                 logger.critical("Critical Audit Failure: 'high' similarity threshold missing from config.")
            logger.info(f"SIF High boost: Max similarity {max_similarity:.2f} >= threshold")
            # Return something between high and moderate
            return (w_high + w_mod) / 2
        
        # Check for moderate-hazard keywords
        if any(kw in all_text for kw in mod_kws):
            return w_mod
        
        # If none of the above, check reagent list length as a proxy for complexity
        if len(reagent_names) > complex_count:
            return w_complex
        
        # Default low-risk for simple, non-keyworded plans
        return w_low
