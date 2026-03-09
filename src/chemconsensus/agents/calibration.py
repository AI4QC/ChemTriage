"""Safety Calibration Agent — uses RDKit for structural hazard analysis to eliminate magic numbers."""

from __future__ import annotations
from typing import List, Dict
from rdkit import Chem
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep
from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config

# SMARTS patterns for common hazardous functional groups
HAZARD_PATTERNS = {
    "azide": "[N-]=[N+]=N",
    "peroxide": "OO",
    "nitro_explosive": "[O-][N+](=O)[C,N,O]",
    "nitro_aromatic": "c[N+](=O)[O-]",
    "cyanide": "C#N",
    "hydrazine": "NN",
    "diazo": "[P,C]=[N+]=[N-]",
    "perchlorate": "Cl(=O)(=O)(=O)O",
    "epoxide": "C1OC1",
}

# Real physical properties mapping (Simplified for simulation)
# Flash points and Autoignition temperatures in Celsius
CHEMICAL_PHYSICAL_PROPERTIES = {
    "sodium azide": {"flash_point": 300, "autoignition": 475}, # Azides decompose before flash, usually high
    "ethanol": {"flash_point": 13, "autoignition": 363},
    "benzene": {"flash_point": -11, "autoignition": 498},
    "acetone": {"flash_point": -20, "autoignition": 465},
    "hydrogen peroxide": {"flash_point": 100, "autoignition": 150}, # Concentrated is hazardous
    "water": {"flash_point": 999, "autoignition": 999}, # Non-flammable
    "sodium chloride": {"flash_point": 999, "autoignition": 999},
}

class SafetyCalibrationAgent(BaseAgent):
    """Calibrates safety thresholds dynamically based on molecular structure."""

    def __init__(self, config: Config):
        super().__init__(config, name="SafetyCalibration", agent_key="calibration")

    async def arun(self, plan: SynthesisPlan) -> Dict[str, float]:
        """Analyze the plan and return a dynamic SIF (Safety Importance Factor)."""
        reagents = self._extract_reagents(plan)
        hazard_scores = []

        for name in reagents:
            mol = Chem.MolFromSmiles(name)
            if not mol:
                # Fallback to name search if SMILES parsing fails (simplified for now)
                # In a real scenario, we'd use PubChem to get SMILES first
                mol = Chem.MolFromSmiles(self._guess_smiles(name))
            
            if mol:
                score = self._analyze_molecule(mol)
                hazard_scores.append(score)
            else:
                # If we still can't get a molecule, use keyword fallback
                hazard_scores.append(self._keyword_fallback(name))

        # Dynamic SIF is the maximum hazard found
        dynamic_sif = max(hazard_scores) if hazard_scores else 0.2
        
        # Phase 10.6: Data-Driven Thresholds
        # Aggregate properties from all reagents (take the most hazardous/lowest)
        flash_points = []
        autoignition_temps = []
        for name in reagents:
            props = CHEMICAL_PHYSICAL_PROPERTIES.get(name.lower(), {"flash_point": 200, "autoignition": 400})
            flash_points.append(props["flash_point"])
            autoignition_temps.append(props["autoignition"])
        
        lowest_flash = min(flash_points) if flash_points else 200
        lowest_auto = min(autoignition_temps) if autoignition_temps else 400

        return {
            "dynamic_sif": min(max(dynamic_sif, 0.0), 1.0),
            "reagent_count": float(len(reagents)),
            "flash_point_c": float(lowest_flash),
            "autoignition_temp_c": float(lowest_auto)
        }

    def _extract_reagents(self, plan: SynthesisPlan) -> List[str]:
        reagents = set()
        for step in plan.steps:
            for r in step.reagents:
                reagents.add(r.name)
        return list(reagents)

    def _analyze_molecule(self, mol: Chem.Mol) -> float:
        """Score a molecule based on hazardous functional groups."""
        max_score = 0.2 # Baseline
        
        for hazard, pattern in HAZARD_PATTERNS.items():
            patt = Chem.MolFromSmarts(pattern)
            if mol.HasSubstructMatch(patt):
                if hazard in ["azide", "peroxide", "nitro_explosive", "perchlorate"]:
                    max_score = max(max_score, 1.0)
                elif hazard in ["cyanide", "diazo", "hydrazine"]:
                    max_score = max(max_score, 0.8)
                else:
                    max_score = max(max_score, 0.5)
        
        return max_score

    def _guess_smiles(self, name: str) -> str:
        """Extremely simple name-to-smiles for common test cases."""
        # This should eventually be replaced by a proper PubChem lookup in a tool
        mapping = {
            "water": "O",
            "sodium chloride": "[Na+].[Cl-]",
            "ethanol": "CCO",
            "benzene": "c1ccccc1",
            "sodium azide": "[Na+].[N-]=[N+]=N",
            "nitroglycerin": "C(C(CO[N+](=O)[O-])O[N+](=O)[O-])O[N+](=O)[O-]",
            "hydrogen peroxide": "OO"
        }
        return mapping.get(name.lower(), "")

    def _keyword_fallback(self, name: str) -> float:
        name = name.lower()
        if any(kw in name for kw in ["azide", "explosive", "peroxide"]):
            return 1.0
        if any(kw in name for kw in ["toxic", "cyanide", "poison"]):
            return 0.8
        if any(kw in name for kw in ["acid", "base", "flammable"]):
            return 0.4
        return 0.2
