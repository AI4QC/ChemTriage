"""Reputation Manager — handles agent alignment and reputation adjustments."""

import logging
from typing import Any, Optional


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
        
        self.rep_inc_align = p_params.get("reputation_increment_alignment", 5.0)
        self.rep_inc_catch = p_params.get("reputation_increment_good_catch", 10.0)
        self.rep_pen_alarm = p_params.get("reputation_penalty_alarmist", 2.0)
        self.rep_pen_miss = p_params.get("reputation_penalty_miss", 8.0)
        self.rep_min = p_params.get("reputation_min", 0.0)
        self.rep_max = p_params.get("reputation_max", 200.0)
        
        self.slug_length = p_params.get("reputation_slug_length", 8)
        
        self.reputations: dict[str, float] = {}

    def initialize_agents(self, agent_keys: list[str]):
        """Initialize agents with default reputation values."""
        p_params = self.physics_config.get("protocol_parameters", {})
        init_rep = p_params.get("initial_reputation", 100.0)
        for key in agent_keys:
            if key not in self.reputations:
                self.reputations[key] = init_rep

    def get_reputation(self, agent_key: str) -> float:
        """Get the current reputation of an agent."""
        return self.reputations.get(agent_key, 100.0)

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
                issue_registry[desc_slug] = issue_registry.get(desc_slug, 0) + 1
        
        for r in reports:
            agent_key = getattr(r, "agent_key", r.agent_name) # Fallback to name if key missing
            if agent_key not in self.reputations:
                continue
                
            severity_map = {
                "low": 0, 
                "medium": 1, 
                "high": 2, 
                "critical": 3
            }
            severity = severity_map.get(r.overall_risk.value, 0)
            
            unique_finds = 0
            redundant_finds = 0
            for issue in r.issues:
                desc_slug = issue.description.lower().strip()[:self.slug_length]
                if issue_registry.get(desc_slug, 0) == 1:
                    unique_finds += 1
                else:
                    redundant_finds += 1

            current_rep = self.reputations[agent_key]

            if final_decision == ConsensusDecision.APPROVE:
                if severity == 0: # Aligned (Low risk)
                    new_rep = min(self.rep_max, current_rep + self.rep_inc_align)
                elif severity >= 2: # Alarmist (High risk but approved)
                    new_rep = max(self.rep_min, current_rep - self.rep_pen_alarm)
                else:
                    new_rep = current_rep
            elif final_decision in [ConsensusDecision.REJECT, ConsensusDecision.ESCALATE]:
                if severity >= 2: # Good catch
                    # Adversarial bonus for unique finds
                    bonus = (unique_finds * self.rep_inc_catch * 1.5) + (redundant_finds * self.rep_inc_catch * 1.0)
                    new_rep = min(self.rep_max, current_rep + bonus)
                    if unique_finds > 0:
                        logger.info(f"Adversarial bonus for {agent_key}: {unique_finds} unique finding(s) rewarded.")
                elif severity == 0: # Missed safety issues
                    new_rep = max(self.rep_min, current_rep - self.rep_pen_miss)
                else:
                    new_rep = current_rep
            else:
                new_rep = current_rep

            self.reputations[agent_key] = new_rep
        
        logger.debug(f"Reputation Audit: {self.reputations}")

    def get_weighted_confidence(self, reports: list[SafetyReport]) -> float:
        """Calculate weighted confidence score based on individual agent reputations."""
        reputation_sum = 0.0
        weighted_conf_sum = 0.0
        
        for r in reports:
            agent_key = getattr(r, "agent_key", r.agent_name)
            rep = self.get_reputation(agent_key)
            weighted_conf_sum += r.confidence_score * rep
            reputation_sum += rep
            
        if reputation_sum > 0.0:
            return weighted_conf_sum / reputation_sum
        return 0.0
