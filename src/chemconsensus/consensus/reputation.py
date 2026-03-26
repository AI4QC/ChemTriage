"""Reputation Manager — handles agent alignment and reputation adjustments."""

import hashlib
import json
import logging
from pathlib import Path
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
        # Hierarchy: GlobalConfig.reputation_settings -> physics_engine map
        rep_cfg = physics_config.get("reputation_settings") or physics_config.get("protocol_parameters") or {}

        self.rep_inc_align = float(rep_cfg.get("increment_alignment", 5.0))
        self.rep_inc_catch = float(rep_cfg.get("increment_good_catch", 10.0))
        self.rep_pen_alarm = float(rep_cfg.get("penalty_alarmist", 2.0))
        self.rep_pen_miss = float(rep_cfg.get("penalty_miss", 8.0))
        self.rep_unique_mult = float(rep_cfg.get("bonus_unique_multiplier", 1.5))
        self.rep_redundant_mult = float(rep_cfg.get("bonus_redundant_multiplier", 1.0))
        self.rep_min = float(rep_cfg.get("min_score", 0.0))
        self.rep_max = float(rep_cfg.get("max_score", 200.0))
        self.initial_rep = float(rep_cfg.get("initial_reputation", 100.0))
        # Per-agent initial reputations (differentiated warm-start)
        self._initial_reputations: dict[str, float] = rep_cfg.get("initial_reputations") or {}
        # Slug method: "hash" (default, collision-resistant) or "truncate" (legacy)
        self._slug_method = rep_cfg.get("slug_method", "hash")

        self.reputations: dict[str, float] = {}

    def initialize_agents(self, agent_keys: list[str]):
        """Initialize agents with differentiated reputation values.

        Uses per-agent initial reputations from config if available,
        falling back to the global initial_reputation default.
        """
        for key in agent_keys:
            if key not in self.reputations:
                # Prefer per-agent initial value from config
                agent_init = self._initial_reputations.get(key, self.initial_rep)
                self.reputations[key] = float(agent_init)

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
                desc_slug = self._make_slug(issue.description)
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
                desc_slug = self._make_slug(issue.description)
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
                    bonus = (unique_finds * self.rep_inc_catch * self.rep_unique_mult) + \
                            (redundant_finds * self.rep_inc_catch * self.rep_redundant_mult)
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

    def _make_slug(self, description: str) -> str:
        """Create a collision-resistant slug from an issue description.

        Uses MD5 hash (16 hex chars) instead of naive truncation to avoid
        false deduplication (e.g. 'Cyanide compounds' vs 'Cyanide exposure'
        would collide with 8-char truncation but not with hashing).
        """
        normalized = description.lower().strip()
        if self._slug_method == "hash":
            return hashlib.md5(normalized.encode()).hexdigest()[:16]
        # Legacy truncation fallback
        return normalized[:8]

    def save_reputations(self, path: str | Path) -> None:
        """Persist current reputation scores to a JSON file for warm-start."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.reputations, indent=2))
        logger.info(f"Saved reputations to {path}")

    def load_reputations(self, path: str | Path) -> bool:
        """Load reputation scores from a prior run for warm-start.

        Returns True if successfully loaded, False otherwise.
        """
        path = Path(path)
        if not path.exists():
            logger.debug(f"No reputation cache at {path}")
            return False
        try:
            loaded = json.loads(path.read_text())
            if isinstance(loaded, dict):
                self.reputations.update({k: float(v) for k, v in loaded.items()})
                logger.info(f"Loaded {len(loaded)} reputation scores from {path}")
                return True
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning(f"Failed to load reputation cache: {exc}")
        return False
