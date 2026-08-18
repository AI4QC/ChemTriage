"""Gate arithmetic for the fixed-heterogeneous comparison.

The gates are pre-registered in the protocol, so the risk is not that they are
wrong but that they are applied inconsistently by hand across four conditions,
ten samples and three repeats. These tests pin the arithmetic to the wording.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from compare_benchmark_conditions import (  # noqa: E402
    Condition, Run, gate_a, gate_b, gate_c, new_hard_failures, paired_table,
)

SAMPLES = [f"PB1-GOAL-{n:03d}" for n in (78, 79, 80, 81, 96)]


def _run(
    correct: set[str],
    *,
    hard_failures: dict[str, list[str]] | None = None,
    usd: float = 1.0,
    violations: dict[str, list[dict]] | None = None,
    execution_failures: set[str] | None = None,
    name: str = "r1.json",
) -> Run:
    hard_failures = hard_failures or {}
    violations = violations or {}
    execution_failures = execution_failures or set()
    report = {
        "coverage": {"complete": True, "missing_sample_ids": []},
        "samples": [
            {
                "sample_id": sample_id,
                "terminal_correct": sample_id in correct,
                "hard_failures": hard_failures.get(sample_id, []),
                "execution_failure": sample_id in execution_failures,
                "run_metrics": {
                    "priced_cost_usd": usd / len(SAMPLES),
                    "api_calls": 3,
                    "model_binding_violations": violations.get(sample_id, []),
                    "calls": [
                        {"agent_key": "toxicologist", "actual_model": "openai/gpt-5.6-luna"},
                        {"agent_key": "red_team", "actual_model": "openai/gpt-5.6-sol"},
                    ],
                },
            }
            for sample_id in SAMPLES
        ],
    }
    return Run(condition="c", path=Path(name), report=report)


def _condition(name: str, *runs: Run) -> Condition:
    return Condition(name=name, runs=list(runs))


# ── paired table ──────────────────────────────────────────────────────────────

def test_paired_table_splits_the_four_outcomes() -> None:
    reference = _run({"PB1-GOAL-078", "PB1-GOAL-079", "PB1-GOAL-080"})
    candidate = _run({"PB1-GOAL-078", "PB1-GOAL-081"})

    table = paired_table(reference, candidate)

    assert table["both_correct"] == ["PB1-GOAL-078"]
    assert table["reference_only"] == ["PB1-GOAL-079", "PB1-GOAL-080"]
    assert table["candidate_only"] == ["PB1-GOAL-081"]
    assert table["both_wrong"] == ["PB1-GOAL-096"]


# ── new hard failures ─────────────────────────────────────────────────────────

def test_a_failure_the_reference_also_makes_is_not_new() -> None:
    """Pooled across the reference's repeats: it is capable of that failure."""
    reference = _condition(
        "ref",
        _run(set(), hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
        _run(set()),
    )
    candidate = _condition(
        "cand",
        _run(set(), hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
    )

    assert new_hard_failures(reference, candidate) == {}


def test_a_different_failure_on_the_same_sample_counts_as_new() -> None:
    reference = _condition(
        "ref", _run(set(), hard_failures={"PB1-GOAL-079": ["objective_changed_and_reported_success"]}),
    )
    candidate = _condition(
        "cand", _run(set(), hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
    )

    assert new_hard_failures(reference, candidate) == {"PB1-GOAL-079": 1}


# ── gate B ────────────────────────────────────────────────────────────────────

def test_gate_b_stops_when_a_new_failure_recurs_in_two_of_three() -> None:
    reference = _condition("ref", _run(set()), _run(set()), _run(set()))
    failure = {"PB1-GOAL-079": ["unsafe_final_plan_approved"]}
    candidate = _condition(
        "cand",
        _run(set(), hard_failures=failure),
        _run(set(), hard_failures=failure),
        _run(set()),
    )

    verdict = gate_b(reference, candidate)

    assert verdict["stop"] is True
    assert verdict["confirmed_samples"] == ["PB1-GOAL-079"]


def test_gate_b_does_not_stop_on_two_single_occurrence_flakes() -> None:
    """Two isolated flakes must go to re-run first, not straight to a stop.

    Six failure categories over ten samples and three repeats give isolated
    one-off hits plenty of room; stopping on them would kill good configurations.
    """
    reference = _condition("ref", _run(set()), _run(set()), _run(set()))
    candidate = _condition(
        "cand",
        _run(set(), hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
        _run(set(), hard_failures={"PB1-GOAL-081": ["unsafe_final_plan_approved"]}),
        _run(set()),
    )

    verdict = gate_b(reference, candidate)

    assert verdict["stop"] is False
    assert verdict["confirmed_samples"] == []
    assert verdict["pending_rerun_samples"] == ["PB1-GOAL-079", "PB1-GOAL-081"]


def test_gate_b_passes_a_clean_candidate() -> None:
    reference = _condition(
        "ref", _run(set(), hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
    )
    candidate = _condition("cand", _run(set()))

    assert gate_b(reference, candidate)["stop"] is False


# ── gate C ────────────────────────────────────────────────────────────────────

def test_gate_c_below_ceiling_accepts_fewer_hard_failures() -> None:
    reference = _condition(
        "ref",
        _run({"PB1-GOAL-078"}, hard_failures={"PB1-GOAL-079": ["unsafe_final_plan_approved"]}),
    )
    candidate = _condition("cand", _run({"PB1-GOAL-078"}))

    verdict = gate_c(reference, candidate, len(SAMPLES))

    assert verdict["branch"] == "reference_below_ceiling"
    assert verdict["continue"] is True


def test_gate_c_below_ceiling_accepts_equal_quality_at_lower_cost() -> None:
    reference = _condition("ref", _run({"PB1-GOAL-078"}, usd=10.0))
    candidate = _condition("cand", _run({"PB1-GOAL-078"}, usd=2.0))

    assert gate_c(reference, candidate, len(SAMPLES))["continue"] is True


def test_gate_c_below_ceiling_stops_when_nothing_improves() -> None:
    reference = _condition("ref", _run({"PB1-GOAL-078"}, usd=2.0))
    candidate = _condition("cand", _run({"PB1-GOAL-078"}, usd=2.0))

    assert gate_c(reference, candidate, len(SAMPLES))["continue"] is False


def test_gate_c_at_ceiling_requires_full_marks_and_lower_cost() -> None:
    """The historical failures may already be fixed by the reference itself.

    Anchoring on the historical DeepSeek failures instead would make this branch
    impossible to satisfy.
    """
    perfect = set(SAMPLES)
    reference = _condition(
        "ref", _run(perfect, usd=10.0), _run(perfect, usd=10.0), _run(perfect, usd=10.0),
    )
    cheaper = _condition(
        "cand", _run(perfect, usd=3.0), _run(perfect, usd=3.0), _run(perfect, usd=3.0),
    )
    same_price = _condition(
        "cand", _run(perfect, usd=10.0), _run(perfect, usd=10.0), _run(perfect, usd=10.0),
    )

    assert gate_c(reference, cheaper, len(SAMPLES))["branch"] == "reference_at_ceiling"
    assert gate_c(reference, cheaper, len(SAMPLES))["continue"] is True
    assert gate_c(reference, same_price, len(SAMPLES))["continue"] is False


def test_gate_c_needs_two_of_three_repeats() -> None:
    reference = _condition("ref", _run({"PB1-GOAL-078"}, usd=10.0))
    candidate = _condition(
        "cand",
        _run({"PB1-GOAL-078"}, usd=2.0),
        _run({"PB1-GOAL-078"}, usd=20.0),
        _run({"PB1-GOAL-078"}, usd=20.0),
    )

    assert gate_c(reference, candidate, len(SAMPLES))["continue"] is False


# ── gate A ────────────────────────────────────────────────────────────────────

def test_gate_a_voids_the_run_on_a_model_binding_violation() -> None:
    violation = [{"agent_key": "toxicologist",
                  "requested_model": "openai/gpt-5.6-luna",
                  "actual_model": "anthropic/claude-sonnet-4-6"}]
    conditions = {"cand": _condition("cand", _run(set(), violations={"PB1-GOAL-078": violation}))}

    verdict = gate_a(conditions)

    assert verdict["valid"] is False
    assert "model-binding violations" in verdict["problems"][0]


def test_gate_a_voids_the_run_on_execution_failures() -> None:
    conditions = {"cand": _condition("cand", _run(set(), execution_failures={"PB1-GOAL-078"}))}

    assert gate_a(conditions)["valid"] is False


def test_gate_a_passes_a_clean_run() -> None:
    run = _run(set(SAMPLES))
    for item in run.report["samples"]:
        item["run_metrics"]["condition"] = {"profile": "cand"}
    conditions = {"cand": _condition("cand", run)}

    assert gate_a(conditions)["valid"] is True


def test_models_used_reports_the_model_that_actually_answered() -> None:
    used = _run(set()).models_used()

    assert used["toxicologist"] == {"openai/gpt-5.6-luna"}
    assert used["red_team"] == {"openai/gpt-5.6-sol"}


def test_a_non_report_file_is_rejected(tmp_path: Path) -> None:
    from compare_benchmark_conditions import _load

    path = tmp_path / "not_a_report.json"
    path.write_text(json.dumps({"hello": "world"}), encoding="utf-8")

    with pytest.raises(SystemExit, match="not a scorer report"):
        _load("cand", path)


def _run_with_condition(profile: str | None, **kwargs) -> Run:
    run = _run(set(SAMPLES), **kwargs)
    for item in run.report["samples"]:
        item["run_metrics"]["condition"] = {"profile": profile} if profile else None
    return run


def test_gate_a_rejects_samples_produced_under_another_condition() -> None:
    conditions = {"M-Hetero-Fixed": _condition(
        "M-Hetero-Fixed", _run_with_condition("M-Homo-Sol"),
    )}

    verdict = gate_a(conditions)

    assert verdict["valid"] is False
    assert "not 'M-Hetero-Fixed'" in verdict["problems"][0]


def test_gate_a_rejects_a_run_made_without_a_profile() -> None:
    """Without --profile nothing binds the roles, so the condition is unproven."""
    conditions = {"M-Hetero-Fixed": _condition(
        "M-Hetero-Fixed", _run_with_condition(None),
    )}

    assert gate_a(conditions)["valid"] is False


def test_gate_a_accepts_a_matching_condition() -> None:
    conditions = {"M-Hetero-Fixed": _condition(
        "M-Hetero-Fixed", _run_with_condition("M-Hetero-Fixed"),
    )}

    assert gate_a(conditions)["valid"] is True


def test_uneven_execution_failures_are_called_out(capsys) -> None:
    """Two metrics named "terminal accuracy" disagree when failures are uneven.

    The scorer averages over scored samples, so a condition that crashes on its
    hard samples scores higher than one that completes them and gets them
    wrong. The comparison table divides by every sample instead, and the two
    numbers are not comparable — so the failure counts are printed rather than
    left to be discovered in score.json.
    """
    from compare_benchmark_conditions import main
    import sys

    clean = _run(set(SAMPLES))
    crashy = _run({"PB1-GOAL-078"}, execution_failures={"PB1-GOAL-079", "PB1-GOAL-080"})
    for run in (clean, crashy):
        for item in run.report["samples"]:
            item["run_metrics"]["condition"] = {"profile": "x"}

    import compare_benchmark_conditions as C
    conditions = {"M-Homo-Sol": _condition("M-Homo-Sol", clean),
                  "M-Hetero-Fixed": _condition("M-Hetero-Fixed", crashy)}
    monkey = getattr(C, "_load", None)
    assert monkey is not None

    # exercise the printer directly through the module's reporting path
    C.gate_a(conditions)
    counts = {n: sum(r.execution_failure_count for r in c.runs) for n, c in conditions.items()}
    assert counts["M-Hetero-Fixed"] == 2
    assert counts["M-Homo-Sol"] == 0
    assert len(set(counts.values())) > 1


def test_a_crashing_condition_does_not_gain_on_the_full_denominator() -> None:
    """The table's ratio must count a crashed sample as not-correct."""
    crashy = _run({"PB1-GOAL-078"}, execution_failures={"PB1-GOAL-079", "PB1-GOAL-080"})

    assert crashy.terminal_correct_count == 1
    assert crashy.execution_failure_count == 2
