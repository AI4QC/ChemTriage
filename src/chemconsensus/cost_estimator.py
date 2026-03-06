"""Cost estimator for ChemConsensus API usage.

Estimates token usage and cost BEFORE running an evaluation,
based on average prompt/response sizes from historical data.
"""

from __future__ import annotations

from dataclasses import dataclass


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


def get_pricing(model: str) -> dict[str, float]:
    """Get pricing for a model, with fuzzy matching and fallback."""
    if model in MODEL_PRICING:
        return MODEL_PRICING[model]

    # Fuzzy match
    model_lower = model.lower()
    for key, pricing in MODEL_PRICING.items():
        if key in model_lower or model_lower in key:
            return pricing

    return MODEL_PRICING["default"]


def estimate_consensus_cost(
    n_entries: int,
    planner_model: str = "gpt-4o",
    safety_model: str = "gpt-4o",
    arbiter_model: str = "claude-sonnet-4-20250514",
    avg_rounds: float = 1.5,
    include_baseline: bool = False,
) -> CostEstimate:
    """Estimate the cost of running ChemConsensus evaluation.

    Args:
        n_entries: Number of dataset entries to evaluate.
        planner_model: Model used by the Planner agent.
        safety_model: Default model for safety committee agents.
        arbiter_model: Model used by the Arbiter agent.
        avg_rounds: Average number of consensus rounds per entry.
        include_baseline: Whether to include baseline comparison cost.

    Returns:
        CostEstimate with projected token usage and cost.
    """
    total_input = 0
    total_output = 0
    total_calls = 0

    # Per-entry cost: Planner + 3 committee + Arbiter × avg_rounds
    for _ in range(n_entries):
        rounds = avg_rounds

        # Planner (1 call + possible revisions)
        pe = AGENT_TOKEN_ESTIMATES["planner"]
        total_input += int(pe["input"] * rounds)
        total_output += int(pe["output"] * rounds)
        total_calls += int(rounds)

        # Committee (3 agents × rounds)
        for agent in ["toxicologist", "instrument_manager", "logistics_manager"]:
            ae = AGENT_TOKEN_ESTIMATES[agent]
            total_input += int(ae["input"] * rounds)
            total_output += int(ae["output"] * rounds)
            total_calls += int(rounds)

        # Arbiter (1 per round)
        arb = AGENT_TOKEN_ESTIMATES["arbiter"]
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
    planner_pricing = get_pricing(planner_model)
    safety_pricing = get_pricing(safety_model)
    arbiter_pricing = get_pricing(arbiter_model)

    # Approximate: 20% planner, 60% committee, 20% arbiter
    avg_input_price = (
        0.2 * planner_pricing["input"]
        + 0.6 * safety_pricing["input"]
        + 0.2 * arbiter_pricing["input"]
    )
    avg_output_price = (
        0.2 * planner_pricing["output"]
        + 0.6 * safety_pricing["output"]
        + 0.2 * arbiter_pricing["output"]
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
