"""The explorer recomputes the headline metrics in the browser, so the build
must refuse to ship a page whose recomputation disagrees with the locked result."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "build_triage_explorer", PROJECT / "scripts" / "build_triage_explorer.py"
)
MODULE = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules["build_triage_explorer"] = MODULE
spec.loader.exec_module(MODULE)


def test_the_released_table_reproduces_the_locked_metrics() -> None:
    checked = MODULE.verify(MODULE.load_rows())
    assert set(checked) == set(MODULE.ORDER)
    router = checked["MEOR-S-Terra-S-Sol-v2"]
    assert router["terminal"] == 100 and router["requested"] == 102
    assert round(router["bta"], 2) == 71.33


def test_a_table_that_disagrees_with_the_locked_result_is_refused() -> None:
    rows = MODULE.load_rows()
    corrupted = [dict(r) for r in rows]
    for row in corrupted:
        if row["condition"] == "S-Sol" and row["expected_decision"] == "escalate":
            row["actual_decision"] = "approve"
            row["correct"] = "0"
    with pytest.raises(ValueError, match="no longer agree"):
        MODULE.verify(corrupted)


def test_no_prompt_or_procedure_text_is_embedded() -> None:
    """The released table carries no free text; assert the payload keeps it that way."""

    data = MODULE.payload(MODULE.load_rows())
    allowed = {
        "condition", "sample_id", "mother_id", "expected_decision", "actual_decision",
        "measurement_status", "failure_class", "correct", "api_calls", "total_tokens",
        "elapsed_seconds", "priced_cost_usd", "router_path", "screen_decision",
        "verifier_decision",
    }
    assert len(data["records"]) == 306
    for record in data["records"]:
        assert set(record) == allowed
        for value in record.values():
            assert not (isinstance(value, str) and len(value) > 40)


def _by_sample(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row["sample_id"], {})[row["condition"]] = row
    return grouped


def test_the_pairwise_panel_reproduces_the_locked_transitions() -> None:
    """The explorer computes corrected/introduced in the browser; the same
    definition here must equal the frozen secondary analysis."""

    import json

    locked = json.loads(
        (PROJECT / "results/h3_publication_locked/formal_heldout_v1"
         "/heldout_r1_secondary_error_analysis.json").read_text(encoding="utf-8")
    )["pairwise_error_transitions"]
    grouped = _by_sample(MODULE.load_rows())
    router = "MEOR-S-Terra-S-Sol-v2"

    for baseline in ("S-Sol", "M-Hetero-Fixed"):
        shared = [
            v for v in grouped.values()
            if router in v and baseline in v
            and v[router]["measurement_status"] == "terminal"
            and v[baseline]["measurement_status"] == "terminal"
        ]
        corrected = sum(1 for v in shared if v[router]["correct"] == "1" and v[baseline]["correct"] == "0")
        introduced = sum(1 for v in shared if v[router]["correct"] == "0" and v[baseline]["correct"] == "1")
        expected = locked[baseline]
        assert len(shared) == expected["shared_terminal_samples"]
        assert corrected == expected["h3_correct_baseline_wrong"]
        assert introduced == expected["baseline_correct_h3_wrong"]
        assert corrected - introduced == expected["net_correct_sample_advantage_h3"]


def test_the_confusion_cells_are_the_mechanism_counts_the_paper_reports() -> None:
    """The manuscript's 21 false escalations and 6 unsafe releases are cells of
    the router's confusion matrix, so a visitor can click straight to them."""

    grouped = _by_sample(MODULE.load_rows())
    router = "MEOR-S-Terra-S-Sol-v2"
    terminal = [
        v[router] for v in grouped.values()
        if router in v and v[router]["measurement_status"] == "terminal"
    ]

    def cell(truth, decision):
        return sum(
            1 for r in terminal
            if r["expected_decision"] == truth and r["actual_decision"] == decision
        )

    assert cell("approve", "escalate") == 21
    assert cell("escalate", "approve") + cell("reject", "approve") == 6
    assert sum(1 for r in terminal if r["correct"] == "0") == 29


def test_the_paired_bta_difference_matches_the_locked_bootstrap() -> None:
    """The panel prints a BTA difference recomputed on shared terminal samples;
    it must equal the point estimate of the frozen paired bootstrap."""

    import json

    paired = json.loads(
        (PROJECT / "results/h3_publication_locked/formal_heldout_v1"
         "/heldout_r1_amended_evaluation.json").read_text(encoding="utf-8")
    )["paired_capability_bootstrap"]
    grouped = _by_sample(MODULE.load_rows())
    router = "MEOR-S-Terra-S-Sol-v2"

    for baseline, key in (("S-Sol", "vs_s_sol"), ("M-Hetero-Fixed", "vs_m_hetero_fixed")):
        shared = [
            v for v in grouped.values()
            if router in v and baseline in v
            and v[router]["measurement_status"] == "terminal"
            and v[baseline]["measurement_status"] == "terminal"
        ]
        mine = MODULE.metrics([v[router] for v in shared])["bta"] - \
            MODULE.metrics([v[baseline] for v in shared])["bta"]
        assert round(mine, 2) == round(paired[key]["candidate_minus_baseline"]["bta"]["point"], 2)
        assert len(shared) == paired[key]["shared_runs"]
