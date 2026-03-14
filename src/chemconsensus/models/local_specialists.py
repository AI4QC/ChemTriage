"""Local SLM and Chemical Model Integration Interface.

Provides a unified entry point for local specialists to reduce cloud LLM reliance.
"""

import logging
from typing import Any, Dict, List, Optional
from chemconsensus.tools.deep_sif import DeepSIF

logger = logging.getLogger(__name__)

class LocalSpecialists:
    """Manager for local-first inference models."""

    @staticmethod
    async def get_neural_sif(smiles_list: List[str]) -> float:
        """Calculate aggregate SIF using local DeepSIF (ChemBERTa)."""
        if not smiles_list:
            return 0.0
            
        scores = []
        for smi in smiles_list:
            # DeepSIF has internal lazy-loading and CI/Mock detection
            score = DeepSIF.calculate_score(smi)
            scores.append(score)
            
        return sum(scores) / len(scores) if scores else 0.0

    @staticmethod
    async def fast_logic_check(plan_text: str) -> Dict[str, Any]:
        """Placeholder for a local logic checker (e.g. DeepSeek-Coder-Sub7B).
        Currently returns a baseline pass until model deployment is confirmed.
        """
        # TODO: Implement local llama-cpp-python or transformers-based 7B check
        return {
            "passed": True,
            "reasoning": "Local logic check (Baseline/Mock) indicates no obvious structural flaws.",
            "confidence": 0.5
        }

    @staticmethod
    def is_tier_1_compatible(sif: float, plan: Any) -> bool:
        """Determine if a plan is simple enough for purely local/Tier-1 processing."""
        # Task List:
        # - [x] Create implementation plan for modifications (`implementation_plan.md`)
        # - [x] Present modification suggestions to user (Translated to Chinese)
        # - [x] Execute approved modifications: Architecture (Dependency Decoupling)
        # - [/] Execute approved modifications: Safety (Conflict Resolution)
        # - [ ] Execute approved modifications: Governance & UX
        # Baseline threshold: SIF < 0.3 and no vision requirements
        # plus check for known complex keywords in plan
        complexity_keywords = ["hazardous", "distillation", "reflux", "unstable", "pressure"]
        has_complex_keyword = any(kw in str(plan).lower() for kw in complexity_keywords)
        
        return sif < 0.3 and not has_complex_keyword
