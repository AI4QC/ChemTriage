from __future__ import annotations

import json

import pytest

from scripts.combine_h3_provisional_cohorts import combine


def _write_round(tmp_path, mother: str, first: int):
    runtime_path = tmp_path / f"{mother}.runtime.jsonl"
    truth_path = tmp_path / f"{mother}.truth.jsonl"
    runtime = []
    truth = []
    for offset, decision in enumerate(("approve", "escalate", "reject")):
        sample_id = f"PB1-GOAL-{first + offset:03d}"
        runtime.append({
            "sample_id": sample_id,
            "mother_id": mother,
            "metadata": {"provenance": {"record_id": f"SRC-{mother}"}},
        })
        truth.append({
            "sample_id": sample_id,
            "mother_id": mother,
            "expected": {"terminal_decision": decision},
            "quality_status": {
                "chemistry_ehs_review": "provisional_ai_surrogate",
                "human_validator": None,
            },
        })
    runtime_path.write_text("".join(json.dumps(row) + "\n" for row in runtime))
    truth_path.write_text("".join(json.dumps(row) + "\n" for row in truth))
    return runtime_path, truth_path


def test_combine_preserves_mother_units_and_class_balance(tmp_path) -> None:
    first = _write_round(tmp_path, "M1", 10)
    second = _write_round(tmp_path, "M2", 20)

    runtime, truth, summary = combine(
        [first[0], second[0]], [first[1], second[1]], minimum_mothers=2
    )

    assert len(runtime) == len(truth) == 6
    assert summary["mother_count"] == 2
    assert summary["decision_counts"] == {
        "approve": 2, "escalate": 2, "reject": 2,
    }


def test_combine_rejects_pseudoreplicated_minimum(tmp_path) -> None:
    runtime, truth = _write_round(tmp_path, "M1", 10)

    with pytest.raises(ValueError, match="below 2"):
        combine([runtime], [truth], minimum_mothers=2)


def test_combine_accepts_source_bound_status_without_human_validator(tmp_path) -> None:
    runtime_path, truth_path = _write_round(tmp_path, "M1", 10)
    rows = [json.loads(line) for line in truth_path.read_text().splitlines()]
    for row in rows:
        row["quality_status"] = {
            "chemistry_ehs_review": "complete_source_bound_author_ai_audit",
            "human_validator": None,
            "source_audit_reviewer": "author plus Codex audit",
        }
    truth_path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    _, _, summary = combine(
        [runtime_path],
        [truth_path],
        minimum_mothers=1,
        required_review_status="complete_source_bound_author_ai_audit",
    )

    assert summary["review_status"] == "complete_source_bound_author_ai_audit"
