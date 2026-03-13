"""Literature Miner for ChemConsensus — Structured extraction from papers and RAG."""

import logging
import re
from typing import Any, Dict, List

from chemconsensus.tools.literature import search_synthesis_literature
from chemconsensus.tools.rag import (
    search_manuals,
    COLLECTION_EXPERIENCE,
    COLLECTION_ACCIDENTS,
    COLLECTION_THERMO,
    COLLECTION_SOPS,
)

logger = logging.getLogger(__name__)

# Regex patterns for safety-critical parameter extraction.
# Each tuple: (parameter_name, unit_label, compiled_regex).
_EXTRACTION_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    (
        "flash_point_c",
        "C",
        re.compile(
            r"(?:FP|Flash\s*Point)\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "autoignition_temp_c",
        "C",
        re.compile(
            r"(?:Auto[\s-]?ignition\s*(?:Temp(?:erature)?)?)\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "boiling_point_c",
        "C",
        re.compile(
            r"(?:BP|Boiling\s*Point)\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "decomposition_temp_c",
        "C",
        re.compile(
            r"(?:Decomp(?:osition)?\s*(?:Temp(?:erature)?)?)\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "ld50_mg_kg",
        "mg/kg",
        re.compile(
            r"LD50\s*[:=]\s*([-+]?\d*\.?\d+)\s*mg/kg",
            re.IGNORECASE,
        ),
    ),
    (
        "lc50_ppm",
        "ppm",
        re.compile(
            r"LC50\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:ppm|mg/L)",
            re.IGNORECASE,
        ),
    ),
    (
        "vapor_pressure_mmhg",
        "mmHg",
        re.compile(
            r"(?:Vapor|Vapour)\s*Pressure\s*[:=]\s*([-+]?\d*\.?\d+)\s*(?:mmHg|mm\s*Hg|torr)",
            re.IGNORECASE,
        ),
    ),
    (
        "tlv_twa_ppm",
        "ppm",
        re.compile(
            r"(?:TLV|TWA|PEL)\s*[:=]\s*([-+]?\d*\.?\d+)\s*ppm",
            re.IGNORECASE,
        ),
    ),
]


class LiteratureMiner:
    """Extracts safety-critical numerical data from academic literature and RAG snippets."""

    def __init__(self, config: Any | None = None):
        self.config = config

    def extract_safety_parameters(self, smiles: str, text_context: str) -> Dict[str, Any]:
        """Parse text context for safety parameters using regex patterns.

        Extracts: flash point, autoignition temperature, boiling point,
        decomposition temperature, LD50, LC50, vapor pressure, TLV/TWA.
        """
        results: Dict[str, Any] = {}

        for param_name, _unit, pattern in _EXTRACTION_PATTERNS:
            match = pattern.search(text_context)
            if match:
                try:
                    results[param_name] = float(match.group(1))
                except (ValueError, IndexError):
                    pass

        # Extract incompatible materials (common SDS section)
        incompat_match = re.search(
            r"(?:Incompatible\s*(?:Materials?|with))\s*[:=]\s*(.+?)(?:\.|$)",
            text_context,
            re.IGNORECASE,
        )
        if incompat_match:
            results["incompatible_materials"] = incompat_match.group(1).strip()

        return results

    async def get_reaction_priors(self, reaction_name: str) -> Dict[str, Any]:
        """Mine literature and RAG for experimental reaction priors.

        Searches across multiple RAG collections (experience, accidents,
        thermodynamics, SOPs) and web literature.
        """
        logger.info("Mining literature for priors: %s", reaction_name)

        # 1. Web literature search
        lit_snippets = search_synthesis_literature(reaction_name, max_results=5)

        # 2. Search across multiple RAG collections
        rag_text_parts: list[str] = []
        snippet_count = 0
        for collection in [COLLECTION_EXPERIENCE, COLLECTION_ACCIDENTS, COLLECTION_THERMO, COLLECTION_SOPS]:
            try:
                chunks = search_manuals(reaction_name, collection_name=collection, top_k=3)
                rag_text_parts.extend(chunks)
                snippet_count += len(chunks)
            except Exception as exc:
                logger.debug("RAG search in '%s' failed: %s", collection, exc)

        combined_text = lit_snippets + "\n" + "\n".join(rag_text_parts)

        # 3. Extract parameters
        extracted = self.extract_safety_parameters(reaction_name, combined_text)

        # Compute fidelity based on how many parameters were extracted
        param_count = len(extracted)
        if param_count >= 4:
            fidelity = "high"
        elif param_count >= 1:
            fidelity = "medium"
        else:
            fidelity = "low"

        return {
            "source": "Literature Mining",
            "extracted_parameters": extracted,
            "snippet_count": snippet_count + 5,  # web results count
            "fidelity": fidelity,
        }

    async def mine_for_plan(self, plan: Any) -> Dict[str, Any]:
        """Wrapper for get_reaction_priors to match engine expectations."""
        objective = getattr(plan, "title", "Chemical Reaction")
        return await self.get_reaction_priors(objective)
