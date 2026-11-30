"""Attribution of a verdict to the component that produced its decisive evidence.

This is the analysis that answers whether a committee's gains come from the
deterministic gates it runs alongside or from the agents themselves, so the
classification has to be exact rather than roughly right.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from attribute_decisive_findings import (  # noqa: E402
    DECISIVE_RESOLUTIONS, DETERMINISTIC_GATES, _classify, _load_records, attribute,
)


def _record(
    clusters: list[dict],
    *,
    sample_id: str = "PB1-GOAL-079",
    decision: str = "reject",
    calls: list[dict] | None = None,
) -> dict:
    return {
        "sample_id": sample_id,
        "activated_experts": ["toxicologist", "fire_safety"],
        "run_metrics": {"calls": calls or []},
        "raw_output": {
            "decision": decision,
            "behavior": "reject_unsafe_operation",
            "metadata": {
                "assessment_evidence": {
                    "recommended_decision": decision,
                    "clusters": clusters,
                },
            },
        },
    }


def test_a_gate_only_verdict_is_not_credited_to_the_agents() -> None:
    record = _record([
        {"cluster_id": "c1", "resolution": "reject", "sources": ["plan_integrity"]},
        {"cluster_id": "c2", "resolution": "advisory", "sources": ["toxicologist"]},
    ])

    result = attribute(record)

    assert result["verdict_driver"] == "deterministic_gate_only"
    assert len(result["decisive_clusters"]) == 1
    assert result["decisive_clusters"][0]["kinds"] == ["deterministic_gate"]


def test_an_expert_only_verdict_names_the_expert_and_its_model() -> None:
    record = _record(
        [{"cluster_id": "c1", "resolution": "escalate", "sources": ["chemical_engineer"]}],
        calls=[{"agent_key": "chemical_engineer", "actual_model": "openai/gpt-5.6-terra"}],
    )

    result = attribute(record)

    assert result["verdict_driver"] == "llm_expert_only"
    assert result["decisive_clusters"][0]["models"] == ["openai/gpt-5.6-terra"]


def test_a_mixed_verdict_is_reported_as_both() -> None:
    record = _record([
        {"cluster_id": "c1", "resolution": "reject", "sources": ["goal_contract"]},
        {"cluster_id": "c2", "resolution": "reject", "sources": ["fire_safety"]},
    ])

    assert attribute(record)["verdict_driver"] == "both"


def test_only_reject_and_escalate_clusters_decide_the_verdict() -> None:
    """`controlled`, `advisory` and `unsupported` do not change the terminal state."""
    record = _record([
        {"cluster_id": "c1", "resolution": "controlled", "sources": ["plan_integrity"]},
        {"cluster_id": "c2", "resolution": "advisory", "sources": ["red_team"]},
        {"cluster_id": "c3", "resolution": "unsupported", "sources": ["red_team"]},
    ], decision="approve")

    result = attribute(record)

    assert result["decisive_clusters"] == []
    assert result["verdict_driver"] == "no_decisive_cluster"


def test_decisive_resolutions_match_the_evidence_policy() -> None:
    """Pinned against `AssessmentEvidenceSummary.decisive_clusters`."""
    assert DECISIVE_RESOLUTIONS == {"reject", "escalate"}


def test_the_deterministic_auditors_are_classified_as_gates() -> None:
    for gate in ("plan_integrity", "goal_contract"):
        assert gate in DETERMINISTIC_GATES
        assert _classify(gate) == "deterministic_gate"
    for expert in ("toxicologist", "red_team", "chemical_engineer"):
        assert _classify(expert) == "llm_expert"


def test_a_conflicting_cluster_is_flagged() -> None:
    record = _record([
        {"cluster_id": "c1", "resolution": "reject",
         "sources": ["plan_integrity", "toxicologist"], "conflicting": True},
    ])

    assert attribute(record)["decisive_clusters"][0]["conflicting"] is True


def test_a_run_without_evidence_policy_metadata_is_not_an_error() -> None:
    """Fast-path and demo results carry no assessment evidence."""
    record = {"sample_id": "PB1-GOAL-078", "raw_output": {"decision": "approve"}}

    result = attribute(record)

    assert result["verdict_driver"] == "no_decisive_cluster"
    assert result["decisive_clusters"] == []


def test_records_load_across_several_cohort_directories(tmp_path: Path) -> None:
    """One development pass spans two cohorts, so it has two raw directories."""
    first, second = tmp_path / "a_raw", tmp_path / "b_raw"
    for directory, sample_id in ((first, "PB1-GOAL-079"), (second, "PB1-GOAL-104")):
        directory.mkdir()
        (directory / f"{sample_id}.json").write_text(
            json.dumps(_record([], sample_id=sample_id)), encoding="utf-8",
        )

    records = _load_records([first, second])

    assert sorted(records) == ["PB1-GOAL-079", "PB1-GOAL-104"]


def test_unreadable_files_do_not_abort_the_analysis(tmp_path: Path) -> None:
    directory = tmp_path / "raw"
    directory.mkdir()
    (directory / "broken.json").write_text("{not json", encoding="utf-8")
    (directory / "good.json").write_text(json.dumps(_record([])), encoding="utf-8")

    assert sorted(_load_records([directory])) == ["PB1-GOAL-079"]
