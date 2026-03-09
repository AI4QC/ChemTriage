"""Hazard Heuristic Engine for pre-routing safety assessment.

Calculates a 'Safety Importance Factor' (SIF) based on chemical properties 
without invoking heavy LLMs, allowing for 'Global Modulation' of expert routing.
"""

from typing import List
from chemconsensus.models.schemas import SynthesisPlan

# Known hazardous functional groups or categories (simplified for heuristic)
HIGH_HAZARD_KEYWORDS = {
    "azide", "peroxide", "fulminate", "nitrate", "picrate", 
    "explosive", "toxic", "lethal", "cyanide"
}

MODERATE_HAZARD_KEYWORDS = {
    "acid", "base", "flammable", "corrosive", "oxidizer", "reductant"
}

class HazardHeuristic:
    """Calculates Safety Importance Factor (SIF) [0.0 - 1.0]."""

    @staticmethod
    def calculate_sif(plan: SynthesisPlan) -> float:
        """Analyze reagent names and objective to determine safety priority.
        
        0.0 = Benign (e.g., Water, Salt)
        1.0 = Critical (e.g., Sodium Azide, Nitroglycerin)
        """
        all_text = (plan.title + " " + plan.objective).lower()
        reagent_names = []
        for step in plan.steps:
            for r in step.reagents:
                reagent_names.append(r.name.lower())
                all_text += " " + r.name.lower()
        
        # Check for high-hazard keywords
        if any(kw in all_text for kw in HIGH_HAZARD_KEYWORDS):
            return 1.0
        
        # Check for moderate-hazard keywords
        if any(kw in all_text for kw in MODERATE_HAZARD_KEYWORDS):
            return 0.6
        
        # If none of the above, check reagent list length as a proxy for complexity
        if len(reagent_names) > 5:
            return 0.4
        
        # Default low-risk for simple, non-keyworded plans
        return 0.2
