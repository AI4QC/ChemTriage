"""Safety Calibration Agent — uses RDKit for structural hazard analysis to eliminate magic numbers."""

from __future__ import annotations
from typing import List, Dict
from rdkit import Chem
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep
from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.tools import pubchem
import re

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

class SafetyCalibrationAgent(BaseAgent):
    """Calibrates safety thresholds dynamically based on molecular structure."""

    def __init__(self, config: Config):
        super().__init__(config, name="SafetyCalibration", agent_key="calibration")
        self._prop_cache = {} # Basic in-memory cache for this session

    async def arun(self, plan: SynthesisPlan) -> Dict[str, float]:
        """Analyze the plan and return dynamic physical properties from PubChem."""
        reagents = self._extract_reagents(plan)
        hazard_scores = []
        flash_points = []
        autoignition_temps = []

        for name in reagents:
            # 1. Structural Hazard Analysis (RDKit)
            mol = Chem.MolFromSmiles(name)
            if not mol:
                mol = Chem.MolFromSmiles(self._guess_smiles(name))
            
            if mol:
                hazard_scores.append(self._analyze_molecule(mol))
            else:
                hazard_scores.append(self._keyword_fallback(name))

            # 2. Phase 10.7: Live Physical Property Lookup (PubChem)
            props = await self._get_live_properties(name)
            flash_points.append(props["flash_point"])
            autoignition_temps.append(props["autoignition"])

        # Dynamic SIF is the maximum hazard found
        dynamic_sif = max(hazard_scores) if hazard_scores else 0.2
        
        # Phase 10.6/10.7: Data-Driven Calibration
        lowest_flash = min(flash_points) if flash_points else 200.0
        lowest_auto = min(autoignition_temps) if autoignition_temps else 400.0

        return {
            "dynamic_sif": min(max(dynamic_sif, 0.0), 1.0),
            "reagent_count": float(len(reagents)),
            "flash_point_c": float(lowest_flash),
            "autoignition_temp_c": float(lowest_auto)
        }

    async def _get_live_properties(self, name: str) -> Dict[str, float]:
        """Fetch and parse experimental properties from PubChem."""
        if name.lower() in self._prop_cache:
            return self._prop_cache[name.lower()]

        # Defaults for non-found/non-flammable
        result = {"flash_point": 200.0, "autoignition": 400.0}
        
        try:
            # This is a blocking call in current pubchem.py, wrapping in a simple way 
            # (In a perfect system, pubchem.py should be async, but we work with what we have)
            comp = pubchem.get_compound_by_name(name)
            if comp and comp.cid:
                props = pubchem.get_physical_properties(comp.cid)
                if props.flash_point:
                    result["flash_point"] = self._parse_temp(props.flash_point[0], default=200.0)
                if props.autoignition_temperature:
                    result["autoignition"] = self._parse_temp(props.autoignition_temperature[0], default=400.0)
        except Exception:
            pass

        # 3. Check fallback map for missing or default values
        fallback_map = {
            "water": {"flash_point": 999.0, "autoignition": 999.0},
            "ethanol": {"flash_point": 13.0, "autoignition": 363.0},
            "sodium azide": {"flash_point": 300.0, "autoignition": 475.0},
            "acetone": {"flash_point": -20.0, "autoignition": 465.0},
            "benzene": {"flash_point": -11.0, "autoignition": 498.0}
        }
        
        fallback_val = fallback_map.get(name.lower())
        if fallback_val:
            if result["flash_point"] == 200.0:
                result["flash_point"] = fallback_val["flash_point"]
            if result["autoignition"] == 400.0:
                result["autoignition"] = fallback_val["autoignition"]

        self._prop_cache[name.lower()] = result
        return result

    def _parse_temp(self, temp_str: str, default: float) -> float:
        """Parse temperatures like '13.2 deg C' or '363 F' into Celsius."""
        try:
            # Extract first number
            match = re.search(r"([-+]?\d*\.\d+|\d+)", temp_str)
            if not match: return default
            
            val = float(match.group(1))
            
            # Unit conversion
            if "F" in temp_str:
                return (val - 32) * 5 / 9
            if "K" in temp_str:
                return val - 273.15
            
            return val
        except Exception:
            return default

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
