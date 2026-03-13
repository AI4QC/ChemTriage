"""Budget and Cost Governance for ChemConsensus.

This module handles real-time cost tracking, API pricing lookups,
and budget enforcement to ensure safety audits remain within fiscal limits.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


from chemconsensus.cost_estimator import get_pricing, estimate_consensus_cost

logger = logging.getLogger(__name__)

class FinanceManager:
    """Manages the financial lifecycle of a consensus session."""

    total_spent_usd: float
    default_budget: float
    cost_precision: int

    def __init__(self, config: Any, physics_config: dict[str, Any] | None = None):
        self.config = config
        self.physics_config = physics_config or {}
        self.total_spent_usd = 0.0
        self.total_tokens = 0
        self.request_count = 0
        self.usage_timeline: list[dict[str, Any]] = []
        self._per_agent_usage: dict[str, dict[str, Any]] = {}
        self._init_budget_params()

    def _init_budget_params(self):
        """Load budget parameters from physics config or defaults."""
        p_params = self.physics_config.get("protocol_parameters", {})
        # Hierarchy: physics_config -> agent_thresholds -> hard default (last resort)
        thresholds = self.physics_config.get("agent_thresholds", {})

        self.default_budget = p_params.get("default_budget_usd", thresholds.get("default_budget_usd", 1.0))
        self.cost_precision = p_params.get("cost_precision", thresholds.get("cost_precision", 4))

    def check_estimate(self, instruction: str, environment: Any) -> tuple[bool, str]:
        """Verify if the estimated cost of the instruction fits in the budget."""
        estimate = estimate_consensus_cost(
            n_entries=1,
            planner_model=self.config.planner_model,
            safety_model=self.config.safety_model,
            arbiter_model=self.config.arbiter_model,
            physics_config=self.physics_config
        )

        limit = getattr(environment, "budget_usd", self.default_budget)
        if estimate.estimated_cost_usd > limit:
            reason = f"Budget exceeded: Estimated ${estimate.estimated_cost_usd:.4f} > Limit ${limit:.4f}"
            return False, reason

        return True, f"Budget check passed: Estimated ${estimate.estimated_cost_usd:.2f}"

    def update_usage(self, agents: list[Any]) -> float:
        """Calculate and update total spent USD based on agent token usage."""
        session_cost = 0.0
        total_requests = 0
        self._per_agent_usage.clear()

        for agent in agents:
            # Resolve model for pricing
            model = getattr(agent._get_agent_config(), 'model', None)
            if not model:
                if agent.agent_key == "planner": model = self.config.planner_model
                elif agent.agent_key == "arbiter": model = self.config.arbiter_model
                else: model = self.config.safety_model

            pricing = get_pricing(model, self.physics_config)
            agent_cost = (
                (agent.total_prompt_tokens / 1000.0 * pricing["input"]) +
                (agent.total_completion_tokens / 1000.0 * pricing["output"])
            )
            session_cost += agent_cost
            total_requests += agent.api_calls

            agent_name = getattr(agent, "agent_key", None) or agent.__class__.__name__
            self._per_agent_usage[agent_name] = {
                "prompt_tokens": agent.total_prompt_tokens,
                "completion_tokens": agent.total_completion_tokens,
                "total_tokens": agent.total_prompt_tokens + agent.total_completion_tokens,
                "api_calls": agent.api_calls,
                "cost_usd": round(agent_cost, self.cost_precision),
                "model": model,
            }

        self.total_spent_usd = float(f"{session_cost:.{self.cost_precision}f}")
        self.total_tokens = sum(a.total_prompt_tokens + a.total_completion_tokens for a in agents)
        self.request_count = total_requests

        # Append a timestamped snapshot for time-series visualization
        self.usage_timeline.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_spent_usd": self.total_spent_usd,
            "total_tokens": self.total_tokens,
            "request_count": self.request_count,
        })

        return self.total_spent_usd

    def get_per_agent_usage(self) -> dict[str, dict[str, Any]]:
        """Return per-agent token and cost breakdown."""
        return dict(self._per_agent_usage)

    def get_summary(self) -> str:
        """Return a human-readable summary of spending."""
        return f"Total Session Cost: ${self.total_spent_usd:.4f} | Tokens: {self.total_tokens}"

    def get_total_usage(self) -> dict[str, Any]:
        """Return detailed usage statistics for the session."""
        return {
            "total_spent_usd": self.total_spent_usd,
            "total_tokens": self.total_tokens,
            "request_count": self.request_count
        }

class FinanceSession:
    """Context manager for managing budget lifecycle within a consensus run."""
    def __init__(self, manager: FinanceManager, agents: list[Any]):
        self.manager = manager
        self.agents = agents

    def __enter__(self):
        self.manager.total_spent_usd = 0.0
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        cost = self.manager.update_usage(self.agents)
        logger.info(f"BudgetSession closed. Total cost: ${cost:.4f}")
