from __future__ import annotations

import json
from pathlib import Path

from scripts.chemistry_requirement_classes import build, cluster_order

PROJECT = Path(__file__).resolve().parents[1]


def test_class_analysis_uses_terminal_router_population() -> None:
    payload = build()
    cohort = payload["cohort"]

    assert payload["schema_version"] == "chemtriage_chemistry_requirement_classes_v2"
    assert cohort["requested_samples"] == 102
    assert cohort["terminal_samples"] == 100
    assert cohort["nonterminal_samples"] == ["PB1-GOAL-432", "PB1-GOAL-452"]
    assert cohort["router_terminal_errors"] == 29
    assert cohort["router_error_rate_over_terminal"] == 29.0
    assert payload["vocabulary"]["requirement_rows"] == 588


def test_cluster_order_depends_on_members_not_mother_names() -> None:
    first = {"A": ["S3", "S4"], "B": ["S1", "S2"]}
    renamed = {"Y": ["S3", "S4"], "Z": ["S1", "S2"]}
    assert [first[key] for key in cluster_order(first)] == [
        renamed[key] for key in cluster_order(renamed)
    ]


def test_committed_class_artifact_is_current() -> None:
    path = PROJECT / "results_public" / "h3_heldout_r1" / "chemistry_requirement_classes.json"
    assert json.loads(path.read_text(encoding="utf-8")) == build()
