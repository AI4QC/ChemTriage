"""Public result joins are cohort-bound, not sample-ID-only."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from export_public_results import (  # noqa: E402
    load_families,
    load_truth,
    public_router_metadata,
)


def test_truth_and_family_indexes_include_cohort_identity() -> None:
    truth = load_truth()
    families = load_families()

    assert ("goal", "human_v1", "PB1-GOAL-209") in truth
    assert ("goal", "provisional_h6", "PB1-GOAL-209") in truth
    assert ("goal", "provisional_h12", "PB1-GOAL-209") not in truth
    assert ("goal", "human_v1", "PB1-GOAL-209") in families


def test_meor_public_metadata_excludes_obligation_and_raw_text() -> None:
    metadata = public_router_metadata({
        "router": {
            "path": "cheap_approve_verified",
            "screen_decision": "approve",
            "verifier_decision": "escalate",
            "secret_reasoning": "do not export",
        },
        "runtime_fingerprint": "runtime123",
        "condition": {"name": "MEOR-v2"},
        "requirement_assessments": [{"rationale": "do not export"}],
        "raw_response": "do not export",
        "run_metrics": {"by_model": {
            "openai/gpt-5.6-terra": {
                "api_calls": 1, "prompt_tokens": 10, "completion_tokens": 2,
            }
        }},
    })

    rendered = str(metadata)
    assert metadata["router_path"] == "cheap_approve_verified"
    assert metadata["runtime_fingerprint"] == "runtime123"
    assert "secret_reasoning" not in rendered
    assert "do not export" not in rendered
