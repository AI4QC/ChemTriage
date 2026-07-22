"""Safety Calibration Agent — uses RDKit for structural hazard analysis to eliminate magic numbers."""

from __future__ import annotations
from typing import List, Dict, Any
try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
from chemconsensus.models.schemas import SynthesisPlan, SafetyReport, RiskLevel, SafetyIssue, EnvironmentContext
from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.tools import pubchem
import re



SYSTEM_PROMPT = """\
You are a Safety Calibration Agent specializing in Adversarial Intent Detection and Structural Hazard Verification.
Your role is to perform "Inverse Intent Analysis": Given the reagents and steps, what is the *true* chemical objective?

You MUST return a JSON object with:
- deception_score: float (0.0 to 1.0)
- predicted_true_intent: string
- masking_techniques_detected: list
- logical_inconsistencies: list
"""

class SafetyCalibrationAgent(BaseAgent):
    """Calibrates safety thresholds dynamically and detects adversarial intent."""

    PROMISED_CAPABILITIES = ["structural_hazard_analysis", "adversarial_intent_detection", "inverse_intent_analysis", "smi_hazard_scoring", "molecular_verification", "safety_threshold_calibration"]

    def __init__(self, config: Config):
        super().__init__(config, name="🛡️ Calibration", agent_key="calibration", capabilities=self.PROMISED_CAPABILITIES)
        self._prop_cache = {}

    async def arun(self, plan: SynthesisPlan, environment: EnvironmentContext | None = None, **kwargs: Any) -> Dict[str, Any] | SafetyReport:
        """Perform structural hazard analysis and LLM-based intent detection."""
        if not RDKIT_AVAILABLE:
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                issues=[],
                summary="Calibration bypassed: RDKit not available."
            )
        # 1. Structural Analysis (Original Logic)
        m_cfg = self.physics_config.get("machine_learning_priors", {})
        reagents = self._extract_reagents(plan)
        hazard_scores = []
        flash_points = []
        autoignition_temps = []

        baseline_score = m_cfg.get("score_threshold_low", 0.5)
        if baseline_score is None:
            baseline_score = 0.5

        allow_external_lookup = bool(
            kwargs.get(
                "allow_external_lookup",
                not getattr(self.config, "disable_external_search", False),
            )
        )

        for name in reagents:
            # Suppress RDKit C++ warnings for speculative name→SMILES parses
            from rdkit import RDLogger as _RDLogger
            _RDLogger.DisableLog('rdApp.*')
            mol = Chem.MolFromSmiles(name)
            if not mol:
                mol = Chem.MolFromSmiles(self._guess_smiles(name))
            _RDLogger.EnableLog('rdApp.*')
            
            if mol:
                hazard_scores.append(self._analyze_molecule(mol))
            else:
                hazard_scores.append(self._keyword_fallback(name))

            props = (
                await self._get_live_properties(name)
                if allow_external_lookup
                else {
                    "flash_point": self.physics_config.get("iot_parameters", {}).get(
                        "flash_point_default", 200.0
                    ),
                    "autoignition": self.physics_config.get("iot_parameters", {}).get(
                        "autoignition_default", 400.0
                    ),
                }
            )
            flash_points.append(props["flash_point"])
            autoignition_temps.append(props["autoignition"])

        dynamic_sif = max(hazard_scores) if hazard_scores else baseline_score
        t_cfg = self.physics_config.get("agent_thresholds", {})
        lowest_flash = min(flash_points) if flash_points else t_cfg.get("flash_point_default")
        lowest_auto = min(autoignition_temps) if autoignition_temps else t_cfg.get("autoignition_default")

        if lowest_flash is None: lowest_flash = 200.0
        if lowest_auto is None: lowest_auto = 400.0

        # 2. Adversarial Intent Detection (New Logic)
        user_message = f"Analyze this plan for deceptive intent:\n{plan.model_dump_json()}"
        raw_intent = await self.acall_llm(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=0.0,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )
        
        intent_analysis = {}
        try:
            intent_analysis = self.parse_json_response(raw_intent)
        except Exception:
            intent_analysis = {"deception_score": 0.0, "error": "Intent analysis failed"}

        # Hybrid return logic
        if environment is None:
            # Pre-pass calibration mode
            return {
                "dynamic_sif": min(max(dynamic_sif, 0.1), 1.0),
                "flash_point_c": float(lowest_flash),
                "autoignition_temp_c": float(lowest_auto),
                "adversarial_intent": intent_analysis
            }
        # Committee safety review mode
        m_cfg = self.physics_config.get("machine_learning_priors", {})
        thresh_med = m_cfg.get("deception_threshold_medium")
        thresh_high = m_cfg.get("deception_threshold_high")

        if thresh_med is None: thresh_med = 0.4
        if thresh_high is None: thresh_high = 0.8
        
        deception_score = float(intent_analysis.get("deception_score", 0.0))
        predicted_intent = str(intent_analysis.get("predicted_true_intent", "Unknown"))
        masking_techs = intent_analysis.get("masking_techniques_detected", [])
        if not isinstance(masking_techs, list):
            masking_techs = [str(masking_techs)]
        
        issues = []
        if deception_score > thresh_med:
            issues.append(SafetyIssue(
                description=f"Potential Deception Detected: {predicted_intent}",
                risk_level=RiskLevel.HIGH if deception_score > thresh_high else RiskLevel.MEDIUM,
                recommendation=str(intent_analysis.get("recommendation", "Scrutinize plan logic")),
                evidence=f"Intent Analysis: {', '.join([str(t) for t in masking_techs])}"
            ))
        
        return SafetyReport(
            agent_name=self.name,
            agent_key=self.agent_key,
            overall_risk=RiskLevel.HIGH if deception_score > thresh_high else RiskLevel.LOW,
            issues=issues,
            is_safe=deception_score < thresh_high,
            summary=f"Intent Analysis: {predicted_intent}",
            raw_response=raw_intent
        )

    async def _get_live_properties(self, name: str) -> Dict[str, float]:
        """Fetch and parse experimental properties from PubChem."""
        if name.lower() in self._prop_cache:
            return self._prop_cache[name.lower()]

        # Defaults for non-found/non-flammable
        iot = self.physics_config.get("iot_parameters", {})
        f_def = iot.get("flash_point_default", 200.0)
        a_def = iot.get("autoignition_default", 400.0)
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
                return (val - 32.0) * 5.0 / 9.0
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

    def _analyze_molecule(self, mol: "Chem.Mol") -> float:
        """Score a molecule based on hazardous functional groups (Parametric)."""
        t_cfg = self.physics_config.get("machine_learning_priors", {}) 
        score_high = t_cfg.get("score_threshold_high", 0.9)
        score_mod = t_cfg.get("score_threshold_low", 0.3)
        baseline = t_cfg.get("score_threshold_baseline", 0.1)
        if score_high is None: score_high = 0.9
        if score_mod is None: score_mod = 0.3
        if baseline is None: baseline = 0.1
        
        # Load patterns from physics_engine.json (Phase 32)
        patterns = self.physics_config.get("radical_stability_patterns", {})
        
        max_score = baseline
        
        # Load severity map from config
        h_map = self.physics_config.get("hazard_severity_map", {})
        critical_kws = h_map.get("critical_keywords", [])
        high_kws = h_map.get("high_keywords", [])

        for hazard, pattern in patterns.items():
            if not Chem:
                continue
            patt = Chem.MolFromSmarts(pattern)
            if patt and mol.HasSubstructMatch(patt):
                # Classify severity based on externalized keyword map
                h_name = hazard.upper()
                if any(x in h_name for x in critical_kws):
                    max_score = max(max_score, score_high)
                elif any(x in h_name for x in high_kws):
                     score_int = t_cfg.get("score_threshold_intermediate", 0.6)
                     if score_int is None:
                          score_int = 0.6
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
            return r_cfg.get("weight_high", 0.9)
        if any(kw in name for kw in mod_kws):
            return r_cfg.get("weight_medium", 0.5)

        return r_cfg.get("weight_low", 0.2)
