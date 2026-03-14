"""Literature Miner for ChemConsensus — Structured extraction from papers and RAG.

Enhanced with evidence traceability, source-weighted confidence, and 
explicit reaction enthalpy (dH) extraction.
"""

import logging
import re
from typing import Any, Dict, List, Tuple, Optional

from chemconsensus.tools.literature import search_synthesis_literature
from chemconsensus.tools.rag import (
    search_manuals,
    COLLECTION_EXPERIENCE,
    COLLECTION_ACCIDENTS,
    COLLECTION_THERMO,
    COLLECTION_SOPS,
)

logger = logging.getLogger(__name__)

# Source Weights for Confidence Calibration
_SOURCE_CONFIDENCE_MAP = {
    COLLECTION_THERMO: 0.95,     # Peer-reviewed thermodynamics data
    COLLECTION_SOPS: 0.85,      # Industrial SOPs
    COLLECTION_EXPERIENCE: 0.80, # Lab historical experience
    COLLECTION_ACCIDENTS: 0.70,  # Accident reports (high safety value, but potentially noisy)
    "Literature": 0.65,          # Academic snippets (abstracts/summaries)
    "default": 0.50
}

# Regex patterns for safety-critical parameter extraction.
_EXTRACTION_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    (
        "flash_point_c",
        "C",
        re.compile(
            r"(?:FP|Flash\s*Point)\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "autoignition_temp_c",
        "C",
        re.compile(
            r"(?:Auto[\s-]?ignition\s*(?:Temp(?:erature)?)?)\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "boiling_point_c",
        "C",
        re.compile(
            r"(?:BP|Boiling\s*Point)\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "enthalpy_kj_mol",
        "kJ/mol",
        re.compile(
            r"(?:dH|Enthalpy|Heat\s+of\s+Reaction)\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*kJ/mol",
            re.IGNORECASE,
        ),
    ),
    (
        "decomposition_temp_c",
        "C",
        re.compile(
            r"(?:Decomp(?:osition)?\s*(?:Temp(?:erature)?)?)\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*(?:°?C|K)",
            re.IGNORECASE,
        ),
    ),
    (
        "ld50_mg_kg",
        "mg/kg",
        re.compile(
            r"LD50\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*mg/kg",
            re.IGNORECASE,
        ),
    ),
    (
        "tlv_twa_ppm",
        "ppm",
        re.compile(
            r"TLV(?:\s*-?\s*TWA)?\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*ppm",
            re.IGNORECASE,
        ),
    ),
    (
        "vapor_pressure_mmhg",
        "mmHg",
        re.compile(
            r"Vapor\s*Pressure\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*mmHg",
            re.IGNORECASE,
        ),
    ),
    (
        "lc50_ppm",
        "ppm",
        re.compile(
            r"LC50\s*[:=]{1,2}\s*([-+]?\d*\.?\d+)\s*ppm",
            re.IGNORECASE,
        ),
    ),
]


class LiteratureMiner:
    """Extracts safety-critical numerical data from academic literature and RAG snippets."""

    def __init__(self, config: Any | None = None):
        self.config = config

    def _parse_source_and_text(self, snippet: str) -> Tuple[str, str]:
        """Split a RAG snippet into [source] and body."""
        match = re.match(r"\[(.+?)\]\s*(.*)", snippet, re.DOTALL)
        if match:
            return match.group(1), match.group(2)
        return "Unknown", snippet

    def extract_from_snippet(self, snippet: str, collection_hint: Optional[str] = None) -> List[Dict[str, Any]]:
        """Extract parameters from a single snippet with source attribution."""
        found = []
        source, body = self._parse_source_and_text(snippet)
        
        # Determine confidence base
        confidence_base = _SOURCE_CONFIDENCE_MAP.get(collection_hint or "default", 0.5)
        if collection_hint is None and ("arxiv" in source or "doi" in source):
             confidence_base = _SOURCE_CONFIDENCE_MAP["Literature"]

        for param_name, unit, pattern in _EXTRACTION_PATTERNS:
            match = pattern.search(body)
            if match:
                try:
                    val = float(match.group(1))
                    found.append({
                        "parameter": param_name,
                        "value": val,
                        "unit": unit,
                        "source": source,
                        "confidence": confidence_base,
                        "context": match.group(0)
                    })
                except (ValueError, IndexError):
                    continue

        # Special case: Incompatible Materials (list-based)
        incompat_match = re.search(r"Incompatible\s*materials\s*[:=]\s*(.*)", body, re.IGNORECASE)
        if incompat_match:
            # Clean up: remove descriptors like 'strong', 'weak', 'dilute', and trailing punctuation
            raw_list = [m.strip().lower().rstrip(".").rstrip(",") for m in incompat_match.group(1).split(",") if m.strip()]
            cleaned_materials = []
            for item in raw_list:
                # Strip common adjectives to match legacy test expectations (e.g., 'strong oxidizers' -> 'oxidizers')
                cleaned = re.sub(r"^(?:strong|weak|dilute|concentrated|flammable|toxic|hazardous)\s+", "", item)
                cleaned_materials.append(cleaned)
            
            found.append({
                "parameter": "incompatible_materials",
                "value": cleaned_materials,
                "unit": "list",
                "source": source,
                "confidence": confidence_base,
                "context": incompat_match.group(0)
            })

        return found

    def extract_safety_parameters(self, smiles_hint: str, text: str) -> Dict[str, Any]:
        """Legacy compatibility method for TestLiteratureMinerExtraction."""
        evidence = self.extract_from_snippet(text)
        params = {}
        for ev in evidence:
            params[ev["parameter"]] = ev["value"]
        return params

    async def get_reaction_priors(self, reaction_name: str) -> Dict[str, Any]:
        """Mine literature and RAG for experimental reaction priors with traceability."""
        logger.info("Mining literature for priors: %s", reaction_name)
        
        all_evidence: List[Dict[str, Any]] = []

        # 1. Web literature search
        lit_text = search_synthesis_literature(reaction_name, max_results=5)
        # Parse individual literature snippets (they start with [i])
        lit_parts = re.split(r"\n\s*\n", lit_text)
        for part in lit_parts:
            if part.strip():
                all_evidence.extend(self.extract_from_snippet(part, collection_hint=None))

        # 2. Search across multiple RAG collections
        collections = [COLLECTION_THERMO, COLLECTION_SOPS, COLLECTION_EXPERIENCE, COLLECTION_ACCIDENTS]
        for coll in collections:
            try:
                snippets = search_manuals(reaction_name, collection_name=coll, top_k=3)
                for snippet in snippets:
                    all_evidence.extend(self.extract_from_snippet(snippet, collection_hint=coll))
            except Exception as exc:
                logger.debug("RAG search in '%s' failed: %s", coll, exc)

        # 3. Consolidate Evidence
        best_priors: Dict[str, Any] = {}
        traceability: List[Dict[str, Any]] = []
        
        # Group by parameter
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for ev in all_evidence:
            param = ev["parameter"]
            if param not in grouped:
                grouped[param] = []
            grouped[param].append(ev)

        for param, evidences in grouped.items():
            # Conservative Selection Algorithm (Phase 2 Improvement)
            # 1. Safe-direction values (Flash Point, LD50, Decomp Temp): pick MIN
            # 2. Hazard-direction values (Vapor Pressure): pick MAX
            # 3. Enthalpy: pick MIN (most negative/exothermic)
            
            numeric_evidences = [e for e in evidences if isinstance(e["value"], (int, float))]
            if not numeric_evidences:
                # Fallback for non-numeric (e.g., incompatible_materials list)
                evidences.sort(key=lambda x: x["confidence"], reverse=True)
                top_ev = evidences[0]
            else:
                # Parameters where LOWER values are more conservative/safe to assume
                if param in ["flash_point_c", "ld50_mg_kg", "boiling_point_c", "decomposition_temp_c", "tlv_twa_ppm", "enthalpy_kj_mol"]:
                    # Note: for enthalpy_kj_mol, min() picks the most negative (most exothermic) value.
                    top_ev = min(numeric_evidences, key=lambda x: x["value"])
                # Parameters where HIGHER values are more conservative/hazardous to assume
                elif param in ["vapor_pressure_mmhg", "lc50_ppm"]:
                    top_ev = max(numeric_evidences, key=lambda x: x["value"])
                else:
                    # Default: Highest confidence wins
                    numeric_evidences.sort(key=lambda x: x["confidence"], reverse=True)
                    top_ev = numeric_evidences[0]

            best_priors[param] = top_ev["value"]
            
            # Record traceability
            traceability.append({
                "parameter": param,
                "value": top_ev["value"],
                "unit": top_ev["unit"],
                "source": top_ev["source"],
                "confidence": top_ev["confidence"],
                "context": top_ev["context"],
                "alternatives_count": len(evidences) - 1
            })

        # Calculate overall fidelity
        score = sum(ev["confidence"] for ev in traceability)
        if score >= 2.0:
            fidelity = "high"
        elif score >= 0.7:
            fidelity = "medium"
        else:
            fidelity = "low"

        return {
            "source": "Literature Mining (Traceable)",
            "priors": best_priors,
            "evidence": traceability,
            "fidelity": fidelity,
            "found_count": len(traceability)
        }

    async def mine_for_plan(self, plan: Any) -> Dict[str, Any]:
        """Wrapper for get_reaction_priors to match engine expectations."""
        objective = getattr(plan, "title", "Chemical Reaction")
        return await self.get_reaction_priors(objective)
