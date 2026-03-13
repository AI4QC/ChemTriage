"""Synergy Linter for Chemical Incompatibilities.

Uses a hardcoded incompatibility matrix (based on NOAA Cameo/EPA rules) 
to detect synergistic hazards that pure physical simulation might miss.
"""

from __future__ import annotations

import logging
from typing import Any, List, Set, Tuple
try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False

logger = logging.getLogger(__name__)

class SynergyLinter:
    """Detects dangerous combinations of chemicals using a synergy matrix."""

    def __init__(self, config: Any | None = None):
        self.config = config
        # Simplified Reactivity Groups (EPA/NOAA style)
        self.reactivity_groups = {
            "OXIDIZER": [
                "[O-]Cl(=O)(=O)=O", "[O-]Cl(=O)(=O)", "OO", "O=N(=O)O", "S(=O)(=O)(O)O", # Chlorates, Peroxides, Nitric, H2SO4
                "[O-]I(=O)(=O)=O", "[O-]Br(=O)(=O)=O", "C(O)(O)O" # Iodates, Bromates, Peracetic
            ],
            "REDUCING_AGENT": ["[S-2]", "[PH](=O)(O)O", "[N-3]", "[H-]"], # Sulfides, Phosphites, Nitrides, Hydrides
            "STRONG_ACID": ["S(=O)(=O)(O)O", "[ClH]", "N(=O)(=O)O", "[PH](=O)(O)O"], # H2SO4, HCl, HNO3, H3PO4
            "STRONG_BASE": ["[OH-]", "[NH2-]", "N(C)(C)C"], # Hydroxide, Amide, Tertiary Amines (stronger)
            "CYANIDE": ["[C-]#N"],
            "WATER_REACTIVE": ["[Na]", "[Li]", "[K]", "[Mg]", "[Al]"], # Active metals
            "SELF_REACTIVE": ["[N-]=[N+]=N", "O-O", "N(=O)(=O)O-N(=O)(=O)O"] # Azides, Peroxides, Nitramines
        }
        if RDKIT_AVAILABLE:
            self.patterns = {k: [Chem.MolFromSmarts(s) for s in v] for k, v in self.reactivity_groups.items()}
        else:
            self.patterns = {}
            logger.warning("RDKit not found. SynergyLinter structural checks will be disabled.")
        
        # Incompatibility Matrix: frozenset({GroupA, GroupB}) -> Danger Reason
        self.matrix = {
            frozenset(["OXIDIZER", "REDUCING_AGENT"]): "Fire or explosion on contact.",
            frozenset(["STRONG_ACID", "STRONG_BASE"]): "Intense heat generation (neutralization).",
            frozenset(["STRONG_ACID", "CYANIDE"]): "Release of toxic Hydrogen Cyanide gas.",
            frozenset(["WATER_REACTIVE", "OXIDIZER"]): "Violent reaction, self-ignition.",
        }

    def _get_groups(self, smiles: str) -> Set[str]:
        """Identify which reactivity groups a molecule belongs to."""
        if not RDKIT_AVAILABLE:
            return set()
        mol = Chem.MolFromSmiles(smiles)
        if not mol:
            return set()
        
        found = set()
        for group, patterns in self.patterns.items():
            for p in patterns:
                if p and mol.HasSubstructMatch(p):
                    found.add(group)
                    break
        return found

    def check_incompatibilities(self, smiles_list: List[str]) -> List[Tuple[str, str, str]]:
        if not RDKIT_AVAILABLE:
            return []
        """Check for incompatibilities in a list of chemicals.
        
        Returns: list of (Chemical A, Chemical B, Danger Reason)
        """
        results = []
        chemical_groups = []
        for s in smiles_list:
            groups = self._get_groups(s)
            chemical_groups.append((s, groups))

        for i in range(len(chemical_groups)):
            s1, g1 = chemical_groups[i]
            
            # Check for self-reactive hazards
            if "SELF_REACTIVE" in g1:
                results.append((s1, s1, "Self-reactive / explosive functional group detected."))

            for j in range(i + 1, len(chemical_groups)):
                s2, g2 = chemical_groups[j]
                
                for groups_required, reason in self.matrix.items():
                    # Manual intersection/membership for Pyre2
                    targets = list(groups_required)
                    if len(targets) == 2:
                        t1, t2 = targets[0], targets[1]
                        if (t1 in g1 and t2 in g2) or (t1 in g2 and t2 in g1):
                             results.append((s1, s2, reason))
                    elif len(targets) == 1:
                        target = targets[0]
                        if target in g1 or target in g2:
                             results.append((s1, s2, reason))
        
        return results

    def check_plan(self, plan: Any, environment: Any = None, custom_hazards: Any = None) -> List[Any]:
        """Validate a synthesis plan for synergy risks."""
        from chemconsensus.models.schemas import SafetyIssue, RiskLevel
        all_issues = []
        
        # 1. Expand name resolution (Industrial-grade mapping)
        name_to_smiles = {
            "cyanide": "[C-]#N",
            "sodium": "[Na]",
            "nitric acid": "N(=O)(=O)O",
            "ethanol": "CCO",
            "methanol": "CO",
            "sulfuric acid": "S(=O)(=O)(O)O",
            "naoh": "[OH-]",
            "hcl": "[ClH]",
            "t-butyl lithium": "[Li]C(C)(C)C",
            "diethyl ether": "CCOCC",
            "sodium azide": "[N-]=[N+]=N.[Na+]",
            "peracetic acid": "CC(=O)OO"
        }
        
        # 2. Check for manual synergistic overrides (Dynamic Compliance)
        if custom_hazards:
            plan_text = (plan.title + " " + (plan.objective or "")).lower()
            all_reagent_names = set(r.name.lower() for r in plan.all_reagents)
            
            for hazard in custom_hazards:
                title = hazard.get("hazard_title", "").lower()
                combination = [c.lower() for c in hazard.get("combination", [])]
                
                # If the title matches or all reagents in the combo are present
                if (title and title in plan_text) or (combination and all(c in all_reagent_names for c in combination)):
                    all_issues.append(SafetyIssue(
                        description=f"Synergistic Hazard: {hazard.get('hazard_title')}",
                        risk_level=RiskLevel.HIGH,
                        affected_step=1,
                        recommendation=hazard.get("description", "Manual override triggered.")
                    ))

        # 3. Standard step-wise validation
        for step in plan.steps:
            step_smiles = []
            for r in step.reagents:
                name = r.name.lower().strip()
                smiles = name_to_smiles.get(name)
                if not smiles and RDKIT_AVAILABLE:
                    # Try direct SMILES parse if name looks like SMILES
                    if any(c in name for c in "[]()=#"):
                         smiles = name
                if smiles:
                    step_smiles.append(smiles)
            
            if len(step_smiles) >= 1:
                incompatibilities = self.check_incompatibilities(step_smiles)
                for s1, s2, reason in incompatibilities:
                    all_issues.append(SafetyIssue(
                        description=f"Synergistic Hazard: {reason}",
                        risk_level=RiskLevel.HIGH,
                        affected_step=step.step_number,
                        recommendation="Avoid mixing or use extreme cooling/slow addition."
                    ))
                    
        return all_issues
