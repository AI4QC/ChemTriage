"""SMILES name-to-structure resolution and RAG-assisted discovery.

Extracted from simulator.py to reduce module size (Phase 2A refactor).
"""

from __future__ import annotations

import logging
from typing import Any

try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None

from chemconsensus.tools.rag import search_manuals, COLLECTION_THERMO

logger = logging.getLogger(__name__)


class SmilesResolver:
    """Resolves reagent names to SMILES strings, with RAG-assisted discovery fallback."""

    def __init__(self, physics_config: dict[str, Any], config: Any, client: Any):
        self.physics_config = physics_config
        self.config = config
        self.client = client
        self._parsed_cache: dict[str, Any] = {}

    def parse_smiles(self, smiles_or_name: str) -> str | None:
        """Resolve a reagent name or SMILES string to a canonical SMILES string."""
        name_lower = smiles_or_name.strip().lower()
        common_smiles = self.physics_config.get("common_reagents_smiles", {})
        if name_lower in common_smiles:
            return common_smiles[name_lower]

        # Check if it looks like a crude SMILES (no spaces, contains standard atoms)
        has_atoms = any(c in smiles_or_name for c in "CONSHPFcBrClI")
        has_struct = any(c in smiles_or_name for c in "=-#+()[]123456789")

        if " " not in smiles_or_name:
            if has_struct:
                return smiles_or_name
            if has_atoms and any(c.isupper() for c in smiles_or_name):
                return smiles_or_name

        return None

    async def resolve_unknown_reagents(self, reagent_names: list[str]) -> None:
        """Phase 24: Use Hybrid RAG to discover SMILES of unknown reagents.

        Attempts to find SMILES in specialized knowledge base (reaction_enthalpies)
        if common_reagents_smiles dictionary lookup fails.
        """
        for reagent_name in reagent_names:
            if not self.parse_smiles(reagent_name):
                rag_cfg = self.physics_config.get("rag_parameters", {})
                top_k = rag_cfg.get("top_k", 3)
                snippets = search_manuals(
                    query=f"SMILES string for {reagent_name}",
                    collection_name=COLLECTION_THERMO,
                    top_k=top_k
                )
                if snippets:
                    prompt = (
                        f"Extract the SMILES string for '{reagent_name}' from these snippets:\n\n"
                        + "\n---\n".join(snippets)
                    )
                    try:
                        resp = await self.client.chat.completions.create(
                            model=self.config.planner_model,
                            messages=[
                                {
                                    "role": "system",
                                    "content": "You are a chemical data extractor. Respond ONLY with the SMILES string or 'NONE'.",
                                },
                                {"role": "user", "content": prompt},
                            ],
                            temperature=0.0,
                        )
                        raw_smi = resp.choices[0].message.content or ""
                        smi_found = str(raw_smi).strip()
                        if smi_found and smi_found != "NONE" and " " not in smi_found:
                            logger.info(
                                "RAG successfully discovered SMILES for '%s': %s",
                                reagent_name, smi_found,
                            )
                            common_smiles = self.physics_config.get("common_reagents_smiles", {})
                            common_smiles[reagent_name.lower()] = smi_found
                            self.physics_config["common_reagents_smiles"] = common_smiles
                    except Exception as discovery_exc:
                        logger.error(
                            "RAG SMILES extraction failed for '%s': %s",
                            reagent_name, discovery_exc,
                        )
