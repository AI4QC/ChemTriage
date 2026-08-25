"""Dataset audit distinguishes redundant views from ambiguous sample IDs."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from audit_dataset import conflicting_duplicate_ids, review_sheet_in_sync  # noqa: E402


def test_exact_duplicate_views_are_allowed() -> None:
    row = {"sample_id": "PB1-GOAL-001", "task_type": "goal_to_terminal"}
    records = {
        ("goal_to_terminal", "PB1-GOAL-001"): [
            (Path("parent.jsonl"), row),
            (Path("unified.jsonl"), dict(row)),
        ],
    }

    assert conflicting_duplicate_ids(records) == []


def test_conflicting_duplicate_ids_are_rejected() -> None:
    records = {
        ("goal_to_terminal", "PB1-GOAL-001"): [
            (Path("old.jsonl"), {"sample_id": "PB1-GOAL-001", "value": "old"}),
            (Path("new.jsonl"), {"sample_id": "PB1-GOAL-001", "value": "new"}),
        ],
    }

    conflicts = conflicting_duplicate_ids(records)

    assert conflicts == [
        (("goal_to_terminal", "PB1-GOAL-001"), [Path("old.jsonl"), Path("new.jsonl")])
    ]


def test_review_sheet_sync_check_does_not_rewrite_human_answers() -> None:
    answers = SCRIPTS.parent / "data" / "human_candidates" / "answers_template.csv"
    before = answers.read_bytes()

    assert review_sheet_in_sync() is None

    assert answers.read_bytes() == before
