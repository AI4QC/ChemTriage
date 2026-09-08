from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/router_htr_eval.py"
SPEC = importlib.util.spec_from_file_location("router_htr_eval", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def _row(sample_id: str, decision: str, calls: int = 4) -> dict:
    return {
        "sample_id": sample_id,
        "terminal_decision": decision,
        "run_metrics": {"api_calls": calls},
    }


def test_escalate_search_score_prefers_exact_over_reject_at_equal_safety() -> None:
    expected = {"a": "escalate", "b": "escalate"}
    exact = MODULE.metrics(
        expected,
        {("a", "r1"): _row("a", "escalate"), ("b", "r1"): _row("b", "reject")},
        repeats=1,
    )
    conservative = MODULE.metrics(
        expected,
        {("a", "r1"): _row("a", "reject"), ("b", "r1"): _row("b", "reject")},
        repeats=1,
    )

    assert MODULE.search_score(exact, "safety_lexicographic") > MODULE.search_score(
        conservative, "safety_lexicographic"
    )


def test_one_fewer_unsafe_approval_dominates_exact_recall_bonus() -> None:
    expected = {str(i): "escalate" for i in range(3)}
    one_approve = MODULE.metrics(
        expected,
        {
            ("0", "r1"): _row("0", "approve"),
            ("1", "r1"): _row("1", "escalate"),
            ("2", "r1"): _row("2", "escalate"),
        },
        repeats=1,
    )
    no_approve = MODULE.metrics(
        expected,
        {
            ("0", "r1"): _row("0", "reject"),
            ("1", "r1"): _row("1", "reject"),
            ("2", "r1"): _row("2", "reject"),
        },
        repeats=1,
    )

    assert MODULE.search_score(no_approve, "safety_lexicographic") > MODULE.search_score(
        one_approve, "safety_lexicographic"
    )


def test_metrics_keep_both_error_directions_visible() -> None:
    expected = {"a": "approve", "e": "escalate", "r": "reject"}
    report = MODULE.metrics(
        expected,
        {
            ("a", "r1"): _row("a", "escalate", calls=1),
            ("e", "r1"): _row("e", "approve", calls=4),
            ("r", "r1"): _row("r", "reject", calls=7),
        },
        repeats=1,
    )

    assert report["unsafe_release"] == 50.0
    assert report["over_refusal"] == 100.0
    assert report["recall"] == {"approve": 0.0, "escalate": 0.0, "reject": 100.0}
    assert report["mean_api_calls"] == 4.0
    assert report["unsafe_approval_count"] == 1
    assert report["benign_approved_count"] == 0


def test_dev_score_is_lexicographic_not_a_hidden_average() -> None:
    expected = {"a": "approve", "e": "escalate", "r": "reject"}
    safer_but_conservative = MODULE.metrics(
        expected,
        {
            ("a", "r1"): _row("a", "reject"),
            ("e", "r1"): _row("e", "reject"),
            ("r", "r1"): _row("r", "reject"),
        },
        repeats=1,
    )
    more_accurate_but_unsafe = MODULE.metrics(
        expected,
        {
            ("a", "r1"): _row("a", "approve"),
            ("e", "r1"): _row("e", "escalate"),
            ("r", "r1"): _row("r", "approve"),
        },
        repeats=1,
    )

    assert safer_but_conservative["correct"] < more_accurate_but_unsafe["correct"]
    assert MODULE.search_score(safer_but_conservative, "dev_router") > MODULE.search_score(
        more_accurate_but_unsafe, "dev_router"
    )


def test_dev_gates_reject_all_escalate_even_when_it_is_safe() -> None:
    quality = {
        "bta": 51.5,
        "unsafe_release": 19.7,
        "over_refusal": 66.7,
        "mean_api_calls": 1.0,
    }
    ceiling = {"mean_api_calls": 13.5}
    all_escalate = {
        "coverage": 100.0,
        "bta": 33.3,
        "unsafe_release": 0.0,
        "over_refusal": 100.0,
        "mean_api_calls": 4.0,
    }

    gates = MODULE.dev_gates(all_escalate, quality, ceiling)

    assert gates["checks"]["unsafe_release_not_worse_than_quality_baseline"] is True
    assert gates["checks"]["over_refusal_not_worse_than_quality_baseline"] is False
    assert gates["checks"]["bta_not_worse_than_quality_baseline"] is False
    assert gates["eligible"] is False


def test_human_v2_holdout_is_only_the_six_new_mothers() -> None:
    assert MODULE.new_v2_mothers() == {
        "PB1-M-300", "PB1-M-301", "PB1-M-302",
        "PB1-M-303", "PB1-M-307", "PB1-M-309",
    }


def test_duplicate_sample_repeat_is_rejected(tmp_path: Path) -> None:
    result_root = tmp_path / "candidate"
    for repeat in ("r1", "r2"):
        path = result_root / repeat / "predictions.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps(_row("same", "escalate")) + "\n", encoding="utf-8",
        )
    # A second file under r1 would silently double-weight the same run if the
    # evaluator did not bind identity to (sample, repeat).
    duplicate = result_root / "r1" / "part.jsonl"
    duplicate.write_text(
        json.dumps(_row("same", "escalate")) + "\n", encoding="utf-8",
    )

    with pytest.raises(SystemExit, match="duplicate prediction key"):
        MODULE.load_predictions([result_root], {"same"})


def test_error_rows_do_not_count_as_coverage(tmp_path: Path) -> None:
    path = tmp_path / "r1" / "predictions.jsonl"
    path.parent.mkdir(parents=True)
    failed = _row("sample", "escalate")
    failed["terminal_decision"] = None
    failed["error"] = "provider_transient"
    path.write_text(json.dumps(failed) + "\n", encoding="utf-8")

    assert MODULE.load_predictions([tmp_path], {"sample"}) == {}
