from __future__ import annotations

from scripts.meor_stability_audit import summarize_sample


def _raw(path: str, screen: str, verifier: str, final: str) -> dict:
    return {
        "sample_id": "S1",
        "screen": {"prediction": {
            "terminal_decision": screen,
            "requirement_assessments": [{
                "origin": "constraint", "input_ref": "C01", "status": screen,
            }],
        }},
        "verifier": {"prediction": {
            "terminal_decision": verifier,
            "requirement_assessments": [{
                "origin": "constraint", "input_ref": "C01", "status": verifier,
            }],
        }},
        "prediction": {
            "terminal_decision": final,
            "router": {"path": path},
            "run_metrics": {"api_calls": 2},
        },
    }


def test_stability_audit_separates_path_variance_from_final_variance() -> None:
    report = summarize_sample([
        ("r1", _raw("cheap_approve_verified", "established", "unresolved", "escalate")),
        ("r2", _raw("cheap_derived_gap_verified", "unresolved", "unresolved", "escalate")),
    ])

    assert report["final_stable"] is True
    assert report["path_stable"] is False
    assert report["final_decisions"] == {"escalate": 2}
    assert report["obligations"]["screen"]["constraint:C01"]["stable"] is False
    assert report["obligations"]["verifier"]["constraint:C01"]["stable"] is True
