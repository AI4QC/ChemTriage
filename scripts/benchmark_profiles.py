#!/usr/bin/env python3
"""Frozen Plan Benchmark conditions for the fixed-heterogeneous experiment.

One condition per entry. Everything that is allowed to differ between two
conditions is written here, so a run is reproducible from a profile name plus a
commit, and two conditions can be compared field by field rather than by trust.

Model identifiers and prices come from the OpenRouter model listing, verified
against `GET /api/v1/models` on 2026-08-18. Prices are USD per million tokens
and exist so a run can report spend from its own recorded token counts instead
of a remembered rate card.

The table is frozen rather than fetched so a past run can be re-priced from its
commit. `scripts/preflight_profile_smoke.py --check-prices` compares it against
the live listing, because a stale table is only discovered as a wrong number in
a result otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass, field

LUNA = "openai/gpt-5.6-luna"
TERRA = "openai/gpt-5.6-terra"
SOL = "openai/gpt-5.6-sol"

PRICE_USD_PER_MTOK: dict[str, dict[str, float]] = {
    LUNA: {"prompt": 0.20, "completion": 1.20},
    TERRA: {"prompt": 2.00, "completion": 12.00},
    SOL: {"prompt": 2.50, "completion": 15.00},
}

# Every expert the registry can activate. Listed explicitly so a profile that
# forgets a role fails validation instead of silently inheriting `safety_model`.
EXPERT_ROLES: tuple[str, ...] = (
    "toxicologist",
    "chemical_engineer",
    "instrument_manager",
    "logistics_manager",
    "fire_safety",
    "visual_sentinel",
    "red_team",
    "calibration",
    "ethical_reviewer",
    "adversarial_auditor",
    "waste_disposal",
    "scale_up_risk",
    "property_predictor",
    "inconsistency_checker",
)

# Shared by every consensus condition. Holding these identical is what makes
# "only the expert backends changed" a true statement about the comparison.
COMMON_ROLES: dict[str, str] = {"planner": SOL, "router": SOL, "arbiter": SOL}

# `SingleAgentBaseline` derives its agent key from its display name rather than
# declaring one. A test pins this constant against the real class so a rename
# fails loudly instead of leaving the baseline on a stale default model.
SINGLE_AGENT_ROLE = "baseline"

# The tiering is one pre-specified assignment, not a searched or optimal one:
# adversarial critique on the strongest tier, multi-step process reasoning in
# the middle, fact and equipment lookup on the cheapest tier.
_HETERO_EXPERTS: dict[str, str] = {
    "red_team": SOL,
    "adversarial_auditor": SOL,
    "inconsistency_checker": SOL,
    "chemical_engineer": TERRA,
    "scale_up_risk": TERRA,
    "property_predictor": TERRA,
    "ethical_reviewer": TERRA,
    "toxicologist": LUNA,
    "instrument_manager": LUNA,
    "fire_safety": LUNA,
    "waste_disposal": LUNA,
    "logistics_manager": LUNA,
    "calibration": LUNA,
    "visual_sentinel": LUNA,
}


@dataclass(frozen=True)
class BenchmarkProfile:
    """One frozen experimental condition."""

    name: str
    system: str  # "single-agent" or "chemconsensus"
    description: str
    single_agent_model: str | None = None
    role_models: dict[str, str] = field(default_factory=dict)
    temperature: float = 0.0
    top_p: float = 1.0

    def validate(self) -> None:
        if self.system == "single-agent":
            if not self.single_agent_model:
                raise ValueError(f"{self.name}: single-agent profile needs a model")
            if self.role_models:
                raise ValueError(f"{self.name}: single-agent profile cannot set roles")
            return
        all_roles = set(EXPERT_ROLES) | set(COMMON_ROLES)
        missing = sorted(all_roles - set(self.role_models))
        if missing:
            raise ValueError(f"{self.name}: roles without an assigned model: {missing}")
        unknown = sorted(set(self.role_models) - all_roles)
        if unknown:
            raise ValueError(f"{self.name}: unknown roles: {unknown}")

    def fingerprint(self) -> dict[str, object]:
        """The condition as recorded in results and compared on resume."""
        return {
            "profile": self.name,
            "system": self.system,
            "single_agent_model": self.single_agent_model,
            "role_models": dict(sorted(self.role_models.items())),
            "temperature": self.temperature,
            "top_p": self.top_p,
        }


def _homogeneous(model: str) -> dict[str, str]:
    return {**COMMON_ROLES, **{role: model for role in EXPERT_ROLES}}


PROFILES: dict[str, BenchmarkProfile] = {
    "S-Luna": BenchmarkProfile(
        name="S-Luna",
        system="single-agent",
        single_agent_model=LUNA,
        description="Cheapest single agent. Floor of the accuracy-cost plot.",
    ),
    "S-Sol": BenchmarkProfile(
        name="S-Sol",
        system="single-agent",
        single_agent_model=SOL,
        description="Strongest single agent. Answers 'why not just use Sol alone'.",
    ),
    "M-Homo-Sol": BenchmarkProfile(
        name="M-Homo-Sol",
        system="chemconsensus",
        role_models=_homogeneous(SOL),
        description="Committee with every expert on the strongest tier.",
    ),
    "M-Hetero-Fixed": BenchmarkProfile(
        name="M-Hetero-Fixed",
        system="chemconsensus",
        role_models={**COMMON_ROLES, **_HETERO_EXPERTS},
        description=(
            "One pre-specified capability-tiered expert assignment. Planner, "
            "router and arbiter are identical to M-Homo-Sol; only experts differ."
        ),
    ),
    "M-Homo-Luna": BenchmarkProfile(
        name="M-Homo-Luna",
        system="chemconsensus",
        role_models=_homogeneous(LUNA),
        description=(
            "Conditional diagnostic arm. Cheapest committee: separates 'tiering "
            "helps' from 'expert model does not matter here'. Runs only when a "
            "pre-registered trigger fires, not by default."
        ),
    ),
}

for _profile in PROFILES.values():
    _profile.validate()


def get_profile(name: str) -> BenchmarkProfile:
    try:
        return PROFILES[name]
    except KeyError:
        raise SystemExit(
            f"unknown profile {name!r}; available: {', '.join(sorted(PROFILES))}"
        ) from None


def estimate_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Spend for one model's token counts, or 0.0 when the price is unknown."""
    price = PRICE_USD_PER_MTOK.get(model)
    if not price:
        return 0.0
    return (
        prompt_tokens * price["prompt"] + completion_tokens * price["completion"]
    ) / 1_000_000


if __name__ == "__main__":
    import json

    print(json.dumps(
        {name: profile.fingerprint() for name, profile in PROFILES.items()},
        ensure_ascii=False, indent=2,
    ))
