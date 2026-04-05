"""Deterministic reaction matching using RDKit SMARTS templates.

Extracted from simulator.py to improve single-responsibility.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from chemconsensus.config import Config

try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None

logger = logging.getLogger(__name__)


class ReactionEngine:
    """Deterministic reaction matching using RDKit SMARTS templates."""

    def __init__(self, config: Config):
        self.config = config
        self.rules = []
        self._load_rules()

    def _load_rules(self):
        rule_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "reaction_rules.json"
        if rule_path.exists():
            with open(rule_path, "r", encoding="utf-8-sig") as f:
                self.rules = json.load(f)

    def match_reaction(self, reagents: list[str]) -> dict[str, Any] | None:
        """Attempt to match a set of reagents against known SMARTS templates."""
        try:
            from rdkit import Chem
        except ImportError:
            return None
        
        # Convert reagent names to RDKit molecules and add hydrogens
        mols = []
        for r in reagents:
            smi = self._resolve_to_smiles(r)
            if smi:
                m = Chem.MolFromSmiles(smi)
                if m:
                    # Add hydrogens to allow matching against patterns like [F,Cl,Br,I][H]
                    mols.append(Chem.AddHs(m))

        for rule in self.rules:
            # A rule matches if ALL its 'reactants_smarts' are found among the reagents
            patterns = [Chem.MolFromSmarts(p) for p in rule["reactants_smarts"]]
            if not all(patterns):
                continue
                
            matched_indices = set()
            all_matched = True
            for p in patterns:
                found = False
                for i, m in enumerate(mols):
                    if i not in matched_indices and m.HasSubstructMatch(p):
                        matched_indices.add(i)
                        found = True
                        break
                if not found:
                    all_matched = False
                    break
            
            if all_matched:
                return rule
        return None

    def _resolve_to_smiles(self, name: str) -> str | None:
        name_lower = name.lower().strip()
        # Lazy-load the comprehensive reagent database
        if not hasattr(self, '_smiles_db'):
            self._smiles_db = {}
            db_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "reagent_smiles.json"
            if db_path.exists():
                try:
                    with open(db_path, "r", encoding="utf-8-sig") as f:
                        data = json.load(f)
                    for entry in data.get("reagents", []):
                        smi = entry.get("smiles", "")
                        # Index by canonical name and all aliases
                        self._smiles_db[entry["name"].lower().strip()] = smi
                        for alias in entry.get("aliases", []):
                            self._smiles_db[alias.lower().strip()] = smi
                except Exception as e:
                    logger.warning(f"Failed to load reagent_smiles.json: {e}")
            # Original hardcoded fallbacks (always available)
            for k, v in {
                "water": "O", "h2o": "O",
                "hydrochloric acid": "Cl", "hcl": "Cl",
                "sulfuric acid": "OS(=O)(=O)O", "h2so4": "OS(=O)(=O)O",
                "sodium hydroxide": "[OH-].[Na+]", "naoh": "[OH-].[Na+]",
                "potassium hydroxide": "[OH-].[K+]", "koh": "[OH-].[K+]",
                "sodium cyanide": "[C-]#N.[Na+]", "nacn": "[C-]#N.[Na+]",
            }.items():
                self._smiles_db.setdefault(k, v)
        return self._smiles_db.get(name_lower) or (name_lower if " " not in name_lower else None)

