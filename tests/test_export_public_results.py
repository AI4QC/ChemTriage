"""Public result joins are cohort-bound, not sample-ID-only."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from export_public_results import load_families, load_truth  # noqa: E402


def test_truth_and_family_indexes_include_cohort_identity() -> None:
    truth = load_truth()
    families = load_families()

    assert ("goal", "human_v1", "PB1-GOAL-209") in truth
    assert ("goal", "provisional_h6", "PB1-GOAL-209") in truth
    assert ("goal", "provisional_h12", "PB1-GOAL-209") not in truth
    assert ("goal", "human_v1", "PB1-GOAL-209") in families
