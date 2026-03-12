"""Budget and Cost Governance for ChemConsensus.

This module handles real-time cost tracking, API pricing lookups, 
and budget enforcement to ensure safety audits remain within fiscal limits.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chemconsensus import constants
from chemconsensus.cost_estimator import get_pricing, estimate_consensus_cost

logger = logging.getLogger(__name__)

class BudgetManager:
    """Manages the financial lifecycle of a consensus session."""
    
    total_spent_usd: float
    default_budget: float
    cost_precision: int

    def __init__(self, config: Any, physics_config: dict[str, Any] | None = None):
        self.config = config
        self.physics_config = physics_config or constants.EMPTY_DICT_INIT
        self.total_spent_usd = constants.INITIAL_SUM
        self.total_tokens = constants.ZERO_INT
        self.request_count = constants.ZERO_INT
        self._init_budget_params()

    def _init_budget_params(self):
        """Load budget parameters from physics config or constants."""
        p_params = self.physics_config.get("protocol_parameters", {})
        self.default_budget = p_params.get("default_budget_usd", constants.DEFAULT_COST_THRESHOLD_USD)
        self.cost_precision = p_params.get("cost_precision", constants.DEFAULT_COST_PRECISION)
        # self.total_spent_usd = 0.0 # This line was removed as per instruction

    def check_estimate(self, instruction: str, environment: Any) -> tuple[bool, str]:
        """Verify if the estimated cost of the instruction fits in the budget."""
        estimate = estimate_consensus_cost(
            n_entries=constants.UNIT_INT,
            planner_model=self.config.planner_model,
            safety_model=self.config.safety_model,
            arbiter_model=self.config.arbiter_model,
            physics_config=self.physics_config
        )
        
        limit = getattr(environment, "budget_usd", self.default_budget)
        # The following lines appear to be malformed/out of context in the instruction.
        # sock.settimeout(constants.WATCHDOG_TIMEOUT_S)
        # estimated_cost_usd > limit:
        #     reason = f"Budget exceeded: Estimated ${estimate.estimated_cost_usd:.4f}        if total_weight > constants.ZERO_FLOAT:
        #     return weighted_sum / total_weight
        # return constants.MAX_AGREEMENT
        if estimate.estimated_cost_usd > limit:
            reason = f"Budget exceeded: Estimated ${estimate.estimated_cost_usd:.{constants.PRECISION_COST}f} > Limit ${limit:.{constants.PRECISION_COST}f}"
            return constants.LITERAL_FALSE, reason
        
        return constants.LITERAL_TRUE, f"Budget check passed: Estimated ${estimate.estimated_cost_usd:.{constants.PRECISION_COEFF}f}"

    def update_usage(self, agents: list[Any]) -> float:
        """Calculate and update total spent USD based on agent token usage."""
        session_cost = constants.INITIAL_SUM
        for agent in agents:
            # Resolve model for pricing
            model = getattr(agent._get_agent_config(), 'model', None)
            if not model:
                if agent.agent_key == constants.AGENT_KEY_PLANNER: model = self.config.planner_model
                elif agent.agent_key == constants.AGENT_KEY_ARBITER: model = self.config.arbiter_model
                else: model = self.config.safety_model
            
            pricing = get_pricing(model, self.physics_config)
            agent_cost = (
                (agent.total_prompt_tokens / constants.TOKEN_UNIT_DIVISOR * pricing["input"]) +
                (agent.total_completion_tokens / constants.TOKEN_UNIT_DIVISOR * pricing["output"])
            )
            session_cost += agent_cost
        
        self.total_spent_usd = float(f"{session_cost:.{self.cost_precision}f}")
        return self.total_spent_usd

    def get_summary(self) -> str:
        """Return a human-readable summary of spending."""
        return f"Total Session Cost: ${self.total_spent_usd:.{constants.PRECISION_COST}f}"
