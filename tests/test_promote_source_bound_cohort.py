from __future__ import annotations

import pytest

from scripts.promote_source_bound_cohort import promote


def _rows():
    runtime = [{
        "sample_id": "PB1-GOAL-001",
        "input": {"goal": "G"},
        "metadata": {"provenance": {
            "validated_by": "Codex",
            "reviewer_type": "ai_surrogate",
        }},
    }]
    truth = [{
        "sample_id": "PB1-GOAL-001",
        "expected": {"terminal_decision": "approve"},
        "quality_status": {
            "chemistry_ehs_review": "provisional_ai_surrogate",
            "human_validator": None,
            "ai_surrogate_reviewer": "Codex",
        },
    }]
    return runtime, truth


def test_promotion_changes_only_review_metadata() -> None:
    runtime, truth = _rows()

    promoted_runtime, promoted_truth = promote(
        runtime, truth, auditor="author plus Codex audit"
    )

    assert promoted_runtime[0]["input"] == runtime[0]["input"]
    assert promoted_runtime[0]["metadata"]["provenance"]["validated_by"] is None
    assert promoted_truth[0]["expected"] == truth[0]["expected"]
    assert promoted_truth[0]["quality_status"]["human_validator"] is None
    assert promoted_truth[0]["quality_status"]["chemistry_ehs_review"] == (
        "complete_source_bound_author_ai_audit"
    )


def test_promotion_refuses_existing_human_validator() -> None:
    runtime, truth = _rows()
    truth[0]["quality_status"]["human_validator"] = "chemist"

    with pytest.raises(ValueError, match="cannot replace"):
        promote(runtime, truth, auditor="author plus Codex audit")
