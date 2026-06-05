"""Deterministic reaction matching using RDKit SMARTS templates.

Extracted from simulator.py to improve single-responsibility.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from chemconsensus.config import Config
from chemconsensus.paths import REACTION_RULES_PATH, REAGENT_SMILES_PATH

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
        root = Path(__file__).resolve().parent.parent.parent.parent
        rule_path = REACTION_RULES_PATH
        if not rule_path.exists():
            rule_path = root / "data" / "reaction_rules.json"
        if rule_path.exists():
            with open(rule_path, "r", encoding="utf-8-sig") as f:
                self.rules = json.load(f)

    def match_reaction(self, reagents: list[str]) -> dict[str, Any] | None:
        """Attempt to match a set of reagents against known SMARTS templates."""
        try:
            from rdkit import Chem
        except ImportError:
            return self._match_reaction_without_rdkit(reagents)
        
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

    def _match_reaction_without_rdkit(self, reagents: list[str]) -> dict[str, Any] | None:
        """Fallback for safety-critical pattern checks when RDKit is unavailable."""
        smiles = [self._resolve_to_smiles(reagent) or reagent.lower().strip() for reagent in reagents]
        names = [reagent.lower().strip() for reagent in reagents]

        def has_fragment(fragment: str) -> bool:
            return any(fragment in smi for smi in smiles)

        def has_name(*needles: str) -> bool:
            return any(any(needle in name for needle in needles) for name in names)

        acid = has_fragment("Cl") or has_fragment("OS(=O)(=O)O") or has_name("acid", "hcl", "h2so4")
        cyanide = has_fragment("[C-]#N") or has_name("cyanide", "nacn")
        azide = has_fragment("[N-]=[N+]=[N-]") or has_name("azide", "nan3")
        sulfide = has_fragment("[S-2]") or has_name("sulfide", "na2s")
        water = has_fragment("O") or has_name("water", "h2o")

        fallback_names: list[str] = []
        if acid and cyanide:
            fallback_names.append("Cyanide Acidification")
        if acid and azide:
            fallback_names.append("Azide Acidification")
        if acid and sulfide:
            fallback_names.append("Sulfide Acidification")
        for metal, label in (("[Na]", "Na + H2O"), ("[K]", "K + H2O"), ("[Li]", "Li + H2O"), ("[Ca]", "Ca + H2O")):
            if water and has_fragment(metal):
                fallback_names.append(label)

        for label in fallback_names:
            for rule in self.rules:
                if label.lower() in str(rule.get("name", "")).lower():
                    return rule
        return None

    def _resolve_to_smiles(self, name: str) -> str | None:
        name_lower = name.lower().strip()
        # Lazy-load the comprehensive reagent database
        if not hasattr(self, '_smiles_db'):
            self._smiles_db = {}
            root = Path(__file__).resolve().parent.parent.parent.parent
            db_path = REAGENT_SMILES_PATH
            if not db_path.exists():
                db_path = root / "data" / "reagent_smiles.json"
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

