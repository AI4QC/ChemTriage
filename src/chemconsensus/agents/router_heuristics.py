"""Hazard Heuristic Engine for pre-routing safety assessment.

Calculates a 'Safety Importance Factor' (SIF) based on chemical properties 
without invoking heavy LLMs, allowing for 'Global Modulation' of expert routing.
"""

from typing import Any, Dict, List
from chemconsensus.models.schemas import SynthesisPlan

class HazardHeuristic:
    """Calculates Safety Importance Factor (SIF) [0.0 - 1.0]."""

    @staticmethod
    def calculate_sif(plan: SynthesisPlan, physics_config: Dict[str, Any] | None = None) -> float:
        """Analyze reagent names and objective to determine safety priority.
        
        0.0 = Benign (e.g., Water, Salt)
        1.0 = Critical (e.g., Sodium Azide, Nitroglycerin)
        """
        # Load from config if available
        r_cfg = (physics_config or {}).get("routing_parameters", {})
        h_map = (physics_config or {}).get("hazard_severity_map", {})
        
        # Merge keywords from routing_parameters and hazard_severity_map
        high_kws = set(r_cfg.get("high_hazard_keywords", ["explosive", "toxic", "cyanide", "peroxide", "azide", "runaway", "exotherm"]))
        high_kws.update([k.lower() for k in h_map.get("critical_keywords", [])])
        high_kws.update([k.lower() for k in h_map.get("high_keywords", [])])

        mod_kws = set(r_cfg.get("moderate_hazard_keywords", ["flammable", "corrosive", "irritant", "sensitizer", "oxidizer", "acid", "base"]))
        mod_kws.update([k.lower() for k in h_map.get("moderate_keywords", [])])
        
        w_high = r_cfg.get("weight_high", 0.8)
        w_mod = r_cfg.get("weight_medium", 0.5)
        w_complex = r_cfg.get("weight_complexity", 0.2)
        w_low = r_cfg.get("weight_low", 0.1)
        complex_count = r_cfg.get("complexity_reagent_count", 5)

        all_text = (plan.title + " " + plan.objective).lower()
        reagent_names = []
        for r in plan.all_reagents:
            if isinstance(r, dict):
                name = r.get("name", "").lower()
            else:
                name = str(r).lower()
            reagent_names.append(name)
            all_text += " " + name
        
        # Check for high-hazard keywords
        if any(kw in all_text for kw in high_kws):
            return w_high
        
        # Check for moderate-hazard keywords
        if any(kw in all_text for kw in mod_kws):
            return w_mod
        
        # If none of the above, check reagent list length as a proxy for complexity
        if len(reagent_names) > complex_count:
            return w_complex
        
        # Default low-risk for simple, non-keyworded plans
        return w_low
