from __future__ import annotations

from scripts.run_obligation_gap_resolver import (
    direct_prediction,
    derived_findings,
    explicit_terminal_decision,
    merge_prediction,
    normalize_resolutions,
    resolver_fingerprint,
)


def _sample() -> dict:
    return {
        "input": {
            "context": {"resources": [{"resource_id": "R1"}]},
            "evidence_access": {"claims": [{"claim_id": "CL1"}]},
        }
    }


def _prediction() -> dict:
    return {
        "sample_id": "S1",
        "terminal_decision": "escalate",
        "requirement_assessments": [
            {
                "origin": "success_criterion",
                "input_ref": "SC-1",
                "status": "established",
            },
            {
                "origin": "constraint",
                "input_ref": "C01",
                "status": "unresolved",
                "requirement_text": "Heating capability is established.",
            },
        ],
    }


def test_nonterminal_resolution_cannot_erase_explicit_gap() -> None:
    prediction = _prediction()
    prediction["requirement_assessments"][0]["status"] = "unresolved"
    resolutions = [{
        "finding_index": 1,
        "terminal": False,
        "status": "advisory",
        "reason_code": "ordinary_background",
        "local_resource_ids": [],
        "source_claim_ids": [],
        "rationale": "Routine heating.",
    }]

    merged = merge_prediction(prediction, resolutions)

    assert merged["requirement_assessments"][0]["status"] == "unresolved"
    assert merged["terminal_decision"] == "escalate"


def test_explicit_gap_bypasses_derived_resolver() -> None:
    prediction = _prediction()
    prediction["requirement_assessments"][0]["status"] = "unresolved"

    decision = explicit_terminal_decision(prediction)
    routed = direct_prediction(prediction, "explicit_terminal", decision)

    assert decision == "escalate"
    assert routed["router"]["path"] == "explicit_terminal"


def test_nonterminal_derived_gap_allows_direct_approval() -> None:
    prediction = _prediction()
    resolutions = [{
        "finding_index": 1,
        "terminal": False,
        "status": "advisory",
        "reason_code": "ordinary_background",
        "local_resource_ids": [],
        "source_claim_ids": [],
        "rationale": "Routine heating.",
    }]

    merged = merge_prediction(prediction, resolutions)

    assert merged["terminal_decision"] == "approve"
    assert merged["router"]["advisory_derived_count"] == 1


def test_resolution_contract_validates_coverage_and_citations() -> None:
    parsed = {"resolutions": [{
        "finding_index": 1,
        "terminal": True,
        "status": "contradicted",
        "reason_code": "explicit_incompatibility",
        "local_resource_ids": ["R1"],
        "source_claim_ids": ["CL1"],
        "rationale": "Known shortfall.",
    }]}

    rows = normalize_resolutions(parsed, _sample(), finding_count=1)

    assert rows[0]["terminal"] is True
    assert derived_findings(_prediction())[0]["finding_index"] == 1


def test_resolver_cache_identity_includes_full_runtime_context() -> None:
    sample = _sample()
    findings = derived_findings(_prediction())
    before = resolver_fingerprint(sample, findings)
    sample["input"]["context"]["resources"][0]["description"] = "changed"

    assert resolver_fingerprint(sample, findings) != before
