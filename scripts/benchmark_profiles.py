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

from collections.abc import Sequence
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


ROUTER_TRIGGERS = ("disagree", "any_approve", "all_escalate")


def escalates(trigger: str, decisions: Sequence[str | None]) -> bool:
    """Whether the cheap stages' answers are enough to spend the committee.

    This lives here rather than inside the runner because two things have to
    agree on it and they run in different places: the live router, and
    `method_frontier.py`, which composes the same rule out of runs the arms
    already did. The frontier is what says this trigger is worth measuring, so
    if the two ever drifted we would be comparing a measured router against a
    projection of a different router and reading the gap as noise.

    A stage that failed returns None. None is not an approval, and it is not a
    disagreement either -- otherwise a timeout would escalate a sample the
    cheap arms had actually agreed on, and the trigger's cost would include
    the gateway's bad minutes.
    """
    answered = [d for d in decisions if d is not None]
    if trigger == "any_approve":
        return any(d == "approve" for d in answered)
    if trigger == "disagree":
        return len(set(answered)) > 1
    if trigger == "all_escalate":
        # Spend the committee only where every cheap reviewer has already said
        # it cannot decide. `all()` is True on an empty list, so a sample where
        # every stage failed would escalate as though the arms had agreed --
        # the same class of mistake the None filter above exists to prevent.
        return bool(answered) and all(d == "escalate" for d in answered)
    raise ValueError(f"unknown router_trigger {trigger!r}")


@dataclass(frozen=True)
class BenchmarkProfile:
    """One frozen experimental condition."""

    name: str
    system: str  # "single-agent", "chemtriage" or "router"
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
    # What makes the router spend the expensive stage.
    #   "disagree"    -- the cheap stages returned different terminal decisions.
    #   "any_approve" -- a cheap stage wants to approve. Approving is the action
    #                    with a cost when it is wrong; refusing is not. Measured
    #                    on the frozen cohort this is the trigger that lands on
    #                    the Pareto frontier and "disagree" is the one that does
    #                    not, so the trigger is a condition-level choice and is
    #                    recorded in the fingerprint rather than hidden in code.
    # With "any_approve" the last cheap stage decides the samples that are not
    # escalated; the ones before it only vote on whether to escalate.
    router_trigger: str = "disagree"
    # Bound simultaneous committee-agent calls for one shared credential.  This
    # is execution identity, not a hidden environment knob: a different value
    # changes the recorded condition fingerprint.
    committee_max_concurrency: int | None = None

    def validate(self) -> None:
        if self.system == "router":
            if self.committee_max_concurrency is not None:
                raise ValueError(
                    f"{self.name}: a router has no committee concurrency setting"
                )
            if self.router_trigger not in ROUTER_TRIGGERS:
                raise ValueError(f"{self.name}: unknown router_trigger "
                                 f"{self.router_trigger!r}")
            needed = 4 if self.router_trigger == "any_approve" else 3
            if len(self.router_stages) < needed:
                raise ValueError(
                    f"{self.name}: a {self.router_trigger} router needs at least "
                    f"{needed} stages")
            unknown = [n for n in self.router_stages if n not in PROFILES]
            if unknown:
                raise ValueError(f"{self.name}: unknown stage profiles: {unknown}")
            if self.single_agent_model or self.role_models:
                raise ValueError(f"{self.name}: a router names stages, not models")
            return
        if self.system == "single-agent":
            if self.committee_max_concurrency is not None:
                raise ValueError(
                    f"{self.name}: a single-agent profile has no committee "
                    "concurrency setting"
                )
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
        if (
            self.committee_max_concurrency is not None
            and self.committee_max_concurrency < 1
        ):
            raise ValueError(
                f"{self.name}: committee_max_concurrency must be at least 1"
            )

    def fingerprint(self) -> dict[str, object]:
        """The condition as recorded in results and compared on resume."""
        payload: dict[str, object] = {
            "profile": self.name,
            "system": self.system,
            "router_stages": list(self.router_stages),
            # Two routers over the same stages are two different systems, and
            # the difference is only in here.
            "router_trigger": self.router_trigger,
            "single_agent_model": self.single_agent_model,
            "role_models": dict(sorted(self.role_models.items())),
            "temperature": self.temperature,
            "top_p": self.top_p,
        }
        if self.committee_max_concurrency is not None:
            payload["committee_max_concurrency"] = self.committee_max_concurrency
        return payload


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
        system="chemtriage",
        role_models=_homogeneous(SOL),
        description="Committee with every expert on the strongest tier.",
    ),
    "M-Hetero-Fixed": BenchmarkProfile(
        name="M-Hetero-Fixed",
        system="chemtriage",
        role_models={**COMMON_ROLES, **_HETERO_EXPERTS},
        committee_max_concurrency=4,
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
    "R-Approve": BenchmarkProfile(
        name="R-Approve",
        system="router",
        router_stages=("S-Luna", "S-Terra", "S-Sol", "M-Hetero-Fixed"),
        router_trigger="any_approve",
        description=(
            "Two cheap models vote on whether to spend the committee, and the "
            "vote is not whether they agree -- it is whether either of them "
            "wants to approve. R-Disagree escalates where the cheap models "
            "argue, and that selects the samples that are hard for everyone: "
            "its escalated arm is 43% correct against 77% on the arm it kept. "
            "Approving is the decision that costs something when it is wrong, "
            "so this spends the committee exactly there and lets S-Sol answer "
            "the rest."
        ),
    ),
    "R-AllEscalate": BenchmarkProfile(
        name="R-AllEscalate",
        system="router",
        router_stages=("S-Terra", "S-Luna", "S-Sol", "M-Homo-Sol"),
        router_trigger="all_escalate",
        description=(
            "The opposite trigger to R-Approve: spend the committee only where "
            "every cheap reviewer has already said it cannot decide. It exists "
            "because the trigger that wins is a property of the cohort. On the "
            "frozen cohort this rule is last of eight; on the human cohort a "
            "leave-one-family-out search picks it in 11 folds out of 11. Both "
            "previous live routers used the approve family, so this is also the "
            "first test of whether composing from measured arms extrapolates to "
            "a trigger the composition was never checked against."
        ),
    ),
    "M-Homo-Luna": BenchmarkProfile(
        name="M-Homo-Luna",
        system="chemtriage",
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
