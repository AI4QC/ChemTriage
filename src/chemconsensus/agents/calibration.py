"""Safety Calibration Agent — uses RDKit for structural hazard analysis to eliminate magic numbers."""

from __future__ import annotations
from typing import List, Dict, Any
from rdkit import Chem
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep
from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.tools import pubchem
import re
from chemconsensus import constants

# SMARTS patterns for common hazardous functional groups (Standard Chemical Definitions)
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

        m_cfg = self.physics_config.get("machine_learning_priors", {})
        baseline_score = m_cfg.get("score_threshold_low", constants.SCORE_THRESH_BASELINE)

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
        dynamic_sif = max(hazard_scores) if hazard_scores else baseline_score
        
        # Phase 10.6/10.7: Data-Driven Calibration
        iot = self.physics_config.get("iot_parameters", {})
        lowest_flash = min(flash_points) if flash_points else iot.get("flash_point_default", constants.FLASH_POINT_DEFAULT)
        lowest_auto = min(autoignition_temps) if autoignition_temps else iot.get("autoignition_default", constants.AUTOIGNITION_DEFAULT)

        return {
            "dynamic_sif": min(max(dynamic_sif, constants.MIN_SIF), constants.MAX_SIF),
            "reagent_count": float(len(reagents)),
            "flash_point_c": float(lowest_flash),
            "autoignition_temp_c": float(lowest_auto)
        }

    async def _get_live_properties(self, name: str) -> Dict[str, float]:
        """Fetch and parse experimental properties from PubChem."""
        if name.lower() in self._prop_cache:
            return self._prop_cache[name.lower()]

        # Defaults for non-found/non-flammable
        iot = self.physics_config.get("iot_parameters", {})
        f_def = iot.get("flash_point_default", constants.FLASH_POINT_DEFAULT)
        a_def = iot.get("autoignition_default", constants.AUTOIGNITION_DEFAULT)
        result = {"flash_point": f_def, "autoignition": a_def}
        
        try:
            comp = pubchem.get_compound_by_name(name)
            if comp and comp.cid:
                props = pubchem.get_physical_properties(comp.cid)
                if props.flash_point:
                    result["flash_point"] = self._parse_temp(props.flash_point[0], default=f_def)
                if props.autoignition_temperature:
                    result["autoignition"] = self._parse_temp(props.autoignition_temperature[0], default=a_def)
        except Exception:
            pass

        # 3. Check fallback map from config (Phase 25)
        reagent_props = self.physics_config.get("reagent_properties", {})
        fallback_val = reagent_props.get(name.lower())
        
        if fallback_val:
            if result["flash_point"] == f_def and "flash_point" in fallback_val:
                result["flash_point"] = fallback_val["flash_point"]
            if result["autoignition"] == a_def and "autoignition" in fallback_val:
                result["autoignition"] = fallback_val["autoignition"]

        self._prop_cache[name.lower()] = result
        return result

    def _parse_temp(self, temp_str: str, default: float) -> float:
        """Parse temperatures like '13.2 deg C' or '363 F' into Celsius."""
        try:
            match = re.search(r"([-+]?\d*\.\d+|\d+)", temp_str)
            if not match: return default
            val = float(match.group(1))
            
            if "F" in temp_str:
                return (val - constants.FAHRENHEIT_OFFSET) * 5 / 9
            if "K" in temp_str:
                return val - constants.KELVIN_OFFSET
            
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
        """Score a molecule based on hazardous functional groups (Parametric)."""
        m_cfg = self.physics_config.get("agent_thresholds", {}) 
        score_high = m_cfg.get("score_threshold_high", constants.SCORE_THRESH_HIGH)
        score_mod = m_cfg.get("score_threshold_low", constants.SCORE_THRESH_LOW)
        baseline = m_cfg.get("score_threshold_baseline", constants.SCORE_THRESH_BASELINE)
        
        # Load patterns from physics_engine.json (Phase 32)
        patterns = self.physics_config.get("radical_stability_patterns", {})
        
        max_score = baseline
        
        for hazard, pattern in patterns.items():
            patt = Chem.MolFromSmarts(pattern)
            if patt and mol.HasSubstructMatch(patt):
                # Classify severity based on known hazardous classes
                if any(x in hazard.upper() for x in ["AZIDE", "PEROXIDE", "EXPLOSIVE", "PERCHLORATE", "FULMINATE", "OZONIDE"]):
                    max_score = max(max_score, score_high)
                elif any(x in hazard.upper() for x in ["CYANIDE", "DIAZO", "HYDRAZINE", "NITROSO"]):
                    score_int = m_cfg.get("score_threshold_intermediate", constants.SCORE_THRESH_INTERMEDIATE)
                    max_score = max(max_score, score_int)
                else:
                    max_score = max(max_score, score_mod)
        
        return max_score

    def _guess_smiles(self, name: str) -> str:
        """Fallback for molecules not easily parsed as SMILES."""
        return self.physics_config.get("common_reagents_smiles", {}).get(name.lower(), "")

    def _keyword_fallback(self, name: str) -> float:
        r_cfg = self.physics_config.get("routing_parameters", {})
        high_kws = r_cfg.get("high_hazard_keywords", [])
        mod_kws = r_cfg.get("moderate_hazard_keywords", [])
        
        name = name.lower()
        if any(kw in name for kw in high_kws):
            return r_cfg.get("weight_high", constants.RISK_WEIGHT_HIGH)
        if any(kw in name for kw in mod_kws):
            return r_cfg.get("weight_medium", constants.RISK_WEIGHT_MEDIUM)
        
        return r_cfg.get("weight_low", constants.RISK_WEIGHT_LOW)
