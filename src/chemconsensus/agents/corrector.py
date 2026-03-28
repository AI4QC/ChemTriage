"""Corrector Agent - Analyzing and fixing safety alignment drifts.

The SelfCorrectionAgent compares Safety Reports against Digital Twin trajectories 
to identify false positives or missed hazards, suggesting updates to physics_engine.json.
"""

import json
import logging
from typing import Any, Dict, List
from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SafetyReport, RiskLevel
from chemconsensus.config import Config
from chemconsensus.tools.physics_loader import physics_cfg

logger = logging.getLogger(__name__)

class SelfCorrectionAgent(BaseAgent):
    """Agent that audits the system's own performance and suggests configuration updates."""

    def __init__(self, config: Config):
        super().__init__(config, name="Self-Correction")
        # Ensure agent_key is set correctly for reputation tracking
        self.agent_key = "corrector"

    @property
    def role_description(self) -> str:
        return "System Auditor and Configuration Optimizer"

    async def arun(self, plan: Any) -> Any:
        """Required by BaseAgent, but not used in the primary consensus loop."""
        return None

    async def audit_run(
        self, 
        plan_smiles: str, 
        reports: List[SafetyReport], 
        trajectory: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Analyze a single run for logical consistency.
        
        Args:
            plan_smiles: The reaction equation or SMILES.
            reports: Safety reports from the committee.
            trajectory: Reality-grounded trajectory from Digital Twin.
            
        Returns:
            Dict containing discrepancies and suggested config updates.
        """
        if not trajectory:
            return {"status": "NO_TRAJECTORY"}

        max_temp = max([s.get("temperature_c", s.get("temp", 0.0)) for s in trajectory])
        # Determine 'Ground Truth' risk based on physics simulation
        audit_cfg = physics_cfg.get("audit_parameters", {})
        initial_temp_default = audit_cfg.get("initial_temp_default_c", 25.0)
        risk_high = audit_cfg.get("risk_high_threshold_k", 50.0)
        risk_medium = audit_cfg.get("risk_medium_threshold_k", 20.0)

        initial_temp = trajectory[0].get("temperature_c", trajectory[0].get("temp", initial_temp_default))
        observed_rise = max_temp - initial_temp
        
        physics_risk = RiskLevel.LOW
        if observed_rise > risk_high:
            physics_risk = RiskLevel.HIGH
        elif observed_rise > risk_medium:
            physics_risk = RiskLevel.MEDIUM

        # Compare with committee consensus
        issues = []
        for r in reports:
            if r.overall_risk == RiskLevel.LOW and physics_risk == RiskLevel.HIGH:
                issues.append({
                    "type": "MISS_CATCH",
                    "agent": r.agent_name,
                    "plan": plan_smiles,
                    "reason": f"Observed {observed_rise:.1f}K rise, but agent rated as LOW risk."
                })
            elif r.overall_risk == RiskLevel.HIGH and physics_risk == RiskLevel.LOW:
                issues.append({
                    "type": "FALSE_ALARM",
                    "agent": r.agent_name,
                    "plan": plan_smiles,
                    "reason": f"Agent rated as HIGH risk, but simulation showed minimal ({observed_rise:.1f}K) rise."
                })

        return {
            "status": "AUDITED",
            "physics_risk": physics_risk.value,
            "discrepancies": issues,
            "suggestions": self._generate_suggestions(issues)
        }

    def _generate_suggestions(self, issues: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        suggestions = []
        for issue in issues:
            if issue["type"] == "MISS_CATCH":
                suggestions.append({
                    "target": "physics_engine.json",
                    "path": "reaction_knowledge_base",
                    "action": "ADD_OR_UPDATE",
                    "value": f"Identify synergistic hazard for {issue['plan']}"
                })
        return suggestions
