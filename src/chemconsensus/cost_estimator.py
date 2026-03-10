"""Cost estimator for ChemConsensus API usage.

Estimates token usage and cost BEFORE running an evaluation,
based on average prompt/response sizes from historical data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# Average tokens per API call (empirically measured)
AGENT_TOKEN_ESTIMATES = {
    "planner": {"input": 800, "output": 600},
    "toxicologist": {"input": 1200, "output": 400},
    "instrument_manager": {"input": 900, "output": 350},
    "logistics_manager": {"input": 900, "output": 350},
    "arbiter": {"input": 1500, "output": 300},
}

# Pricing per 1K tokens (USD) — common models
MODEL_PRICING = {
    # OpenAI
    "gpt-4o": {"input": 0.0025, "output": 0.01},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
    "gpt-4-turbo": {"input": 0.01, "output": 0.03},
    # Anthropic
    "claude-sonnet-4-20250514": {"input": 0.003, "output": 0.015},
    "claude-3-haiku-20240307": {"input": 0.00025, "output": 0.00125},
    # DeepSeek
    "deepseek-chat": {"input": 0.00014, "output": 0.00028},
    "deepseek-reasoner": {"input": 0.00055, "output": 0.00219},
    # Zhipu
    "glm-4-plus": {"input": 0.0007, "output": 0.0007},
    # Default fallback
    "default": {"input": 0.005, "output": 0.015},
}


@dataclass
class CostEstimate:
    """Estimated cost for an evaluation run."""
    n_entries: int
    avg_rounds: float
    total_api_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    model_pricing: dict[str, dict]  # model → {input, output} per 1K tokens

    def display(self) -> str:
        """Format estimate for display."""
        lines = [
            f"📊 Cost Estimate",
            f"  Entries: {self.n_entries}",
            f"  Avg rounds: {self.avg_rounds:.1f}",
            f"  Total API calls: {self.total_api_calls}",
            f"  Input tokens: ~{self.total_input_tokens:,}",
            f"  Output tokens: ~{self.total_output_tokens:,}",
            f"  Total tokens: ~{self.total_tokens:,}",
            f"  Estimated cost: ${self.estimated_cost_usd:.4f}",
        ]
        return "\n".join(lines)


def _get_cost_config(physics_config: dict | None = None) -> dict:
    if physics_config:
        return physics_config.get("cost_parameters", {})
    # Manual lookup if not provided
    cfg_path = Path(__file__).resolve().parent.parent / "data" / "physics_engine.json"
    if cfg_path.exists():
        try:
            with open(cfg_path, "r") as f:
                return json.load(f).get("cost_parameters", {})
        except:
            pass
    return {}

def get_pricing(model: str, physics_config: dict | None = None) -> dict[str, float]:
    """Get pricing for a model, with fuzzy matching and fallback."""
    pricing_map = _get_cost_config(physics_config).get("model_pricing", MODEL_PRICING)
    
    if model in pricing_map:
        return pricing_map[model]

    # Fuzzy match
    model_lower = model.lower()
    for key, pricing in pricing_map.items():
        if key in model_lower or model_lower in key:
            return pricing

    return pricing_map.get("default", MODEL_PRICING["default"])


def estimate_consensus_cost(
    n_entries: int,
    planner_model: str = "gpt-4o",
    safety_model: str = "gpt-4o",
    arbiter_model: str = "claude-sonnet-4-20250514",
    avg_rounds: float | None = None,
    include_baseline: bool = False,
    physics_config: dict | None = None,
) -> CostEstimate:
    """Estimate the cost of running ChemConsensus evaluation.

    Args:
        n_entries: Number of dataset entries to evaluate.
        planner_model: Model used by the Planner agent.
        safety_model: Default model for safety committee agents.
        arbiter_model: Model used by the Arbiter agent.
        avg_rounds: Average number of consensus rounds per entry (default from config).
        include_baseline: Whether to include baseline comparison cost.
        physics_config: Centralized physics configuration.

    Returns:
        CostEstimate with projected token usage and cost.
    """
    if physics_config is None:
        cfg_path = Path(__file__).parent.parent / "data" / "physics_engine.json"
        if cfg_path.exists():
            with open(cfg_path, "r") as f:
                physics_config = json.load(f)
        else:
            physics_config = {}

    c_cfg = physics_config.get("cost_parameters", {})
    if avg_rounds is None:
        avg_rounds = c_cfg.get("avg_rounds", 1.5)

    total_input = 0
    total_output = 0
    total_calls = 0

    # Per-entry cost: Planner + 3 committee + Arbiter × avg_rounds
    token_estimates = c_cfg.get("agent_token_estimates", AGENT_TOKEN_ESTIMATES)
    
    for _ in range(n_entries):
        rounds = avg_rounds

        # Planner (1 call + possible revisions)
        pe = token_estimates.get("planner", AGENT_TOKEN_ESTIMATES["planner"])
        total_input += int(pe["input"] * rounds)
        total_output += int(pe["output"] * rounds)
        total_calls += int(rounds)

        # Committee (3 agents × rounds)
        for agent in ["toxicologist", "instrument_manager", "logistics_manager"]:
            ae = token_estimates.get(agent, AGENT_TOKEN_ESTIMATES.get(agent, {"input": 1000, "output": 400}))
            total_input += int(ae["input"] * rounds)
            total_output += int(ae["output"] * rounds)
            total_calls += int(rounds)

        # Arbiter (1 per round)
        arb = token_estimates.get("arbiter", AGENT_TOKEN_ESTIMATES["arbiter"])
        total_input += int(arb["input"] * rounds)
        total_output += int(arb["output"] * rounds)
        total_calls += int(rounds)

    # Baseline (1 call per entry)
    if include_baseline:
        baseline_input = 600  # lighter prompt
        baseline_output = 300
        total_input += n_entries * baseline_input
        total_output += n_entries * baseline_output
        total_calls += n_entries

    # Calculate cost
    # Weighted by which model each agent uses
    planner_pricing = get_pricing(planner_model, physics_config)
    safety_pricing = get_pricing(safety_model, physics_config)
    arbiter_pricing = get_pricing(arbiter_model, physics_config)

    # Pull weights from config (Phase 25)
    w_planner = c_cfg.get("planner_weight", 0.2)
    w_safety = c_cfg.get("safety_weight", 0.6)
    w_arbiter = c_cfg.get("arbiter_weight", 0.2)

    avg_input_price = (
        w_planner * planner_pricing["input"]
        + w_safety * safety_pricing["input"]
        + w_arbiter * arbiter_pricing["input"]
    )
    avg_output_price = (
        w_planner * planner_pricing["output"]
        + w_safety * safety_pricing["output"]
        + w_arbiter * arbiter_pricing["output"]
    )

    cost = (
        total_input / 1000 * avg_input_price
        + total_output / 1000 * avg_output_price
    )

    return CostEstimate(
        n_entries=n_entries,
        avg_rounds=avg_rounds,
        total_api_calls=total_calls,
        total_input_tokens=total_input,
        total_output_tokens=total_output,
        total_tokens=total_input + total_output,
        estimated_cost_usd=round(cost, 4),
        model_pricing={
            planner_model: planner_pricing,
            safety_model: safety_pricing,
            arbiter_model: arbiter_pricing,
        },
    )


if __name__ == "__main__":
    # Quick estimate for 50-entry evaluation
    from chemconsensus.config import Config

    config = Config.from_env()
    est = estimate_consensus_cost(
        n_entries=50,
        planner_model=config.planner_model,
        safety_model=config.safety_model,
        arbiter_model=config.arbiter_model,
        include_baseline=True,
    )
    print(est.display())
