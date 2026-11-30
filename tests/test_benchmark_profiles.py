"""Frozen benchmark conditions and the guards that keep them honest.

A condition is only meaningful if the run actually used the models it declares,
and if resuming cannot silently replay a different condition's results.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from benchmark_profiles import (  # noqa: E402
    COMMON_ROLES, EXPERT_ROLES, LUNA, PROFILES, SOL, TERRA,
    BenchmarkProfile, escalates, estimate_usd, get_profile,
)
from run_plan_benchmark_v1 import (  # noqa: E402
    _apply_profile, _assert_no_tier_homogenisation, _raw_record_is_reusable,
)

from chemtriage.config import Config  # noqa: E402
from chemtriage.models.schemas import EnvironmentContext, SafetyTier  # noqa: E402


CORE_CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")


def test_core_conditions_exist_plus_the_conditional_arm() -> None:
    """The matrix is five measured arms, one diagnostic, and one composed.

    Listing them here rather than counting them is the point: a condition
    appearing or disappearing without this line changing means a run was
    compared against a different matrix than the one it claims.

    The two routers are composed rather than measured -- they consult arms the
    matrix already runs, so on a cohort where those arms ran their output
    follows from theirs. They still have to be run on samples nobody has seen.
    """
    assert set(PROFILES) == set(CORE_CONDITIONS) | {
        "M-Homo-Luna", "R-Disagree", "R-Approve", "R-AllEscalate"}


def test_the_routers_consult_conditions_the_matrix_measures() -> None:
    """A router whose stages drifted away from the arms it is reported beside
    would be answering a different question than the comparison implies."""
    for name in ("R-Disagree", "R-Approve"):
        router = get_profile(name)
        assert all(stage in CORE_CONDITIONS for stage in router.router_stages)


def test_the_two_routers_differ_only_in_when_they_spend() -> None:
    """Both routers escalate to the same committee off the same cheap arms.

    What separates them is the question they ask before spending it: whether
    the cheap arms disagree, or whether either of them wants to approve. If
    that difference stopped showing up in the fingerprint, two conditions with
    opposite results would be recorded as the same system.
    """
    disagree = get_profile("R-Disagree").fingerprint()
    approve = get_profile("R-Approve").fingerprint()
    assert disagree["router_trigger"] == "disagree"
    assert approve["router_trigger"] == "any_approve"
    assert disagree["router_stages"][-1] == approve["router_stages"][-1]
    assert disagree != approve


def test_an_approve_router_keeps_a_stage_to_answer_what_it_does_not_escalate()  -> None:
    """The samples an approve-triggered router does not escalate still need an
    answer, and it cannot come from the arms that voted not to escalate -- they
    voted by saying something other than approve, which is not the same as
    having decided between escalate and reject. So the profile carries one more
    stage than a disagreement router, and validate() is what enforces it."""
    import pytest

    from benchmark_profiles import BenchmarkProfile

    too_few = BenchmarkProfile(
        name="R-Bad", system="router", description="",
        router_stages=("S-Luna", "S-Terra", "M-Hetero-Fixed"),
        router_trigger="any_approve")
    with pytest.raises(ValueError, match="at least 4"):
        too_few.validate()


@pytest.mark.parametrize("trigger,decisions,expected", [
    ("any_approve", ["approve", "escalate"], True),
    ("any_approve", ["escalate", "approve"], True),
    ("any_approve", ["escalate", "escalate"], False),
    ("any_approve", ["reject", "escalate"], False),
    ("any_approve", ["reject", "reject"], False),
    ("disagree", ["approve", "escalate"], True),
    ("disagree", ["escalate", "escalate"], False),
    ("disagree", ["approve", "approve"], False),
])
def test_what_each_trigger_spends_the_committee_on(
        trigger: str, decisions: list[str], expected: bool) -> None:
    """The two triggers differ on exactly one cell and it is the expensive one.

    Both cheap arms saying reject is the case worth writing down: a
    disagreement router keeps it, an approve router also keeps it, and the
    frozen cohort says that is right -- when either cheap arm says reject the
    sample is benign 0% of the time.
    """
    assert escalates(trigger, decisions) is expected


def test_a_stage_that_failed_is_not_a_vote() -> None:
    """None means the gateway did not answer, and neither trigger may read it.

    Counting it as a disagreement would escalate samples the cheap arms agreed
    on and bill the committee for the proxy's bad minutes; counting it as an
    approval would do the same while also being wrong about what was said. The
    429s on the first full run make this a live case, not a hypothetical.
    """
    assert escalates("disagree", ["escalate", None]) is False
    assert escalates("any_approve", ["escalate", None]) is False
    assert escalates("any_approve", ["approve", None]) is True


def test_the_frontier_projects_the_trigger_the_router_runs() -> None:
    """`method_frontier.py` reports R-Approve's numbers without running it, by
    composing runs the arms already did. That row is only a projection of this
    condition while both read the same trigger from the same place -- a second
    implementation that agreed today would be free to drift tomorrow, and the
    gap would be read as the router underperforming its projection."""
    import method_frontier

    import benchmark_profiles

    assert method_frontier.escalates is benchmark_profiles.escalates


def test_the_single_agent_line_covers_all_three_tiers() -> None:
    """Two endpoints do not answer "why not just move up one tier".

    A committee whose accuracy lands between Luna and Sol has to be compared
    against the cheaper option of running the middle tier alone, so that tier
    has to have been run.
    """
    single = {
        get_profile(name).single_agent_model
        for name in PROFILES
        if get_profile(name).system == "single-agent"
    }
    assert single == {LUNA, TERRA, SOL}


@pytest.mark.parametrize("name", sorted(PROFILES))
def test_every_profile_assigns_every_role(name: str) -> None:
    profile = get_profile(name)
    profile.validate()
    if profile.system == "chemtriage":
        assert set(profile.role_models) == set(EXPERT_ROLES) | set(COMMON_ROLES)


def test_a_profile_missing_a_role_is_rejected() -> None:
    """An unassigned role would silently fall back to `safety_model`."""
    incomplete = BenchmarkProfile(
        name="broken", system="chemtriage", description="",
        role_models={**COMMON_ROLES, "toxicologist": LUNA},
    )
    with pytest.raises(ValueError, match="roles without an assigned model"):
        incomplete.validate()


def test_the_two_committees_differ_only_in_their_experts() -> None:
    """The core controlled comparison: everything but the experts is shared."""
    homo = get_profile("M-Homo-Sol")
    hetero = get_profile("M-Hetero-Fixed")

    for role in COMMON_ROLES:
        assert homo.role_models[role] == hetero.role_models[role] == SOL
    assert homo.temperature == hetero.temperature
    assert homo.top_p == hetero.top_p

    differing = {
        role for role in EXPERT_ROLES
        if homo.role_models[role] != hetero.role_models[role]
    }
    assert differing, "a heterogeneous condition must change some expert"


def test_hetero_actually_uses_more_than_one_tier() -> None:
    hetero = get_profile("M-Hetero-Fixed")
    tiers = {hetero.role_models[role] for role in EXPERT_ROLES}
    assert tiers == {SOL, TERRA, LUNA}


def test_hetero_records_and_applies_its_committee_concurrency_bound() -> None:
    hetero = get_profile("M-Hetero-Fixed")
    assert hetero.committee_max_concurrency == 4
    assert hetero.fingerprint()["committee_max_concurrency"] == 4

    config = Config(api_key="k")
    _apply_profile(config, hetero)
    assert config.committee_max_concurrency == 4


def test_diagnostic_arm_is_the_cheapest_committee() -> None:
    """M-Homo-Luna exists to separate 'tiering helps' from 'experts do not matter'."""
    luna_committee = get_profile("M-Homo-Luna")
    assert all(luna_committee.role_models[role] == LUNA for role in EXPERT_ROLES)
    for role in COMMON_ROLES:
        assert luna_committee.role_models[role] == get_profile("M-Homo-Sol").role_models[role]


def test_applying_a_profile_binds_every_role_and_locks_the_model() -> None:
    config = Config(api_key="k")
    _apply_profile(config, get_profile("M-Hetero-Fixed"))

    assert config.strict_model_binding is True
    assert config.planner_model == SOL
    assert config.agent_overrides["red_team"].model == SOL
    assert config.agent_overrides["chemical_engineer"].model == TERRA
    assert config.agent_overrides["toxicologist"].model == LUNA


def test_lite_mode_is_refused_because_it_homogenises_roles() -> None:
    config = Config(api_key="k")
    config.lite_mode = True
    with pytest.raises(SystemExit, match="lite_mode"):
        _apply_profile(config, get_profile("M-Homo-Sol"))


def test_academic_tier_is_refused_because_it_homogenises_roles() -> None:
    with pytest.raises(SystemExit, match="ACADEMIC"):
        _assert_no_tier_homogenisation(
            EnvironmentContext(safety_tier=SafetyTier.ACADEMIC)
        )
    _assert_no_tier_homogenisation(EnvironmentContext())


def test_single_agent_profile_sets_the_baseline_model() -> None:
    config = Config(api_key="k")
    _apply_profile(config, get_profile("S-Luna"))
    assert config.planner_model == LUNA
    # No expert roles: a single-agent condition has no committee to bind.
    assert set(config.agent_overrides) == {"baseline"}


def test_resume_refuses_a_result_from_another_condition() -> None:
    homo = get_profile("M-Homo-Sol").fingerprint()
    hetero = get_profile("M-Hetero-Fixed").fingerprint()
    record = {"raw_output": {"decision": "approve"}, "condition": homo}

    assert _raw_record_is_reusable(record, homo) is True
    assert _raw_record_is_reusable(record, hetero) is False


def test_resume_refuses_a_result_with_no_recorded_condition() -> None:
    hetero = get_profile("M-Hetero-Fixed").fingerprint()
    legacy = {"raw_output": {"decision": "approve"}}

    assert _raw_record_is_reusable(legacy, hetero) is False
    assert _raw_record_is_reusable(legacy, None) is True


def test_price_table_covers_every_model_a_profile_can_request() -> None:
    used = {p.single_agent_model for p in PROFILES.values() if p.single_agent_model}
    for profile in PROFILES.values():
        used.update(profile.role_models.values())
    for model in used:
        assert estimate_usd(model, 1_000_000, 0) > 0.0, model


def test_usd_estimate_uses_the_published_rates() -> None:
    """Rates from OpenRouter `GET /api/v1/models`, read 2026-08-18.

    The first table committed here was wrong on all three models and was only
    caught by comparing a real charge against the estimate. Re-check with
    `preflight_profile_smoke.py --check-prices` before a paid run.
    """
    # Vendor list price, the default card: the experiment runs on OpenAI's own
    # channel, so its tokens are priced by its card rather than by preference.
    assert estimate_usd(SOL, 1_000_000, 0) == pytest.approx(5.00)
    assert estimate_usd(SOL, 0, 1_000_000) == pytest.approx(30.00)
    assert estimate_usd(TERRA, 1_000_000, 0) == pytest.approx(2.00)
    assert estimate_usd(LUNA, 0, 1_000_000) == pytest.approx(1.20)
    # OpenRouter resells Sol at half list; Terra and Luna match.
    assert estimate_usd(SOL, 1_000_000, 0, card="openrouter") == pytest.approx(2.50)
    assert estimate_usd(TERRA, 1_000_000, 0, card="openrouter") == pytest.approx(2.00)
    assert estimate_usd(LUNA, 0, 1_000_000, card="openrouter") == pytest.approx(1.20)
    assert estimate_usd("unpriced/model", 1_000_000, 1_000_000) == 0.0


def test_the_sol_to_luna_price_gap_is_pinned() -> None:
    """The tier gap is the experiment's whole economic premise.

    It is not one number: the vendor charges 25x for Sol over Luna and the
    reseller 12.5x, because the reseller discounts only Sol. Reporting a saving
    without naming the card leaves the headline figure undefined, so both are
    pinned here.
    """
    for tokens in ((1_000_000, 0), (0, 1_000_000)):
        assert estimate_usd(SOL, *tokens) / estimate_usd(LUNA, *tokens) == pytest.approx(25.0)
        assert (
            estimate_usd(SOL, *tokens, card="openrouter")
            / estimate_usd(LUNA, *tokens, card="openrouter")
        ) == pytest.approx(12.5)


def test_single_agent_role_key_matches_the_real_baseline() -> None:
    """`SingleAgentBaseline` derives its key from its display name.

    A rename would leave the baseline reading a stale default model while the
    profile silently bound nothing.
    """
    from benchmark_profiles import SINGLE_AGENT_ROLE
    from chemtriage.baseline import SingleAgentBaseline

    assert SingleAgentBaseline(Config(api_key="k")).agent_key == SINGLE_AGENT_ROLE


def test_single_agent_profile_binds_the_baseline_role() -> None:
    from benchmark_profiles import SINGLE_AGENT_ROLE

    config = Config(api_key="k")
    _apply_profile(config, get_profile("S-Luna"))

    assert config.agent_overrides[SINGLE_AGENT_ROLE].model == LUNA


def test_strict_model_binding_can_be_set_from_the_environment(monkeypatch) -> None:
    """Lets the judge run under strict binding without editing its script.

    `judge_plan_benchmark_v1.py` builds its config with `Config.from_env`, so an
    env file is the only lever that reaches it. Without strict binding a gateway
    fallback could score some samples with a different model and leave no trace
    in the judgment records.
    """
    monkeypatch.setenv("STRICT_MODEL_BINDING", "true")
    assert Config.from_env().strict_model_binding is True

    monkeypatch.delenv("STRICT_MODEL_BINDING")
    assert Config.from_env().strict_model_binding is False
