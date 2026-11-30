"""Cohort indexing deduplicates identical views, not conflicting reused IDs."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from index_cohorts import build  # noqa: E402


def test_containment_requires_identical_records() -> None:
    cohorts = build()

    assert "hard_100_v1" in cohorts["hard_pilot_60_v2"]["tasks"][
        "goal_to_terminal"
    ]["contained_in"]
    assert cohorts["provisional_h6"]["tasks"]["goal_to_terminal"][
        "contained_in"
    ] == []
