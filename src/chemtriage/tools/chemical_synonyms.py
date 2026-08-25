"""Chemical Synonym Expander (P3-C).

Expands chemical queries with synonyms (IUPAC name, common names,
CAS numbers, SMILES) to improve RAG recall across different naming
conventions used in safety documents, supplier catalogs, and
regulatory databases.

Usage::

    expander = ChemicalSynonymExpander()
    queries = expander.expand("acetone")
    # ["acetone", "propan-2-one", "67-64-1", "CC(C)=O"]
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Built-in synonym table for common lab chemicals
# Maps canonical lowercase name → (IUPAC, CAS, SMILES, aliases...)
_BUILTIN_SYNONYMS: dict[str, list[str]] = {
    "acetone": ["propan-2-one", "67-64-1", "CC(C)=O", "dimethyl ketone"],
    "ethanol": ["ethyl alcohol", "64-17-5", "CCO", "alcohol"],
    "methanol": ["methyl alcohol", "67-56-1", "CO", "wood alcohol"],
    "water": ["dihydrogen monoxide", "7732-18-5", "O", "H2O"],
    "sulfuric acid": ["sulphuric acid", "7664-93-9", "OS(=O)(=O)O", "hydrogen sulfate"],
    "hydrochloric acid": ["muriatic acid", "7647-01-0", "Cl", "hydrogen chloride"],
    "sodium hydroxide": ["caustic soda", "1310-73-2", "[Na+].[OH-]", "lye", "NaOH"],
    "acetic acid": ["ethanoic acid", "64-19-7", "CC(O)=O", "vinegar acid"],
    "toluene": ["methylbenzene", "108-88-3", "Cc1ccccc1", "toluol"],
    "benzene": ["cyclohexatriene", "71-43-2", "c1ccccc1"],
    "chloroform": ["trichloromethane", "67-66-3", "ClC(Cl)Cl"],
    "dichloromethane": ["methylene chloride", "75-09-2", "ClCCl", "DCM"],
    "diethyl ether": ["ethoxyethane", "60-29-7", "CCOCC", "ether"],
    "dmf": ["dimethylformamide", "68-12-2", "CN(C)C=O", "N,N-dimethylformamide"],
    "dmso": ["dimethyl sulfoxide", "67-68-5", "CS(C)=O"],
    "thf": ["tetrahydrofuran", "109-99-9", "C1CCOC1"],
    "hexane": ["n-hexane", "110-54-3", "CCCCCC"],
    "aspirin": ["acetylsalicylic acid", "50-78-2", "CC(=O)Oc1ccccc1C(O)=O"],
    "ibuprofen": ["2-(4-isobutylphenyl)propionic acid", "15687-27-1", "CC(C)Cc1ccc(cc1)C(C)C(O)=O"],
    "caffeine": ["1,3,7-trimethylxanthine", "58-08-2", "Cn1c(=O)c2c(ncn2C)n(C)c1=O"],
}


class ChemicalSynonymExpander:
    """Expands chemical names with known synonyms for improved RAG recall.

    Uses a built-in synonym table and optionally queries PubChem for
    unknown chemicals.
    """

    def __init__(self, pubchem_client: Any = None) -> None:
        self._pubchem = pubchem_client
        self._cache: dict[str, list[str]] = {}

    def expand(self, query: str) -> list[str]:
        """Return a list of synonym-expanded queries.

        Always includes the original query as the first element.
        """
        normalized = query.strip().lower()

        if normalized in self._cache:
            return self._cache[normalized]

        result = [query]  # Original always first

        # Check built-in table
        if normalized in _BUILTIN_SYNONYMS:
            for syn in _BUILTIN_SYNONYMS[normalized]:
                if syn.lower() != normalized:
                    result.append(syn)
        else:
            # Check if query matches any synonym value
            for canonical, syns in _BUILTIN_SYNONYMS.items():
                all_names = [canonical] + [s.lower() for s in syns]
                if normalized in all_names:
                    if canonical != normalized:
                        result.append(canonical)
                    for syn in syns:
                        if syn.lower() != normalized:
                            result.append(syn)
                    break

        self._cache[normalized] = result
        return result

    async def expand_async(self, query: str) -> list[str]:
        """Async version that can optionally query PubChem for unknowns."""
        result = self.expand(query)

        # If we only have the original query and PubChem client is available
        if len(result) == 1 and self._pubchem is not None:
            try:
                synonyms = await self._pubchem.get_synonyms(query)
                result.extend(synonyms[:5])  # Limit to 5 PubChem synonyms
                self._cache[query.strip().lower()] = result
            except Exception as exc:
                logger.debug("PubChem synonym lookup failed for '%s': %s", query, exc)

        return result
