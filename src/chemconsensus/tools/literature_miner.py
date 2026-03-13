"""Literature Miner for ChemConsensus — Structured extraction from papers."""

import logging
from typing import Any, Dict, List, Optional
import re

from chemconsensus.tools.literature import search_synthesis_literature
from chemconsensus.tools.rag import search_manuals

logger = logging.getLogger(__name__)

class LiteratureMiner:
    """Extracts safety-critical numerical data from academic literature and RAG snippets."""

    def __init__(self, config: Any | None = None):
        self.config = config

    def extract_safety_parameters(self, smiles: str, text_context: str) -> Dict[str, Any]:
        """Parse text context for safety parameters like flash point, LD50, etc."""
        results = {}
        
        # Simple regex-based extraction for demonstration
        # Flash Point: FP or Flash Point: 45 C
        fp_match = re.search(r"(?:FP|Flash Point):\s*([-+]?\d*\.?\d+)\s*(?:C|°C|K)", text_context, re.IGNORECASE)
        if fp_match:
            results["flash_point_c"] = float(fp_match.group(1))

        # LD50 extraction
        ld50_match = re.search(r"LD50:\s*([-+]?\d*\.?\d+)\s*mg/kg", text_context, re.IGNORECASE)
        if ld50_match:
            results["ld50_mg_kg"] = float(ld50_match.group(1))

        return results

    async def get_reaction_priors(self, reaction_name: str) -> Dict[str, Any]:
        """Mine literature and RAG for experimental reaction priors."""
        logger.info(f"Mining literature for priors: {reaction_name}")
        
        # 1. Search literature for snippets
        lit_snippets = search_synthesis_literature(reaction_name, max_results=3)
        
        # 2. Search local RAG for experience/accidents
        rag_snippets = search_manuals(reaction_name, collection_name="experience")
        
        combined_text = lit_snippets + "\n" + "\n".join(rag_snippets)
        
        # 3. Extract parameters
        # In a real scenario, this would use a more advanced NER model
        extracted = self.extract_safety_parameters(reaction_name, combined_text)
        
        return {
            "source": "Literature Mining",
            "extracted_parameters": extracted,
            "snippet_count": len(rag_snippets) + 3,
            "fidelity": "medium"
        }

    async def mine_for_plan(self, plan: Any) -> Dict[str, Any]:
        """Wrapper for get_reaction_priors to match engine expectations."""
        # Use plan title or first step as objective
        objective = getattr(plan, 'title', 'Chemical Reaction')
        return await self.get_reaction_priors(objective)
