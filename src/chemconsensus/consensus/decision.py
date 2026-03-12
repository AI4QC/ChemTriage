"""Decision Engine — Trust-Weighted Arbitration (TWA) and decision modulation."""

import logging
from typing import Any, Optional
from chemconsensus import constants

from chemconsensus.models.schemas import (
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
        p_params = physics_config.get("protocol_parameters", {})
        
        self.twa_floor = p_params.get("twa_floor_confidence", constants.TWA_FLOOR_CONFIDENCE)
        self.twa_skeptic = p_params.get("twa_skepticism_threshold", constants.TWA_SKEPTICISM_THRESHOLD)
        self.blind_penalty = p_params.get("blindbox_penalty_factor", constants.BLINDBOX_PENALTY_FACTOR)
        self.blind_keywords = p_params.get("blind_keywords", constants.BLIND_KEYWORDS)
        
        # Phase 50: Absolute Zero Skepticism
        self.physics_skeptic_trigger = p_params.get("physics_skepticism_trigger", constants.PHYSICS_SKEPTIC_TRIGGER)
        self.physics_skeptic_boost = p_params.get("physics_skepticism_boost", constants.PHYSICS_SKEPTIC_BOOST)

    def apply_twa(
        self,
        decision: ConsensusDecision,
        reasoning: str,
        alert_msg: str,
        merged_report: SafetyReport,
        weighted_confidence: float,
        physics_confidence: Optional[PhysicsConfidence] = None
    ) -> tuple[ConsensusDecision, str, str]:
        """Modulate the arbiter's decision based on infrastructure trust and risk entropy."""
        
        confidence = (merged_report.confidence_score + weighted_confidence) / constants.CONFIDENCE_AVG_DIVISOR
        risk = merged_report.overall_risk
        
        # Check for Infrastructure Blindness / Degradation
        is_blind = any(
            any(kw in issue.description.lower() for kw in self.blind_keywords)
            for issue in merged_report.issues
        )
        
        if is_blind:
            logger.warning(constants.DECISION_BLIND_ALERT)
            confidence *= self.blind_penalty
        
        # 1. Hard Floor: If confidence is too low, we cannot approve anything.
        if confidence < self.twa_floor:
            return (
                ConsensusDecision.ESCALATE,
                f"{constants.DECISION_TRUST_FAILURE_PREFIX}{reasoning}",
                constants.DECISION_TRUST_FAIL_MSG.format(conf=confidence, prec=constants.PRECISION_COEFF)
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
                    f"{constants.DECISION_CONSERVATIVE_PREFIX}{reasoning}",
                    constants.DECISION_TRUST_DEGRADATION_MSG.format(conf=confidence, prec=constants.PRECISION_COEFF)
                )
        
        return decision, reasoning, alert_msg
