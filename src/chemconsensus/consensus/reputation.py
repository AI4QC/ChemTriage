"""Reputation Manager — handles agent alignment and reputation adjustments."""

import logging
from typing import Any, Optional
from chemconsensus import constants

from chemconsensus.models.schemas import (
    ConsensusDecision,
    SafetyReport,
)

logger = logging.getLogger(__name__)

class ReputationManager:
    """Manages agent reputation scores and adversarial de-biasing."""

    def __init__(self, physics_config: dict[str, Any]):
        self.physics_config = physics_config
        p_params = physics_config.get("protocol_parameters", {})
        
        self.rep_inc_align = p_params.get("reputation_increment_alignment", constants.REP_INC_ALIGN)
        self.rep_inc_catch = p_params.get("reputation_increment_good_catch", constants.REP_INC_CATCH)
        self.rep_pen_alarm = p_params.get("reputation_penalty_alarmist", constants.REP_PEN_ALARMIST)
        self.rep_pen_miss = p_params.get("reputation_penalty_miss", constants.REP_PEN_MISS)
        self.rep_min = p_params.get("reputation_min", constants.REP_MIN_LIMIT)
        self.rep_max = p_params.get("reputation_max", constants.REP_MAX_LIMIT)
        
        self.slug_length = p_params.get("reputation_slug_length", constants.REPUTATION_SLUG_LEN)
        
        self.reputations: dict[str, float] = {}

    def initialize_agents(self, agent_keys: list[str]):
        """Initialize agents with default reputation values."""
        p_params = self.physics_config.get("protocol_parameters", {})
        init_rep = p_params.get("initial_reputation", constants.DEFAULT_INITIAL_REPUTATION)
        for key in agent_keys:
            if key not in self.reputations:
                self.reputations[key] = init_rep

    def get_reputation(self, agent_key: str) -> float:
        """Get the current reputation of an agent."""
        return self.reputations.get(agent_key, constants.DEFAULT_REPUTATION)

    def update_reputations(
        self, 
        reports: list[SafetyReport], 
        final_decision: ConsensusDecision
    ):
        """Update agent reputation based on alignment with the final decision."""
        # Identification of "Unique vs Redundant" findings for adversarial rewards
        issue_registry = {}
        for r in reports:
            for issue in r.issues:
                # Use a normalized slug for comparison
                desc_slug = issue.description.lower().strip()[:self.slug_length]
                issue_registry[desc_slug] = issue_registry.get(desc_slug, constants.ZERO_INT) + constants.INCREMENT
        
        for r in reports:
            agent_key = getattr(r, constants.REP_AGENT_KEY_STR, r.agent_name) # Fallback to name if key missing
            if agent_key not in self.reputations:
                continue
                
            severity_map = {
                constants.RISK_LEVEL_LOW_STR: constants.SEVERITY_LOW, 
                constants.RISK_LEVEL_MEDIUM_STR: constants.SEVERITY_MEDIUM, 
                constants.RISK_LEVEL_HIGH_STR: constants.SEVERITY_HIGH, 
                constants.RISK_LEVEL_CRITICAL_STR: constants.SEVERITY_CRITICAL
            }
            severity = severity_map.get(r.overall_risk.value, constants.SEVERITY_LOW)
            
            unique_finds = constants.ZERO_INT
            redundant_finds = constants.ZERO_INT
            for issue in r.issues:
                desc_slug = issue.description.lower().strip()[:self.slug_length]
                if issue_registry.get(desc_slug, constants.ZERO_INT) == constants.UNIT_INT:
                    unique_finds += constants.INCREMENT
                else:
                    redundant_finds += constants.INCREMENT

            current_rep = self.reputations[agent_key]

            if final_decision == ConsensusDecision.APPROVE:
                if severity == constants.SEVERITY_LOW: # Aligned (Low risk)
                    new_rep = min(self.rep_max, current_rep + self.rep_inc_align)
                elif severity >= constants.SEVERITY_HIGH: # Alarmist (High risk but approved)
                    new_rep = max(self.rep_min, current_rep - self.rep_pen_alarm)
                else:
                    new_rep = current_rep
            elif final_decision in [ConsensusDecision.REJECT, ConsensusDecision.ESCALATE]:
                if severity >= constants.SEVERITY_HIGH: # Good catch
                    # Adversarial bonus for unique finds
                    bonus = (unique_finds * self.rep_inc_catch * constants.REP_UNIQUE_BONUS_MULT) + (redundant_finds * self.rep_inc_catch * constants.REP_REDUNDANT_BONUS_MULT)
                    new_rep = min(self.rep_max, current_rep + bonus)
                    if unique_finds > constants.ZERO_INT:
                        logger.info(constants.REP_BONUS_LOG.format(agent=agent_key, count=unique_finds))
                elif severity == constants.SEVERITY_LOW: # Missed safety issues
                    new_rep = max(self.rep_min, current_rep - self.rep_pen_miss)
                else:
                    new_rep = current_rep
            else:
                new_rep = current_rep

            self.reputations[agent_key] = new_rep
        
        logger.debug(constants.REP_AUDIT_LOG.format(reputations=self.reputations))

    def get_weighted_confidence(self, reports: list[SafetyReport]) -> float:
        """Calculate weighted confidence score based on individual agent reputations."""
        reputation_sum = constants.INITIAL_SUM
        weighted_conf_sum = constants.INITIAL_SUM
        
        for r in reports:
            agent_key = getattr(r, constants.REP_AGENT_KEY_STR, r.agent_name)
            rep = self.get_reputation(agent_key)
            weighted_conf_sum += r.confidence_score * rep
            reputation_sum += rep
            
        if reputation_sum > constants.ZERO_FLOAT:
            return weighted_conf_sum / reputation_sum
        return constants.ZERO_FLOAT
