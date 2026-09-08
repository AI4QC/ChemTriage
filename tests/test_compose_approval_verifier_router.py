from __future__ import annotations

from scripts.compose_approval_verifier_router import combine_usage, compose_row


def _row(decision: str, calls: int = 1) -> dict:
    return {
        "sample_id": "S1",
        "terminal_decision": decision,
        "run_metrics": {
            "api_calls": calls,
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "total_tokens": 12,
            "elapsed_seconds": 1,
        },
    }


def test_cheap_nonapproval_is_monotonically_preserved() -> None:
    row = compose_row(
        "S1", _row("escalate"), _row("approve"), None, "terra", "sol"
    )

    assert row["terminal_decision"] == "escalate"
    assert row["router"]["verifier_consulted"] is False
    assert row["run_metrics"]["api_calls"] == 1


def test_cheap_approval_requires_strong_verifier() -> None:
    row = compose_row(
        "S1", _row("approve"), _row("reject", calls=2), None, "terra", "sol"
    )

    assert row["terminal_decision"] == "reject"
    assert row["router"]["path"] == "cheap_approve_verified"
    assert row["run_metrics"]["api_calls"] == 3


def test_provider_failure_falls_back_without_becoming_a_verdict() -> None:
    failure = {
        "failure_class": "provider_refused",
        "run_metrics": {"api_calls": 0, "elapsed_seconds": 5},
    }

    row = compose_row(
        "S1", None, _row("escalate"), failure, "terra", "sol"
    )

    assert row["terminal_decision"] == "escalate"
    assert row["router"]["cheap_failure_class"] == "provider_refused"


def test_usage_sums_when_both_stages_use_the_same_model() -> None:
    metrics = combine_usage(
        _row("approve")["run_metrics"],
        _row("reject", calls=2)["run_metrics"],
        "sol",
        "sol",
    )

    assert metrics["by_model"]["sol"]["api_calls"] == 3
