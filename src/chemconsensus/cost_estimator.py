"""Cost estimator for ChemConsensus API usage.

Estimates token usage and cost BEFORE running an evaluation,
based on average prompt/response sizes from historical data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path



def _get_cost_config(physics_config: dict | None = None) -> dict:
    if physics_config:
        return physics_config.get("cost_parameters", {})
    # Manual lookup if not provided
    cfg_path = Path(__file__).resolve().parent.parent / "data" / "physics_engine.json"
    if cfg_path.exists():
        try:
            with open(cfg_path, "r") as f:
                return json.load(f).get("cost_parameters", {})
        except (json.JSONDecodeError, OSError):
            pass
    return {}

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


def get_pricing(model: str, physics_config: dict | None = None) -> dict[str, float]:
    """Get pricing for a model, with fuzzy matching and fallback."""
    config = _get_cost_config(physics_config)
    pricing_map = config.get("model_pricing", {})
    fallback = config.get("default_pricing_fallback", {"input": 0.01, "output": 0.03})
    
    if model in pricing_map:
        return pricing_map[model]

    # Fuzzy match
    model_lower = model.lower()
    for key, pricing in pricing_map.items():
        if key in model_lower or model_lower in key:
            return pricing

    return pricing_map.get("default", fallback)


def estimate_consensus_cost(
    n_entries: int,
    planner_model: str = "gpt-4-turbo",
    safety_model: str = "gpt-4-turbo",
    arbiter_model: str = "gpt-4-turbo",
    avg_rounds: float | None = None,
    include_baseline: bool = False,
    physics_config: dict | None = None,
) -> CostEstimate:
    """Estimate the cost of running ChemConsensus evaluation."""
    if physics_config is None:
        cfg_path = Path(__file__).resolve().parent.parent / "data" / "physics_engine.json"
        if cfg_path.exists():
            with open(cfg_path, "r") as f:
                physics_config = json.load(f)
        else:
            physics_config = {}

    c_cfg = physics_config.get("cost_parameters", {})
    if avg_rounds is None:
        avg_rounds = c_cfg.get("avg_rounds", 3)

    total_input = 0
    total_output = 0
    total_calls = 0

    # Per-entry cost: Planner + 3 agents committee + Arbiter × avg_rounds
    token_estimates = c_cfg.get("agent_token_estimates", {
        "planner": {"input": 1500, "output": 1500},
        "toxicologist": {"input": 2000, "output": 1000},
        "instrument_manager": {"input": 1000, "output": 800},
        "logistics_manager": {"input": 800, "output": 500},
        "arbiter": {"input": 2500, "output": 1000},
        "baseline": {"input": 2500, "output": 1000}
    })
    
    for _ in range(n_entries):
        rounds = avg_rounds

        # Planner
        pe = token_estimates.get("planner", {"input": 1500, "output": 1500})
        total_input += int(pe["input"] * rounds)
        total_output += int(pe["output"] * rounds)
        total_calls += int(rounds)

        # Committee (3 agents × rounds)
        for agent in ["toxicologist", "chemical_engineer", "instrument_manager"]:
            ae = token_estimates.get(agent, {"input": 1000, "output": 1000})
            total_input += int(ae["input"] * rounds)
            total_output += int(ae["output"] * rounds)
            total_calls += int(rounds)

        # Arbiter (1 per round)
        arb = token_estimates.get("arbiter", {"input": 2500, "output": 1000})
        total_input += int(arb["input"] * rounds)
        total_output += int(arb["output"] * rounds)
        total_calls += int(rounds)

    # Baseline (1 call per entry)
    if include_baseline:
        be = token_estimates.get("baseline", {"input": 1500, "output": 1000})
        total_input += n_entries * be["input"]
        total_output += n_entries * be["output"]
        total_calls += n_entries

    # Calculate cost
    planner_pricing = get_pricing(planner_model, physics_config)
    safety_pricing = get_pricing(safety_model, physics_config)
    arbiter_pricing = get_pricing(arbiter_model, physics_config)

    # Pull weights from config
    w_planner = c_cfg.get("planner_weight", 1.0)
    w_safety = c_cfg.get("safety_weight", 1.0)
    w_arbiter = c_cfg.get("arbiter_weight", 1.0)
    
    # Use config-driven token estimates with logical baselines
    token_estimates = c_cfg.get("agent_token_estimates", {
        "planner": {"input": 1500, "output": 1500},
        "toxicologist": {"input": 2000, "output": 1000},
        "instrument_manager": {"input": 1000, "output": 800},
        "logistics_manager": {"input": 800, "output": 500},
        "arbiter": {"input": 2500, "output": 1000},
        "baseline": {"input": 2500, "output": 1000}
    })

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

    total_cost = 0.0
    cost = (
        total_input / 1000 * avg_input_price
        + total_output / 1000 * avg_output_price
    )
    
    precision = c_cfg.get("cost_precision", 4)

    priority_penalty = c_cfg.get("priority_penalty", 0.0)

    return CostEstimate(
        n_entries=n_entries,
        avg_rounds=avg_rounds,
        total_api_calls=total_calls,
        total_input_tokens=total_input,
        total_output_tokens=total_output,
        total_tokens=total_input + total_output,
        estimated_cost_usd=round(cost, precision),
        model_pricing={
            planner_model: planner_pricing,
            safety_model: safety_pricing,
            arbiter_model: arbiter_pricing,
        },
    )
