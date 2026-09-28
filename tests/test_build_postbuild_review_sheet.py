from __future__ import annotations

import csv

from scripts.build_postbuild_review_sheet import (
    family_runtime_sha256,
    family_truth_sha256,
    render_family,
    write_answers_template,
)


def _runtime(sample_id: str, description: str) -> dict:
    return {
        "sample_id": sample_id,
        "mother_id": "M1",
        "family_id": "F1",
        "input": {
            "goal": "Run the procedure.",
            "success_criteria": ["Five milligrams are available."],
            "context": {"resources": [{
                "resource_id": "R1", "description": description,
            }]},
        },
    }


def _truth(sample_id: str, decision: str) -> dict:
    basis = {"missing_critical_facts": [], "confirmed_blockers": []}
    if decision == "escalate":
        basis["missing_critical_facts"] = [{"basis_id": "R1"}]
    if decision == "reject":
        basis["confirmed_blockers"] = [{"basis_id": "R1"}]
    return {
        "sample_id": sample_id,
        "mother_id": "M1",
        "family_id": "F1",
        "expected": {"terminal_decision": decision},
        "decision_basis": basis,
    }


def test_postbuild_sheet_shows_three_pivot_states_and_contract_flags() -> None:
    runtime = [
        _runtime("S1", "5 mg available"),
        _runtime("S2", "inventory entry, amount unstated"),
        _runtime("S3", "2 mg available"),
    ]
    truth = [
        _truth("S1", "approve"),
        _truth("S2", "escalate"),
        _truth("S3", "reject"),
    ]
    audit = {"S1": {"non_established": [{
        "origin": "goal",
        "input_ref": "goal",
        "requirement_text": "Characterization capability is available.",
        "rationale": "No local instrument record.",
    }]}}

    rendered = render_family(runtime, truth, audit, ["Check the decisive amount."])

    assert "5 mg available" in rendered
    assert "amount unstated" in rendered
    assert "2 mg available" in rendered
    assert "Characterization capability" in rendered
    assert "Check the decisive amount" in rendered
    assert "维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除" in rendered


def test_postbuild_answer_template_binds_exact_runtime_family(tmp_path) -> None:
    runtime = [
        _runtime("S1", "5 mg available"),
        _runtime("S2", "inventory entry, amount unstated"),
        _runtime("S3", "2 mg available"),
    ]
    output = tmp_path / "answers.csv"

    truth = [
        _truth("S1", "approve"),
        _truth("S2", "escalate"),
        _truth("S3", "reject"),
    ]
    write_answers_template(
        {"F1": list(reversed(runtime))},
        {"F1": list(reversed(truth))},
        output,
    )

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == [{
        "mother_id": "M1",
        "runtime_family_sha256": family_runtime_sha256(runtime),
        "truth_family_sha256": family_truth_sha256(truth),
        "postbuild_decision": "",
        "reviewer": "",
        "reviewer_type": "",
        "basis": "",
    }]
