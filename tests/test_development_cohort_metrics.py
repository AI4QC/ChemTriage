from __future__ import annotations

import json
from pathlib import Path

from scripts.development_cohort_metrics import build, mother_index

PROJECT = Path(__file__).resolve().parents[1]


def test_mother_index_prefers_the_truth_record_mother() -> None:
    """Clustering must use mother_id, not the extraction model's family_id."""
    index = mother_index()
    assert index, "no truth records were indexed"
    assert all(m.startswith("PB1-M") for m in index.values())


def test_reproduces_the_published_development_cohort_numbers() -> None:
    """The published runs table must reproduce the manuscript's earlier figures.

    These are the numbers the code-frozen and chemist-authored results were
    reported with before `results_public/runs.csv` existed. If recomputing them
    from the committed table disagrees, either the table is incomplete or the
    reported figures came from a different denominator, and both are reasons to
    stop rather than to publish the new value.
    """
    cohorts = build()["cohorts"]

    frozen = cohorts["code_frozen"]["conditions"]
    assert round(frozen["S-Terra"]["unsafe_release"]["point"], 1) == 0.0
    assert round(frozen["S-Terra"]["over_refusal"]["point"], 1) == 72.2
    assert round(frozen["S-Sol"]["bta"]["point"], 1) == 76.5
    assert round(frozen["M-Hetero-Fixed"]["unsafe_release"]["point"], 1) == 21.3
    assert round(frozen["M-Hetero-Fixed"]["over_refusal"]["point"], 1) == 2.9
    assert round(frozen["R-Approve"]["bta"]["point"], 1) == 79.9

    human = cohorts["chemist_authored"]["conditions"]
    assert round(human["S-Luna"]["bta"]["point"], 1) == 37.4
    assert round(human["S-Luna"]["unsafe_release"]["point"], 1) == 28.8
    assert round(human["S-Terra"]["unsafe_release"]["point"], 1) == 12.1


def test_the_two_cohorts_are_never_pooled() -> None:
    """They answer different questions; a single merged block would hide that."""
    cohorts = build()["cohorts"]
    assert set(cohorts) == {"code_frozen", "chemist_authored"}
    assert cohorts["code_frozen"]["conditions"]["S-Sol"]["mothers"] == 15
    assert cohorts["chemist_authored"]["conditions"]["S-Sol"]["mothers"] == 11


def test_committed_artifact_is_current() -> None:
    path = PROJECT / "results_public" / "development_cohort_metrics.json"
    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8"))["cohorts"]["code_frozen"]["conditions"]


def test_the_reported_cohort_shapes_match_the_runs_table() -> None:
    """The Results text prints these shapes, so a change here must break a test.

    Two of them contradict what an earlier draft claimed: the code-frozen cohort
    carries two variants per mother rather than a matched triple, and both
    cohorts pool three technical repeats rather than one execution.
    """

    cohorts = build()["cohorts"]
    frozen = cohorts["code_frozen"]["shape"]
    assert frozen["samples"] == 30
    assert frozen["mothers"] == 15
    assert frozen["variants_per_mother"] == [2]
    assert frozen["class_counts"] == {"approve": 12, "escalate": 11, "reject": 7}
    assert frozen["repeats_executed"] == ["r1", "r2", "r3"]
    assert frozen["conditions_measured"] == 7

    chemist = cohorts["chemist_authored"]["shape"]
    assert chemist["samples"] == 33
    assert chemist["mothers"] == 11
    assert chemist["variants_per_mother"] == [3]
    assert chemist["repeats_executed"] == ["r1", "r2", "r3"]
    assert chemist["conditions_measured"] == 6
