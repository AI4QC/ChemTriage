"""A failed sample still spent money, so it still has to report what it spent.

The runner used to attach per-call telemetry only on the success path. That is
backwards: a sample that broke is exactly when "which model actually answered"
is worth knowing, and the tokens a mid-flight failure burned are billed whether
or not anything records them.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from benchmark_profiles import LUNA, SOL  # noqa: E402
from run_plan_benchmark_v1 import _attach_call_telemetry  # noqa: E402


def _call(agent_key: str, model: str, *, actual: str | None = None,
          matches: bool | None = True, pt: int = 1000, ct: int = 100) -> dict:
    return {
        "agent_key": agent_key,
        "requested_model": model,
        "actual_model": model if actual is None else actual,
        "model_matches_request": matches,
        "prompt_tokens": pt,
        "completion_tokens": ct,
    }


def test_a_failed_sample_carries_its_calls_and_its_cost() -> None:
    metrics: dict = {"provider_status": "failed"}
    calls = [_call("planner", SOL, pt=41_579, ct=11_925)]

    _attach_call_telemetry(metrics, calls, {"profile": "M-Homo-Luna"})

    assert metrics["calls"] == calls
    assert metrics["condition"] == {"profile": "M-Homo-Luna"}
    # Real token counts from the M-Homo-Luna probe on 2026-08-18, priced at
    # the vendor list rate of $5.00/M prompt and $30.00/M completion.
    assert metrics["priced_cost_usd"] == 0.565645
    assert metrics["rate_card"] == "openai"


def test_a_binding_violation_on_a_failed_sample_is_still_reported() -> None:
    """Gate A voids on execution failures anyway; the point is diagnosis.

    Without this, the one run where a model was substituted and the workflow
    then broke leaves no record of the substitution.
    """
    metrics: dict = {}
    calls = [_call("toxicologist", LUNA, actual="anthropic/claude-sonnet-4-6", matches=False)]

    _attach_call_telemetry(metrics, calls, None)

    assert metrics["model_binding_violations"] == [
        {"agent_key": "toxicologist",
         "requested_model": LUNA,
         "actual_model": "anthropic/claude-sonnet-4-6"},
    ]


def test_unverified_binding_is_not_counted_as_a_violation() -> None:
    """`None` means the gateway did not say, which is not the same as wrong."""
    metrics: dict = {}
    _attach_call_telemetry(metrics, [_call("router", SOL, actual=None, matches=None)], None)

    assert metrics["model_binding_violations"] == []


def test_a_sample_that_made_no_calls_reports_zero_rather_than_nothing() -> None:
    metrics: dict = {}
    _attach_call_telemetry(metrics, [], {"profile": "S-Luna"})

    assert metrics["calls"] == []
    assert metrics["priced_cost_usd"] == 0.0
    assert metrics["condition"] == {"profile": "S-Luna"}


def test_an_unpriced_model_does_not_silently_price_as_free() -> None:
    """`estimate_usd` returns 0 for an unknown model, so the call record stays.

    The zero is visible in `calls`, which is what lets a reader notice that a
    model is missing from the table instead of trusting a total that quietly
    dropped it.
    """
    metrics: dict = {}
    calls = [_call("planner", "some/unlisted-model", pt=10_000, ct=1_000)]

    _attach_call_telemetry(metrics, calls, None)

    assert metrics["priced_cost_usd"] == 0.0
    assert metrics["calls"][0]["requested_model"] == "some/unlisted-model"


def test_a_codex_style_model_id_is_priced_like_its_openrouter_twin() -> None:
    """OpenRouter says `openai/gpt-5.6-sol`; Codex says `gpt-5.6-sol`.

    Same model, so the same card must price it. Before this, routing the
    experiment through a Codex subscription proxy would have priced every
    single call at zero and reported a complete-looking $0.00 total, silently
    destroying the one number the whole telemetry exists to produce.
    """
    bare: dict = {}
    prefixed: dict = {}
    _attach_call_telemetry(bare, [_call("planner", "gpt-5.6-sol", pt=1_000_000, ct=0)], None)
    _attach_call_telemetry(
        prefixed, [_call("planner", "openai/gpt-5.6-sol", pt=1_000_000, ct=0)], None,
    )

    assert bare["priced_cost_usd"] == prefixed["priced_cost_usd"] == 5.0
    assert bare["unpriced_models"] == []


def test_a_model_with_no_published_rate_is_named_not_hidden() -> None:
    metrics: dict = {}
    _attach_call_telemetry(metrics, [_call("planner", "some/unlisted-model")], None)

    assert metrics["priced_cost_usd"] == 0.0
    assert metrics["unpriced_models"] == ["some/unlisted-model"]


def test_a_record_from_other_code_is_not_reused() -> None:
    """Same models is not the same system.

    The condition fingerprint covers models and sampling. A parser or workflow
    change alters which samples survive without touching either, so resuming
    across one silently mixes two systems into a single report.
    """
    from run_plan_benchmark_v1 import _raw_record_is_reusable

    condition = {"profile": "M-Hetero-Fixed"}
    record = {"raw_output": {"decision": "approve"}, "condition": condition,
              "code_version": "abc1234"}

    assert _raw_record_is_reusable(record, condition, "abc1234") is True
    assert _raw_record_is_reusable(record, condition, "def5678") is False


def test_a_record_predating_version_stamping_is_not_reused() -> None:
    """Unstamped means unknown, and unknown is not a match."""
    from run_plan_benchmark_v1 import _raw_record_is_reusable

    condition = {"profile": "M-Hetero-Fixed"}
    record = {"raw_output": {"decision": "approve"}, "condition": condition}

    assert _raw_record_is_reusable(record, condition, "abc1234") is False
