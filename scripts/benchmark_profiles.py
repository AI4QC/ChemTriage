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

# Two gateways can run the identical experiment at different prices, so a rate
# card is a reporting choice rather than a property of a run. Runs record token
# counts; dollars are computed afterwards under a named card, which lets one
# result be reported under either and lets runs from both gateways be compared
# on one scale.
#
# The two cards differ on exactly one model: OpenRouter resells Sol at half
# OpenAI's list price, while Terra and Luna match. That matters more than it
# looks — the reference condition is 100% Sol and the heterogeneous condition
# only 49%, so the card alone moves the headline saving from 38.6% to 44.8% on
# the same tokens. Report the card, always.
RATE_CARDS: dict[str, dict[str, dict[str, float]]] = {
    # Vendor list price. Citable, stable, reproducible by a reader.
    # openai.com/index/advancing-the-price-performance-frontier-with-gpt-5-6/
    "openai": {
        LUNA: {"prompt": 0.20, "completion": 1.20},
        TERRA: {"prompt": 2.00, "completion": 12.00},
        SOL: {"prompt": 5.00, "completion": 30.00},
    },
    # Reseller price, read from GET /api/v1/models on 2026-08-18. Verify with
    # `preflight_profile_smoke.py --check-prices`; a reseller's margin can move.
    "openrouter": {
        LUNA: {"prompt": 0.20, "completion": 1.20},
        TERRA: {"prompt": 2.00, "completion": 12.00},
        SOL: {"prompt": 2.50, "completion": 15.00},
    },
}

# What a bare `estimate_usd` call prices with. The vendor list price is the
# default because the experiment's own runs go through OpenAI's channel, so
# those tokens are priced by that card by definition rather than by choice.
# The OpenRouter card exists to re-price pilot runs that were billed through
# the reseller, and to keep both gateways comparable on one scale.
DEFAULT_RATE_CARD = "openai"

PRICE_USD_PER_MTOK: dict[str, dict[str, float]] = RATE_CARDS[DEFAULT_RATE_CARD]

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
    system: str  # "single-agent", "chemconsensus" or "router"
    description: str
    single_agent_model: str | None = None
    role_models: dict[str, str] = field(default_factory=dict)
    temperature: float = 0.0
    top_p: float = 1.0
    # A router condition is not a model assignment, it is an order in which
    # other conditions are consulted: the cheap ones always, the last one only
    # when the cheap ones disagree. Naming them rather than restating their
    # models keeps a router from silently drifting away from the arms it is
    # being compared against.
    router_stages: tuple[str, ...] = ()

    def validate(self) -> None:
        if self.system == "router":
            if len(self.router_stages) < 3:
                raise ValueError(f"{self.name}: a router needs at least two cheap "
                                 "stages and one to escalate to")
            unknown = [n for n in self.router_stages if n not in PROFILES]
            if unknown:
                raise ValueError(f"{self.name}: unknown stage profiles: {unknown}")
            if self.single_agent_model or self.role_models:
                raise ValueError(f"{self.name}: a router names stages, not models")
            return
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
            "router_stages": list(self.router_stages),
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
    "S-Terra": BenchmarkProfile(
        name="S-Terra",
        system="single-agent",
        single_agent_model=TERRA,
        description="Middle single agent. Without it the single-agent line has "
                    "only its two endpoints, and a committee that lands between "
                    "them cannot be placed against the cheaper alternative of "
                    "simply moving one tier up.",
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
    "R-Disagree": BenchmarkProfile(
        name="R-Disagree",
        system="router",
        router_stages=("S-Luna", "S-Terra", "M-Hetero-Fixed"),
        description=(
            "Two cheap models on every sample; the committee only when they "
            "disagree. The two families fail on almost disjoint sets, so the "
            "question is whether the disagreement is observable without knowing "
            "the answer. Nothing is learned or thresholded here -- the signal is "
            "the two cheap answers differing."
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


# The same model is named `openai/gpt-5.6-sol` by OpenRouter and `gpt-5.6-sol`
# by Codex. Pricing must not depend on which gateway answered, so the table is
# indexed by the bare name as well as the full id.
_BARE_NAME_INDEX: dict[str, dict[str, dict[str, float]]] = {
    card: {model.rsplit("/", 1)[-1].lower(): price for model, price in table.items()}
    for card, table in RATE_CARDS.items()
}


def lookup_price(model: str, card: str = DEFAULT_RATE_CARD) -> dict[str, float] | None:
    """Rates for a model id, with or without its `provider/` prefix."""
    table = RATE_CARDS.get(card)
    if table is None:
        raise KeyError(f"unknown rate card {card!r}; have {sorted(RATE_CARDS)}")
    text = str(model or "").strip()
    if not text:
        return None
    return table.get(text) or _BARE_NAME_INDEX[card].get(text.rsplit("/", 1)[-1].lower())


def is_priced(model: str, card: str = DEFAULT_RATE_CARD) -> bool:
    """Whether a run's cost figures can include this model at all.

    Worth asking explicitly: an unpriced model contributes exactly zero to a
    total that otherwise looks complete, and the whole point of the telemetry
    is that the dollar figure is computed rather than measured.
    """
    return lookup_price(model, card) is not None


def estimate_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    card: str = DEFAULT_RATE_CARD,
) -> float:
    """List-price cost of one model's token counts, 0.0 when unpriced.

    Computed, never measured. Under a flat-rate subscription the actual outlay
    is the subscription, and this figure is what those tokens would list for —
    a distinction that belongs in any write-up using it.
    """
    price = lookup_price(model, card)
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
