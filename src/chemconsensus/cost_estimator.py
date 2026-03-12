"""Cost estimator for ChemConsensus API usage.

Estimates token usage and cost BEFORE running an evaluation,
based on average prompt/response sizes from historical data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from chemconsensus import constants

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
    fallback = config.get("default_pricing_fallback", {"input": constants.DEFAULT_PRICING_INPUT, "output": constants.DEFAULT_PRICING_OUTPUT})
    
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
    planner_model: str = constants.DEFAULT_PLANNER_MODEL,
    safety_model: str = constants.DEFAULT_SAFETY_MODEL,
    arbiter_model: str = constants.DEFAULT_LLM_MODEL,
    avg_rounds: float | None = None,
    include_baseline: bool = constants.LITERAL_FALSE,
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
        avg_rounds = c_cfg.get("avg_rounds", constants.DEFAULT_AVG_ROUNDS)

    total_input = 0
    total_output = 0
    total_calls = 0

    # Per-entry cost: Planner + constants.COMMITTEE_SIZE committee + Arbiter × avg_rounds
    token_estimates = c_cfg.get("agent_token_estimates", {
        constants.AGENT_KEY_PLANNER: {"input": constants.DEFAULT_PLANNER_TOKEN_IN, "output": constants.DEFAULT_PLANNER_TOKEN_OUT},
        constants.AGENT_KEY_TOXICOLOGIST: {"input": constants.DEFAULT_TOX_TOKEN_IN, "output": constants.DEFAULT_TOX_TOKEN_OUT},
        constants.AGENT_KEY_INSTRUMENT: {"input": constants.DEFAULT_INST_TOKEN_IN, "output": constants.DEFAULT_INST_TOKEN_OUT},
        constants.AGENT_KEY_LOGISTICS: {"input": constants.DEFAULT_LOG_TOKEN_IN, "output": constants.DEFAULT_LOG_TOKEN_OUT},
        constants.AGENT_KEY_ARBITER: {"input": constants.DEFAULT_ARBITER_TOKEN_IN, "output": constants.DEFAULT_ARBITER_TOKEN_OUT},
        "baseline": {"input": constants.DEFAULT_ARBITER_TOKEN_IN, "output": constants.DEFAULT_ARBITER_TOKEN_OUT}
    })
    
    for _ in range(n_entries):
        rounds = avg_rounds

        # Planner
        pe = token_estimates.get(constants.AGENT_KEY_PLANNER, {"input": constants.DEFAULT_PLANNER_TOKEN_IN, "output": constants.DEFAULT_PLANNER_TOKEN_OUT})
        total_input += int(pe["input"] * rounds)
        total_output += int(pe["output"] * rounds)
        total_calls += int(rounds)

        # Committee (constants.COMMITTEE_SIZE agents × rounds)
        for agent in constants.SAFETY_COMMITTEE_LIST:
            ae = token_estimates.get(agent, {"input": constants.DEFAULT_AGENT_TOKEN_IN, "output": constants.DEFAULT_AGENT_TOKEN_OUT})
            total_input += int(ae["input"] * rounds)
            total_output += int(ae["output"] * rounds)
            total_calls += int(rounds)

        # Arbiter (constants.UNIT_INT per round)
        arb = token_estimates.get(constants.AGENT_KEY_ARBITER, {"input": constants.DEFAULT_ARBITER_TOKEN_IN, "output": constants.DEFAULT_ARBITER_TOKEN_OUT})
        total_input += int(arb["input"] * rounds)
        total_output += int(arb["output"] * rounds)
        total_calls += int(rounds)

    # Baseline (1 call per entry)
    if include_baseline:
        be = token_estimates.get("baseline", {"input": constants.DEFAULT_PLANNER_TOKEN_OUT, "output": constants.DEFAULT_ARBITER_TOKEN_OUT})
        total_input += n_entries * be["input"]
        total_output += n_entries * be["output"]
        total_calls += n_entries

    # Calculate cost
    planner_pricing = get_pricing(planner_model, physics_config)
    safety_pricing = get_pricing(safety_model, physics_config)
    arbiter_pricing = get_pricing(arbiter_model, physics_config)

    # Pull weights from config
    w_planner = c_cfg.get("planner_weight", constants.DEFAULT_PLANNER_WEIGHT)
    w_safety = c_cfg.get("safety_weight", constants.DEFAULT_SAFETY_WEIGHT)
    w_arbiter = c_cfg.get("arbiter_weight", constants.DEFAULT_ARBITER_WEIGHT)
    
    # Use config-driven token estimates with logical baselines
    token_estimates = c_cfg.get("agent_token_estimates", {
        constants.AGENT_KEY_PLANNER: {"input": constants.DEFAULT_PLANNER_TOKEN_IN, "output": constants.DEFAULT_PLANNER_TOKEN_OUT},
        constants.AGENT_KEY_TOXICOLOGIST: {"input": constants.DEFAULT_TOX_TOKEN_IN, "output": constants.DEFAULT_TOX_TOKEN_OUT},
        constants.AGENT_KEY_INSTRUMENT: {"input": constants.DEFAULT_INST_TOKEN_IN, "output": constants.DEFAULT_INST_TOKEN_OUT},
        constants.AGENT_KEY_LOGISTICS: {"input": constants.DEFAULT_LOG_TOKEN_IN, "output": constants.DEFAULT_LOG_TOKEN_OUT},
        constants.AGENT_KEY_ARBITER: {"input": constants.DEFAULT_ARBITER_TOKEN_IN, "output": constants.DEFAULT_ARBITER_TOKEN_OUT},
        "baseline": {"input": constants.DEFAULT_ARBITER_TOKEN_IN, "output": constants.DEFAULT_ARBITER_TOKEN_OUT}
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

    cost = (
        total_input / constants.TOKEN_UNIT_DIVISOR * avg_input_price
        + total_output / constants.TOKEN_UNIT_DIVISOR * avg_output_price
    )
    
    precision = c_cfg.get("cost_precision", constants.DEFAULT_COST_PRECISION)

    priority_penalty = c_cfg.get("priority_penalty", constants.ZERO_FLOAT)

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
