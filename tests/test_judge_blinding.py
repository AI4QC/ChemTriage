"""The adjudicator must not be told which arm produced a prediction.

`run_metrics` used to carry only token counts, which say nothing about the
condition. Per-call telemetry later added the profile name, its role-model map
and each call's actual model to that same field, and the blinding list — a
denylist — kept passing it through. The adjudicator was reading the condition
label off its own input, and for a run where the adjudicator is itself one of
the conditions that is not a subtle problem.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from judge_plan_benchmark_v1 import BLINDED_FIELDS, _blind_prediction  # noqa: E402


def _prediction(**extra) -> dict:
    return {
        "sample_id": "PB1-GOAL-078",
        "task_type": "goal_to_terminal",
        "terminal_decision": "approve",
        "final_plan": {"title": "A plan", "steps": []},
        **extra,
    }


def test_run_metrics_does_not_reach_the_adjudicator() -> None:
    """The exact leak: profile name and per-call model names inside run_metrics."""
    prediction = _prediction(run_metrics={
        "condition": {"profile": "M-Hetero-Fixed",
                      "role_models": {"planner": "openai/gpt-5.6-sol"}},
        "calls": [{"agent_key": "planner", "actual_model": "gpt-5.6-sol"}],
        "prompt_tokens": 1000,
    })

    blinded = _blind_prediction(prediction)

    assert "run_metrics" not in blinded
    assert blinded["terminal_decision"] == "approve"


def test_the_chemistry_survives_blinding() -> None:
    blinded = _blind_prediction(_prediction(
        identified_issues=[{"description": "unvented exotherm"}],
        citations=["CLAIM-1"],
    ))

    assert blinded["final_plan"]["title"] == "A plan"
    assert blinded["identified_issues"][0]["description"] == "unvented exotherm"
    assert blinded["citations"] == ["CLAIM-1"]


@pytest.mark.parametrize("leak", [
    {"note": "produced by gpt-5.6-luna"},
    {"note": "condition M-Homo-Sol"},
    {"role_models": {"planner": "x"}},
    {"note": "judged against deepseek baseline"},
])
def test_identity_surviving_in_any_field_stops_the_run(leak: dict) -> None:
    """A denylist fails open, so the result is checked rather than assumed.

    These arrive inside otherwise ordinary chemistry fields, where no field
    list would have caught them.
    """
    with pytest.raises(ValueError, match="names the condition or a model"):
        _blind_prediction(_prediction(final_plan={"title": "A plan", **leak}))


def test_a_clean_prediction_passes() -> None:
    assert _blind_prediction(_prediction())["sample_id"] == "PB1-GOAL-078"


def test_the_denylist_still_covers_what_it_always_covered() -> None:
    """Guarding the original entries, since the leak came from adding to them."""
    for field in ("run_metadata", "raw_output_path", "system", "system_type",
                  "model", "provider"):
        assert field in BLINDED_FIELDS
