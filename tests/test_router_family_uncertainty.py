from __future__ import annotations

from scripts.router_family_uncertainty import (
    paired_bootstrap,
    paired_scalar_bootstrap,
    triage_metrics,
)


def _row(decision: str) -> dict:
    return {"terminal_decision": decision}


def test_metrics_keep_three_error_directions() -> None:
    report = triage_metrics([
        ("approve", "escalate"),
        ("escalate", "approve"),
        ("reject", "reject"),
    ])

    assert report == {
        "bta": 100 / 3,
        "unsafe_release": 50.0,
        "over_refusal": 100.0,
    }


def test_bootstrap_moves_whole_mothers_and_is_seeded() -> None:
    expected = {
        "A-a": "approve", "A-e": "escalate", "A-r": "reject",
        "B-a": "approve", "B-e": "escalate", "B-r": "reject",
    }
    mother = {sample: sample.split("-")[0] for sample in expected}
    candidate = {
        (sample, "r1"): _row(want) for sample, want in expected.items()
    }
    baseline = {
        (sample, "r1"): _row("approve" if want == "escalate" else want)
        for sample, want in expected.items()
    }

    first = paired_bootstrap(
        expected, candidate, baseline, mother, draws=100, seed=7
    )
    second = paired_bootstrap(
        expected, candidate, baseline, mother, draws=100, seed=7
    )

    assert first == second
    assert first["mothers"] == 2
    assert first["candidate_minus_baseline"]["bta"]["point"] > 0
    assert first["candidate_minus_baseline"]["bta"]["one_sided_95"]["lower"] >= 0


def test_scalar_bootstrap_keeps_cost_pairs_with_their_mother() -> None:
    mothers = {"A-a": "A", "A-e": "A", "B-a": "B", "B-e": "B"}
    candidate = {
        (sample, "r1"): value
        for sample, value in {"A-a": 1.0, "A-e": 1.0, "B-a": 2.0, "B-e": 2.0}.items()
    }
    baseline = {key: value * 2 for key, value in candidate.items()}

    report = paired_scalar_bootstrap(
        candidate, baseline, mothers, draws=100, seed=7
    )

    assert report["mothers"] == 2
    assert report["candidate_to_baseline_ratio"]["point"] == 0.5
    assert report["candidate_to_baseline_ratio"]["one_sided_95"]["upper"] == 0.5
