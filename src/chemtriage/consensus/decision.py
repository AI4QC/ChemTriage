"""Decision Engine — Trust-Weighted Arbitration (TWA) and decision modulation."""

import logging
from typing import Any, Optional


from chemtriage.models.schemas import (
    ConsensusDecision,
    RiskLevel,
    SafetyReport,
    PhysicsConfidence,
)

logger = logging.getLogger(__name__)

class DecisionEngine:
    """Orchestrates Trust-Weighted Arbitration and conservative decision overrides."""

    def __init__(self, physics_config: dict[str, Any]):
        self.physics_config = physics_config
        # Hierarchy: DecisionConfig -> protocol_parameters -> init overrides
        d_cfg = physics_config.get("decision_settings") or physics_config.get("protocol_parameters") or {}
        
        self.twa_floor = float(d_cfg.get("twa_floor_confidence", 0.4))
        self.twa_skeptic = float(d_cfg.get("twa_skepticism_threshold", 0.7))
        self.blind_penalty = float(d_cfg.get("blindbox_penalty_factor", 0.5))
        self.blind_keywords = d_cfg.get("blind_keywords", ["sensor blind", "camera blind", "sensor blocked", "vision compromised", "infrastructure degraded", "sensor failure"])
        
        # Phase 50: Absolute Zero Skepticism
        self.physics_skeptic_trigger = float(d_cfg.get("physics_skepticism_trigger", 0.6))
        self.physics_skeptic_boost = float(d_cfg.get("physics_skepticism_boost", 0.1))

    def apply_twa(
        self,
        decision: ConsensusDecision,
        reasoning: str,
        alert_msg: str,
        merged_report: SafetyReport,
        weighted_confidence: float,
        physics_confidence: Optional[PhysicsConfidence] = None,
        assessment_evidence: Any | None = None,
    ) -> tuple[ConsensusDecision, str, str]:
        """Modulate the arbiter's decision based on infrastructure trust and risk entropy."""

        # Assessment-only workflows use explicit hazard/control/evidence states
        # rather than inferring semantics from severity alone.
        if assessment_evidence is not None:
            recommended = assessment_evidence.recommended_decision(decision)
            if recommended != assessment_evidence.recommended_decision():
                return (
                    recommended,
                    f"[GOAL REVIEW: {recommended.value.upper()}] {reasoning}",
                    alert_msg,
                )
            explanation = assessment_evidence.decision_explanation()
            prefix = f"[EVIDENCE POLICY: {recommended.value.upper()}] {explanation}"
            if recommended == ConsensusDecision.ESCALATE:
                return (
                    recommended,
                    f"{prefix} Verification required. Arbiter advisory: {reasoning}",
                    "Decision-critical evidence or control verification is incomplete; obtain the named evidence before execution.",
                )
            if recommended == ConsensusDecision.REJECT:
                return (
                    recommended,
                    f"{prefix} Arbiter advisory: {reasoning}",
                    "A grounded, confirmed, decision-critical uncontrolled defect was identified; revise the plan before execution.",
                )
            return recommended, f"{prefix} Arbiter advisory: {reasoning}", ""
        
        confidence = (merged_report.confidence_score + weighted_confidence) / 2.0
        risk = merged_report.overall_risk
        
        # Phase 2: Redline Expert Veto (Absolute Safety Redlines)
        redline_experts = self.physics_config.get("routing_parameters", {}).get("mandatory_experts_chemical", ["toxicologist", "fire_safety"])
        
        veto_triggered = False
        veto_reason = ""
        
        # Check sub-reports for critical risks from redline experts
        if hasattr(merged_report, 'sub_reports') and merged_report.sub_reports:
            for sub in merged_report.sub_reports:
                # Normalize agent key for comparison; guard against None/non-string values
                agent_name = getattr(sub, 'agent_name', None)
                if not isinstance(agent_name, str):
                    agent_name = "unknown"
                raw_key = getattr(sub, 'agent_key', None)
                agent_key = raw_key if isinstance(raw_key, str) else agent_name.lower().replace(" ", "_")
                if any(rl in agent_key for rl in redline_experts) and sub.overall_risk == RiskLevel.CRITICAL:
                    veto_triggered = True
                    veto_reason = f"REDLINE VETO: {agent_name} reported CRITICAL risk. Arbiter decision overridden."
                    break
        
        if veto_triggered:
            logger.warning(f"Expert Veto Triggered: {veto_reason}")
            return (
                ConsensusDecision.ESCALATE,
                f"[{veto_reason}] {reasoning}",
                "SAFETY REDLINE BREACH: A critical expert warning was detected. Automatic escalation to human supervisor required."
            )
        
        # Check for Infrastructure Blindness / Degradation
        is_blind = any(
            any(kw in issue.description.lower() for kw in self.blind_keywords)
            for issue in merged_report.issues
        )
        
        if is_blind:
            logger.warning("Infrastructure Blindness/Degradation detected. Reducing confidence scores.")
            confidence *= self.blind_penalty
        
        # 1. Hard Floor: If confidence is too low, we cannot approve anything.
        if confidence < self.twa_floor:
            return (
                ConsensusDecision.ESCALATE,
                f"[TRUST FAILURE] {reasoning}",
                f"Confidence score {confidence:.2f} is below trust floor. Escalating for human safety audit."
            )
        
        # 2. Threshold Modulation for APPROVE decisions
        current_skepticism = self.twa_skeptic
        
        # Inject physics-based skepticism
        if physics_confidence and physics_confidence.overall_score < self.physics_skeptic_trigger:
             logger.info(f"‼ Physics confidence low ({physics_confidence.overall_score:.2f}). Increasing TWA skepticism.")
             current_skepticism += self.physics_skeptic_boost

        if decision == ConsensusDecision.APPROVE:
            # If trust is low or infrastructure is compromised, and there's ANY non-trivial risk, downgrade.
            if (confidence < current_skepticism or is_blind) and risk != RiskLevel.LOW:
                return (
                    ConsensusDecision.ESCALATE,
                    f"[CONSERVATIVE MODULATION] {reasoning}",
                    f"Risk detected with sub-optimal confidence ({confidence:.2f}). Downgrading to ESCALATE for safety."
                )
        
        return decision, reasoning, alert_msg
