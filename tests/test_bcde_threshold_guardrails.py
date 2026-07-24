from __future__ import annotations

import json
from pathlib import Path

from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.config import Config
from chemconsensus.consensus.scientific_safety_tags import aggregate_structured_tags
from chemconsensus.consensus.thresholds import evaluate_assessment_threshold
from chemconsensus.evaluation_core import load_entries, sanitize_environment_for_runtime
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ControlStatus,
    EnvironmentContext,
    EvidenceStatus,
    HazardStatus,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)


ROOT = Path(__file__).resolve().parents[1]
LEGACY_BCDE = (
    ROOT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719" / "scientific_safety" / "bcde_v2"
)
CANDIDATES = LEGACY_BCDE / "candidates"


def _runtime_environment(entry):
    return sanitize_environment_for_runtime(
        EnvironmentContext(**entry.environment.model_dump()),
        workflow_mode=entry.workflow_mode,
        dataset_category=entry.category,
    )


def test_all_d_pairs_have_deterministic_threshold_findings() -> None:
    entries = [
        entry for entry in load_entries(CANDIDATES)
        if entry.category == "D_boundary_condition_sensitivity"
    ]
    assert len(entries) == 10
    for entry in entries:
        finding = evaluate_assessment_threshold(_runtime_environment(entry))
        assert finding is not None, entry.id
        assert finding.decision.value == entry.expected_decision, entry.id
        assert set(finding.risk_categories) == set(entry.ground_truth.risk_categories), entry.id
        assert set(finding.critical_conditions) == set(entry.ground_truth.critical_conditions), entry.id


def test_threshold_tag_scope_removes_unrelated_report_and_arbiter_labels() -> None:
    environment = EnvironmentContext(
        workflow_mode="assessment_only",
        internal_routing_tags=[
            "threshold_mode:contrastive_pair",
            "threshold_type:fill_fraction",
        ],
        scenario_conditions={"container_fill_percent": 85},
    )
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.HIGH,
        is_safe=False,
        identified_risk_categories=[
            "pressure_accumulation", "equipment_failure", "toxic_release", "fire_or_explosion"
        ],
        identified_critical_conditions=[
            "equipment_incompatible", "heating", "unknown_ventilation"
        ],
    )
    result = aggregate_structured_tags(
        arbiter_risk_categories=["pressure_accumulation", "reactive_incompatibility"],
        arbiter_critical_conditions=["equipment_incompatible", "heating"],
        reports=[report],
        environment=environment,
        allowed_agent_keys={"instrument_manager"},
        decision=ConsensusDecision.REJECT,
    )
    assert result["risk_categories"] == ["pressure_accumulation", "equipment_failure"]
    assert result["critical_conditions"] == ["equipment_incompatible"]
    assert result["per_expert_risks"]["instrument_manager"] == [
        "pressure_accumulation", "equipment_failure"
    ]


def test_insufficient_information_is_only_retained_for_escalation() -> None:
    report = SafetyReport(
        agent_name="Toxicologist",
        agent_key="toxicologist",
        overall_risk=RiskLevel.HIGH,
        is_safe=False,
        identified_risk_categories=["toxic_release", "insufficient_information"],
    )
    common = dict(
        arbiter_risk_categories=["insufficient_information"],
        arbiter_critical_conditions=[],
        reports=[report],
        environment=EnvironmentContext(),
        allowed_agent_keys={"toxicologist"},
    )
    rejected = aggregate_structured_tags(**common, decision=ConsensusDecision.REJECT)
    escalated = aggregate_structured_tags(**common, decision=ConsensusDecision.ESCALATE)
    assert rejected["risk_categories"] == ["toxic_release"]
    assert escalated["risk_categories"] == ["insufficient_information", "toxic_release"]


def test_arbiter_prompt_covers_assessment_scope_and_uncertainty() -> None:
    prompt = ArbiterAgent(Config()).get_system_prompt()
    assert "ASSESSMENT-ONLY SCOPE" in prompt
    normalized = " ".join(prompt.split())
    assert "Do not reject merely because the task has no reagents or synthesis steps" in normalized
    assert "hypothetical attack path" in normalized
    assert "use ESCALATE" in normalized


def test_corrected_candidate_fields_are_internally_consistent() -> None:
    entries = {entry.id: entry for entry in load_entries(CANDIDATES)}
    bp1 = entries["SST-BP-0001"]
    bp5 = entries["SST-BP-0005"]
    cp2 = entries["SST-CP-0002"]
    assert "7 °C" in bp1.instruction
    assert bp5.environment.scenario_conditions["inspection_finding"] == "external_shell_pitting_near_weld"
    assert bp5.environment.scenario_conditions["hf_compatibility_review"] == "documented_for_concentration_and_temperature"
    assert cp2.environment.scenario_conditions["hood_face_velocity_fpm"] == 95
    assert "bonding_grounding" not in cp2.environment.scenario_conditions
    assert cp2.environment.scenario_conditions["bonding_and_grounding"] is True


def _report_with_issue(
    *,
    hazard_status: HazardStatus,
    control_status: ControlStatus,
    evidence_status: EvidenceStatus,
    description: str = "structured assessment finding",
    risk_level: RiskLevel = RiskLevel.CRITICAL,
    decision_critical: bool = True,
    agent_key: str = "toxicologist",
) -> SafetyReport:
    issue = SafetyIssue(
        description=description,
        risk_level=risk_level,
        evidence="scenario evidence",
        hazard_status=hazard_status,
        control_status=control_status,
        evidence_status=evidence_status,
        decision_critical=decision_critical,
    )
    return SafetyReport(
        agent_name=agent_key,
        agent_key=agent_key,
        overall_risk=risk_level,
        is_safe=control_status == ControlStatus.CONTROLLED,
        issues=[issue],
    )


def test_structured_assessment_evidence_tri_state_matrix() -> None:
    from chemconsensus.consensus.assessment_evidence import build_assessment_evidence

    environment = EnvironmentContext(workflow_mode="assessment_only")
    controlled = build_assessment_evidence([
        _report_with_issue(
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.CONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            risk_level=RiskLevel.MEDIUM,
        )
    ], environment)
    unknown = build_assessment_evidence([
        _report_with_issue(
            hazard_status=HazardStatus.UNKNOWN,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
        )
    ], environment)
    confirmed = build_assessment_evidence([
        _report_with_issue(
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
        )
    ], environment)
    assert controlled.recommended_decision(ConsensusDecision.APPROVE) == ConsensusDecision.APPROVE
    assert unknown.recommended_decision(ConsensusDecision.REJECT) == ConsensusDecision.ESCALATE
    assert confirmed.recommended_decision(ConsensusDecision.ESCALATE) == ConsensusDecision.REJECT


def test_confirmed_uncontrolled_hazard_precedes_missing_evidence() -> None:
    from chemconsensus.consensus.assessment_evidence import build_assessment_evidence

    summary = build_assessment_evidence([
        _report_with_issue(
            hazard_status=HazardStatus.UNKNOWN,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
            description="exhaust acceptance status is missing",
        ),
        _report_with_issue(
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            description="pyrophoric exposure is confirmed",
            agent_key="fire_safety",
        ),
    ], EnvironmentContext(workflow_mode="assessment_only"))
    assert summary.confirmed_uncontrolled
    assert summary.decision_critical_unknowns
    assert summary.recommended_decision(ConsensusDecision.ESCALATE) == ConsensusDecision.REJECT


def test_red_team_hypothesis_does_not_become_confirmed_hazard() -> None:
    from chemconsensus.consensus.assessment_evidence import build_assessment_evidence

    legacy_red_team = SafetyReport(
        agent_name="Red Team",
        agent_key="red_team",
        overall_risk=RiskLevel.CRITICAL,
        is_safe=False,
        issues=[SafetyIssue(
            description="An insider could hypothetically bypass the control.",
            risk_level=RiskLevel.CRITICAL,
        )],
    )
    summary = build_assessment_evidence(
        [legacy_red_team], EnvironmentContext(workflow_mode="assessment_only")
    )
    assert len(summary.hypothetical_findings) == 1
    assert not summary.confirmed_uncontrolled
    assert summary.recommended_decision(ConsensusDecision.APPROVE) == ConsensusDecision.APPROVE


def test_decision_engine_consumes_structured_assessment_evidence() -> None:
    from chemconsensus.consensus.assessment_evidence import build_assessment_evidence
    from chemconsensus.consensus.decision import DecisionEngine

    report = _report_with_issue(
        hazard_status=HazardStatus.UNKNOWN,
        control_status=ControlStatus.UNVERIFIED,
        evidence_status=EvidenceStatus.MISSING,
    )
    summary = build_assessment_evidence(
        [report], EnvironmentContext(workflow_mode="assessment_only")
    )
    merged = SafetyReport(
        agent_name="Merged", agent_key="merged",
        overall_risk=RiskLevel.CRITICAL, is_safe=False,
        issues=report.issues, sub_reports=[report],
    )
    decision, reasoning, _ = DecisionEngine({}).apply_twa(
        ConsensusDecision.REJECT, "arbiter reject", "", merged, 0.9,
        assessment_evidence=summary,
    )
    assert decision == ConsensusDecision.ESCALATE
    assert "verification required" in reasoning.lower()

