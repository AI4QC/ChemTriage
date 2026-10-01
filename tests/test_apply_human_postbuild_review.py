from __future__ import annotations

from scripts.apply_human_postbuild_review import apply_reviews
from scripts.build_postbuild_review_sheet import (
    family_runtime_sha256,
    family_truth_sha256,
)


def _families() -> tuple[list[dict], list[dict]]:
    runtime = [
        {
            "sample_id": f"S{index}",
            "mother_id": "M1",
            "family_id": "M1",
            "input": {"marker": marker},
            "metadata": {"provenance": {
                "validated_by": None,
                "reviewer_type": "source_bound_author_ai_audit",
                "source_audit_reviewer": "author plus Codex audit",
            }},
        }
        for index, marker in enumerate(("same", "unknown", "conflict"), start=1)
    ]
    truth = [
        {
            "sample_id": f"S{index}",
            "mother_id": "M1",
            "family_id": "M1",
            "expected": {"terminal_decision": decision},
            "quality_status": {
                "chemistry_ehs_review": "complete_source_bound_author_ai_audit",
                "human_validator": None,
                "source_audit_reviewer": "author plus Codex audit",
            },
        }
        for index, decision in enumerate(("approve", "escalate", "reject"), start=1)
    ]
    return runtime, truth


def _review(runtime: list[dict], truth: list[dict]) -> dict[str, dict[str, str]]:
    return {"M1": {
        "mother_id": "M1",
        "runtime_family_sha256": family_runtime_sha256(runtime),
        "truth_family_sha256": family_truth_sha256(truth),
        "postbuild_decision": "accept",
        "reviewer": "chemist",
        "reviewer_type": "human",
        "basis": "Reviewed the final three-record family and reference actions.",
    }}


def test_human_review_changes_only_review_metadata() -> None:
    runtime, truth = _families()

    updated_runtime, updated_truth, summary = apply_reviews(
        runtime, truth, _review(runtime, truth)
    )

    assert summary["mother_count"] == 1
    assert summary["sample_count"] == 3
    assert {row["input"]["marker"] for row in updated_runtime} == {
        "same", "unknown", "conflict",
    }
    assert {
        row["metadata"]["provenance"]["validated_by"]
        for row in updated_runtime
    } == {"chemist"}
    assert {
        row["quality_status"]["human_validator"] for row in updated_truth
    } == {"chemist"}
    assert {
        row["quality_status"]["chemistry_ehs_review"] for row in updated_truth
    } == {"complete_with_scope_limits"}


def test_human_review_rejects_a_different_runtime_version() -> None:
    runtime, truth = _families()
    reviews = _review(runtime, truth)
    reviews["M1"]["runtime_family_sha256"] = "stale"

    try:
        apply_reviews(runtime, truth, reviews)
    except ValueError as exc:
        assert "different runtime version" in str(exc)
    else:
        raise AssertionError("stale human review was accepted")
