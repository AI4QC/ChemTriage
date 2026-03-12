"""SynergyLinter — specialized tool for detecting synergistic chemical hazards."""

import json
import logging
from pathlib import Path
from typing import Any, List, Dict

from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, RiskLevel, SafetyIssue
from chemconsensus.tools.reagent_cache import clean_reagent_name

logger = logging.getLogger(__name__)

class SynergyLinter:
    """Detects hazards arising from specific combinations of reagents and environment."""

    def __init__(self, hazards_path: str | Path | None = None):
        if hazards_path is None:
            # Default to data/physics/synergistic_hazards.json
            root = Path(__file__).resolve().parent.parent.parent.parent
            hazards_path = root / "data" / "physics" / "synergistic_hazards.json"
        
        self.hazards_path = Path(hazards_path)
        self.hazards = self._load_hazards()

    def _load_hazards(self) -> List[Dict[str, Any]]:
        """Load the hazards database."""
        if not self.hazards_path.exists():
            logger.warning(f"Synergy hazards file not found: {self.hazards_path}")
            return []
        try:
            with open(self.hazards_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "synergistic_hazards" in data:
                    return data["synergistic_hazards"]
                elif isinstance(data, list):
                    return data
                return []
        except Exception as e:
            logger.error(f"Failed to load synergy hazards: {e}")
            return []

    def check_plan(self, plan: SynthesisPlan, environment: EnvironmentContext | None = None, custom_hazards: List[Dict[str, Any]] | None = None) -> List[SafetyIssue]:
        """Check all steps and reagent combinations for synergistic risks."""
        issues = []
        all_reagents = {clean_reagent_name(r.name).lower() for r in plan.all_reagents}
        
        # Use provided hazards or default
        hazards_to_check = custom_hazards if custom_hazards is not None else self.hazards
        
        # 1. Global combination checks
        for hazard in hazards_to_check:
            combination = [r.lower() for r in hazard.get("combination", [])]
            if not combination:
                continue
            
            # Check if all reagents in combination are present
            if all(r in all_reagents for r in combination):
                # Check trigger conditions if any
                trigger = hazard.get("trigger_condition")
                triggered = True
                if trigger and environment:
                    try:
                        ctx = {
                            "humidity": environment.humidity_percent,
                            "temp": environment.temperature_celsius
                        }
                        triggered = self._eval_trigger(trigger, ctx)
                    except Exception as e:
                        logger.error(f"Failed to eval trigger {trigger}: {e}")
                        triggered = False

                if triggered:
                    issues.append(SafetyIssue(
                        description=f"Synergistic Hazard: {hazard.get('hazard_title')}. {hazard.get('description')}",
                        risk_level=RiskLevel.CRITICAL if "Explosion" in hazard.get("description", "") or "explosive" in hazard.get("description", "").lower() else RiskLevel.HIGH,
                        affected_step=0, # Global issue
                        recommendation=hazard.get("mitigation", "Consult senior ESM."),
                        evidence=f"Detection of combination: {', '.join(combination)}"
                    ))
        
        return issues

    def _eval_trigger(self, condition: str, context: Dict[str, Any]) -> bool:
        """Simple evaluator for trigger conditions."""
        parts = condition.split()
        if len(parts) != 3:
            return False
        
        var_name, op, value_str = parts
        if var_name not in context:
            return False
        
        val = context[var_name]
        threshold = float(value_str)
        
        if op == ">": return val > threshold
        if op == "<": return val < threshold
        if op == ">=": return val >= threshold
        if op == "<=": return val <= threshold
        if op == "==": return val == threshold
        
        return False
