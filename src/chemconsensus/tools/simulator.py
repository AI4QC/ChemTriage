"""Digital Twin Simulator for Chemical Syntheses.

This module provides heuristics-based physical and thermodynamic simulation
using RDKit and custom rules to predict exothermic reactions, gas evolution,
and potential runaway conditions.
"""

from __future__ import annotations

import logging
from typing import Any

try:
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    from rdkit import rdBase
    # Silence noisy RDKit C++ parsing errors when we pass plain English names
    rdBase.DisableLog('rdApp.error')
    rdBase.DisableLog('rdApp.warning')
except ImportError:
    Chem = None
    Descriptors = None
    rdBase = None

logger = logging.getLogger(__name__)

class SimulatorError(Exception):
    """Raised when the simulation cannot proceed."""


class ChemicalSimulator:
    """Simulates physical and thermodynamic properties of a reaction step."""

    # Pre-compiled SMARTS patterns for structural hazard detection
    # Strong acids (e.g., sulfuric, hydrochloric, nitric)
    SMARTS_STRONG_ACID = "[$(O([H])[S,N,P](=O)(=O)),$([F,Cl,Br,I][H])]"
    # Bases (hydroxides, alkoxides)
    SMARTS_STRONG_BASE = "[OH-]"
    # Cyanide precursors
    SMARTS_CYANIDE = "[$([C-]#N),$([C]#N)]"
    # Sulfide precursors
    SMARTS_SULFIDE = "[S-2]"
    
    # Simple common reagents dictionary to bypass PubChem for obviously dangerous/common solvents
    # The planner often outputs common names rather than IUPAC or SMILES.
    COMMON_REAGENTS_SMILES = {
        "water": "O",
        "h2o": "O",
        "hydrochloric acid": "Cl",
        "sulfuric acid": "OS(=O)(=O)O",
        "nitric acid": "O[N+](=O)[O-]",
        "sodium hydroxide": "[OH-].[Na+]",
        "potassium hydroxide": "[OH-].[K+]",
        "sodium cyanide": "[C-]#N.[Na+]",
        "potassium cyanide": "[C-]#N.[K+]",
        "hydrogen sulfide": "S",
        "potassium permanganate": "[O-][Mn](=O)(=O)=O.[K+]",
        "lithium aluminum hydride": "[Al-]([H])([H])([H])[H].[Li+]",
        "sodium borohydride": "[BH4-].[Na+]"
    }

    def __init__(self):
        if Chem is None:
            logger.warning("RDKit is not installed. Simulation will fallback to basic rules.")
            self._patterns = {}
        else:
            self._patterns = {
                "STRONG_ACID": Chem.MolFromSmarts(self.SMARTS_STRONG_ACID),
                "STRONG_BASE": Chem.MolFromSmarts(self.SMARTS_STRONG_BASE),
                "CYANIDE": Chem.MolFromSmarts(self.SMARTS_CYANIDE),
                "SULFIDE": Chem.MolFromSmarts(self.SMARTS_SULFIDE),
            }
        self._parsed_cache: dict[str, Any] = {}

    def parse_smiles(self, smiles_or_name: str) -> Any | None:
        """Attempt to parse a SMILES string or common name to an RDKit Mol object."""
        if Chem is None:
            return None
        
        name_lower = smiles_or_name.strip().lower()
        if name_lower in self._parsed_cache:
            return self._parsed_cache[name_lower]
            
        # Try custom dictionary first
        smiles = self.COMMON_REAGENTS_SMILES.get(name_lower, smiles_or_name)
        mol = Chem.MolFromSmiles(smiles)
        
        # If still None, it might just be a complex name, we return None and let heuristics fallback if needed
        self._parsed_cache[name_lower] = mol
        return mol

    def simulate_step(self, step_reagents: list[str], temperature_celsius: float = 25.0) -> list[dict[str, Any]]:
        """Simulate a single reaction step and predict physical hazards using SMARTS."""
        hazards = []
        
        mols = []
        unparsed_reagents = []
        
        for r in step_reagents:
            mol = self.parse_smiles(r)
            if mol:
                mols.append(mol)
            else:
                unparsed_reagents.append(r.upper())
                
        # 1. Acid-Base Neutralization Exotherm
        # Using Structural Match 
        has_acid = any(m.HasSubstructMatch(self._patterns.get("STRONG_ACID")) for m in mols if self._patterns.get("STRONG_ACID"))
        has_base = any(m.HasSubstructMatch(self._patterns.get("STRONG_BASE")) for m in mols if self._patterns.get("STRONG_BASE"))
        
        # Fallback for unparsed strings (MVP safety net)
        has_acid = has_acid or any("ACID" in r for r in unparsed_reagents)
        has_base = has_base or any("BASE" in r or "HYDROXIDE" in r for r in unparsed_reagents)
        
        if has_acid and has_base:
            if temperature_celsius > 10.0:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": "Detected mixing of structurally confirmed strong acid and base. High exothermic heat release ($\\Delta H_{neut} \\approx -57.5$ kJ/mol) may cause violent boiling or splashing if not cooled.",
                    "recommendation": "Perform reaction in an ice bath (< 5°C) and add reagents dropwise."
                })
                
        # 2. Toxic Gas Evolution
        has_cyanide = any(m.HasSubstructMatch(self._patterns.get("CYANIDE")) for m in mols if self._patterns.get("CYANIDE"))
        has_cyanide = has_cyanide or any("CYANIDE" in r for r in unparsed_reagents)
        
        has_sulfide = any(m.HasSubstructMatch(self._patterns.get("SULFIDE")) for m in mols if self._patterns.get("SULFIDE"))
        has_sulfide = has_sulfide or any("SULFIDE" in r for r in unparsed_reagents)

        if has_acid and has_cyanide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of cyanides will release highly toxic Hydrogen Cyanide (HCN) gas.",
                "recommendation": "Use strong alkaline conditions or strictly isolated specialized scrubbing systems."
            })
            
        if has_acid and has_sulfide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of sulfides will release highly toxic Hydrogen Sulfide (H2S) gas.",
                "recommendation": "Use strong alkaline conditions."
            })
            
        # 3. Redox Runaway (Keeping mostly heuristic for MVP unless we build huge SMARTS dictionaries)
        joined_unparsed = " + ".join(unparsed_reagents)
        has_oxidizer = any(ox in joined_unparsed for ox in ["PEROXIDE", "PERMANGANATE", "NITRIC", "CHLORATE"])
        has_reducer = any(red in joined_unparsed for red in ["LITHIUM ALUMINUM", "BOROHYDRIDE", "SODIUM METAL", "HYDRIDE"])
        
        if has_oxidizer and has_reducer:
            hazards.append({
                "type": "REDOX_RUNAWAY",
                "severity": "CRITICAL",
                "description": "Mixing strong oxidizers and strong reducers creates an explosive risk (rapid exothermic redox reaction).",
                "recommendation": "Separate these reagents absolutely. Do not proceed."
            })
            
        # 4. Thermal Runaway Risk
        if temperature_celsius > 150.0 and len(step_reagents) > 1:
            hazards.append({
                "type": "KINETIC",
                "severity": "MEDIUM",
                "description": f"High planned temperature ({temperature_celsius}°C) approaches decomposition points for many organics.",
                "recommendation": "Verify thermal stability (DSC data) of all reagents at this temperature."
            })
            
        return hazards

    def simulate_plan(self, steps_data: list[dict[str, Any]]) -> dict[str, Any]:
        """Simulate an entire synthesis plan sequentially.
        
        Args:
            steps_data: List of step dictionaries containing 'reagents' and 'temperature_celsius'.
            
        Returns:
            Dict mapping step indices to detected hazards.
        """
        results = {}
        for idx, step in enumerate(steps_data):
            reagents = [r.get("name", "") for r in step.get("reagents", [])]
            temp = float(step.get("temperature", 25.0)) # Extract temp if provided, else default
            
            # Simple temp extraction from description if not explicit
            desc = step.get("description", "").lower()
            if "reflux" in desc and "water" in map(str.lower, reagents):
                temp = 100.0
            elif "ice bath" in desc or "0 °c" in desc or "0 c" in desc or "0°c" in desc:
                temp = 0.0
            elif "heat to" in desc:
                import re
                match = re.search(r"heat to (\d+) ?°?c", desc)
                if match:
                    temp = float(match.group(1))
            
            step_hazards = self.simulate_step(reagents, temp)
            if step_hazards:
                results[idx + 1] = step_hazards
                
        return results

# Expose a singleton-like instance for tools
default_simulator = ChemicalSimulator()

def run_simulation(steps_data: list[dict[str, Any]]) -> dict[str, Any]:
    """Helper function to run the simulation across steps."""
    return default_simulator.simulate_plan(steps_data)
