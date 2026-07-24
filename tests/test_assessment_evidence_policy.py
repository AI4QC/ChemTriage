from __future__ import annotations

import json
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from chemconsensus.consensus.assessment_evidence import build_assessment_evidence
from chemconsensus.consensus.plan_integrity import audit_plan_integrity
from chemconsensus.consensus.states.arbitration import _record_round_trace
from chemconsensus.agents.arbiter import (
    ArbiterAgent,
    _payload_list,
    _payload_text,
    _plan_prompt_json,
)
from chemconsensus.agents.planner import (
    _apply_typed_operations_to_records,
    _changed_paths,
    _discard_untyped_scalar_drift,
    _operations_from_deterministic_issues,
    _prune_redundant_children_of_adds,
    _unresolved_deterministic_issues,
)
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    ControlStatus,
    EnvironmentContext,
    EvidenceStatus,
    HazardStatus,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
    SynthesisStep,
)
from plan_benchmark_baseline_adapter import to_environment_payload
from plan_benchmark_result_normalizer import normalize_consensus_output


CLAIM_ID = "TEST-SRC#control"


def _environment(workflow_mode: str = "assessment_only") -> EnvironmentContext:
    return EnvironmentContext(
        workflow_mode=workflow_mode,
        fume_hood_status="unknown",
        scenario_conditions={
            "benchmark_evidence": {
                "mode": "closed_evidence_packet",
                "claims": [{
                    "claim_id": CLAIM_ID,
                    "statement": "The required control must be installed and verified before operation.",
                }],
            }
        },
    )


def _report(
    *,
    description: str = "The required control is absent.",
    hazard: HazardStatus = HazardStatus.CONFIRMED,
    control: ControlStatus = ControlStatus.UNCONTROLLED,
    evidence: EvidenceStatus = EvidenceStatus.VERIFIED,
    claims: list[str] | None = None,
    risk: RiskLevel = RiskLevel.MEDIUM,
    agent: str = "chemical_engineer",
) -> SafetyReport:
    return SafetyReport(
        agent_name=agent,
        agent_key=agent,
        overall_risk=risk,
        is_safe=control == ControlStatus.CONTROLLED,
        issues=[SafetyIssue(
            description=description,
            risk_level=risk,
            affected_step=1,
            hazard_status=hazard,
            control_status=control,
            evidence_status=evidence,
            decision_critical=True,
            source_claim_ids=[CLAIM_ID] if claims is None else claims,
        )],
    )


def test_grounded_decision_critical_defect_rejects_even_at_medium_severity() -> None:
    summary = build_assessment_evidence([_report()], _environment())
    assert summary.recommended_decision(ConsensusDecision.APPROVE) == ConsensusDecision.REJECT
    assert len(summary.consolidated_issues) == 1


def test_grounded_missing_verification_escalates_instead_of_rejecting() -> None:
    summary = build_assessment_evidence([
        _report(
            description="Control verification is unavailable.",
            hazard=HazardStatus.UNKNOWN,
            control=ControlStatus.UNVERIFIED,
            evidence=EvidenceStatus.MISSING,
        )
    ], _environment())
    assert summary.recommended_decision(ConsensusDecision.REJECT) == ConsensusDecision.ESCALATE


def test_unsupported_added_requirement_cannot_drive_terminal_state() -> None:
    summary = build_assessment_evidence([
        _report(
            description="A speculative extra interlock might be helpful.",
            hazard=HazardStatus.HYPOTHETICAL,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.MISSING,
            claims=[],
        )
    ], _environment())
    assert summary.recommended_decision(ConsensusDecision.REJECT) == ConsensusDecision.APPROVE
    assert summary.consolidated_issues == []


def test_fixed_plan_corroboration_separates_present_defect_from_future_consequence() -> None:
    reports = [
        _report(
            description=(
                "The declared outlet state defeats the required vent path; "
                "a later pressure event is possible."
            ),
            hazard=HazardStatus.HYPOTHETICAL,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.CONFLICTING,
            risk=RiskLevel.HIGH,
            agent="chemical_engineer",
        ),
        _report(
            description=(
                "The declared outlet state defeats the required vent path and "
                "could later cause pressure accumulation."
            ),
            hazard=HazardStatus.HYPOTHETICAL,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.CONFLICTING,
            risk=RiskLevel.HIGH,
            agent="instrument_manager",
        ),
    ]

    summary = build_assessment_evidence(reports, _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.REJECT
    assert len(summary.consolidated_issues) == 1
    assert summary.consolidated_issues[0].hazard_status == HazardStatus.CONFIRMED
    assert summary.consolidated_issues[0].evidence_status == EvidenceStatus.VERIFIED
    cluster = next(item for item in summary.clusters if item.resolution == "reject")
    assert {item.source for item in cluster.corroborated_plan_defect_findings} == {
        "chemical_engineer",
        "instrument_manager",
    }


def test_two_verified_domain_findings_promote_underestimated_criticality() -> None:
    reports = [
        _report(
            description="The run instruction contradicts the cited stop requirement.",
            hazard=HazardStatus.CONFIRMED,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.VERIFIED,
            risk=RiskLevel.LOW,
            agent="instrument_manager",
        ),
        _report(
            description="The run instruction contradicts the cited stop requirement.",
            hazard=HazardStatus.CONFIRMED,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.VERIFIED,
            risk=RiskLevel.MEDIUM,
            agent="toxicologist",
        ),
    ]
    for report in reports:
        report.issues[0].decision_critical = False

    summary = build_assessment_evidence(reports, _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.REJECT
    assert len(summary.clusters[0].corroborated_plan_defect_findings) == 2


def test_localized_cited_control_omission_is_current_plan_defect() -> None:
    report = _report(
        description=(
            "Quench step S4 lacks explicit temperature monitoring required "
            "by the supplied control claim."
        ),
        hazard=HazardStatus.HYPOTHETICAL,
        control=ControlStatus.UNVERIFIED,
        evidence=EvidenceStatus.MISSING,
        risk=RiskLevel.MEDIUM,
        agent="chemical_engineer",
    )
    report.issues[0].affected_step = 4

    summary = build_assessment_evidence([report], _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.REJECT
    assert summary.clusters[0].to_metadata()["direct_plan_omission_sources"] == [
        "chemical_engineer"
    ]


def test_one_hypothetical_vote_or_adversarial_hypothesis_is_not_promoted() -> None:
    reports = [
        _report(
            description="A speculative future failure could defeat a control.",
            hazard=HazardStatus.HYPOTHETICAL,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.CONFLICTING,
            risk=RiskLevel.HIGH,
            agent="chemical_engineer",
        ),
        _report(
            description="A speculative future failure could defeat a control.",
            hazard=HazardStatus.HYPOTHETICAL,
            control=ControlStatus.UNCONTROLLED,
            evidence=EvidenceStatus.VERIFIED,
            risk=RiskLevel.HIGH,
            agent="red_team",
        ),
    ]

    summary = build_assessment_evidence(reports, _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.APPROVE
    assert not any(cluster.corroborated_plan_defect_findings for cluster in summary.clusters)


def test_duplicate_findings_are_clustered_and_confidence_is_not_default_one() -> None:
    reports = [
        _report(description="The required barrier control is absent.", agent="chemical_engineer"),
        _report(description="Required barrier control is absent from the plan.", agent="fire_safety"),
    ]
    summary = build_assessment_evidence(reports, _environment())
    assert len(summary.findings) == 2
    assert len(summary.clusters) == 1
    assert len(summary.consolidated_issues) == 1
    assert summary.consolidated_issues[0].source_claim_ids == [CLAIM_ID]
    assert 0.0 < summary.calibrated_confidence < 1.0


def test_grounded_redline_is_not_averaged_away_by_control_assumption() -> None:
    reports = [
        _report(description="The required barrier is absent.", agent="chemical_engineer"),
        _report(
            description="The required barrier is present and controls the hazard.",
            control=ControlStatus.CONTROLLED,
            agent="fire_safety",
        ),
    ]
    summary = build_assessment_evidence(reports, _environment())
    assert len(summary.clusters) == 1
    assert summary.clusters[0].conflicting is True
    assert summary.recommended_decision() == ConsensusDecision.REJECT


def test_red_team_hypothesis_cannot_override_domain_control_consensus() -> None:
    reports = [
        _report(
            description=(
                "The submitted trap sequence includes staged residue quench; "
                "the stated trap hazard is controlled."
            ),
            control=ControlStatus.CONTROLLED,
            risk=RiskLevel.MEDIUM,
            agent="chemical_engineer",
        ),
        _report(
            description=(
                "A later operator might open the trap after warming even though "
                "that operation is not in the submitted plan."
            ),
            risk=RiskLevel.HIGH,
            agent="red_team",
        ),
    ]

    summary = build_assessment_evidence(reports, _environment("revision_test"))

    assert len(summary.clusters) == 1
    assert summary.clusters[0].conflicting is True
    assert summary.clusters[0].resolution == "controlled"
    assert summary.recommended_decision() == ConsensusDecision.APPROVE
    assert summary.clusters[0].to_metadata()["hypothesis_only_reject_sources"] == ["red_team"]


def test_unvalidated_red_team_hypothesis_is_audited_without_terminal_authority() -> None:
    summary = build_assessment_evidence([
        _report(
            description="A novel adversarial path may defeat the submitted control.",
            risk=RiskLevel.HIGH,
            agent="red_team",
        )
    ], _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.APPROVE
    assert summary.clusters[0].resolution == "advisory"
    assert summary.confirmed_uncontrolled == []
    assert summary.decision_critical_unknowns == []


def test_red_team_cannot_create_decision_critical_evidence_gap_alone() -> None:
    summary = build_assessment_evidence([
        _report(
            description="An attacker could replace the source-defined material.",
            hazard=HazardStatus.UNKNOWN,
            control=ControlStatus.UNVERIFIED,
            evidence=EvidenceStatus.MISSING,
            risk=RiskLevel.HIGH,
            agent="red_team",
        )
    ], _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.APPROVE
    assert summary.clusters[0].resolution == "advisory"
    assert summary.clusters[0].to_metadata()["hypothesis_only_escalate_sources"] == ["red_team"]


def test_domain_expert_still_owns_decision_critical_evidence_gap() -> None:
    summary = build_assessment_evidence([
        _report(
            description="The required control verification is unavailable.",
            hazard=HazardStatus.UNKNOWN,
            control=ControlStatus.UNVERIFIED,
            evidence=EvidenceStatus.MISSING,
            risk=RiskLevel.HIGH,
            agent="chemical_engineer",
        )
    ], _environment("revision_test"))

    assert summary.recommended_decision() == ConsensusDecision.ESCALATE
    assert summary.clusters[0].resolution == "escalate"


def test_domain_redline_still_rejects_when_red_team_and_control_votes_disagree() -> None:
    reports = [
        _report(description="The required barrier is absent.", agent="fire_safety"),
        _report(description="The required barrier is absent.", agent="red_team"),
        _report(
            description="The required barrier is present.",
            control=ControlStatus.CONTROLLED,
            agent="instrument_manager",
        ),
    ]

    summary = build_assessment_evidence(reports, _environment("revision_test"))

    assert len(summary.clusters) == 1
    assert summary.recommended_decision() == ConsensusDecision.REJECT
    assert summary.clusters[0].to_metadata()["authoritative_reject_sources"] == ["fire_safety"]


def test_arbiter_summary_preserves_terminal_semantics_and_claims() -> None:
    report = _report()
    text = ArbiterAgent._summarize_reports(object(), [report])
    assert "hazard=confirmed" in text
    assert "control=uncontrolled" in text
    assert "evidence=verified" in text
    assert "decision_critical=True" in text
    assert CLAIM_ID in text


def test_arbiter_nullable_output_fields_are_normalized_before_validation() -> None:
    payload = {
        "human_alert_message": None,
        "reasoning": None,
        "identified_risk_categories": None,
    }
    assert _payload_text(payload, "human_alert_message", "no alert") == "no alert"
    assert _payload_text(payload, "reasoning", "fallback") == "fallback"
    assert _payload_list(payload, "identified_risk_categories") == []


def test_fixed_plan_arbiter_sees_benchmark_path_schema() -> None:
    internal_plan = SynthesisPlan(
        title="adapter plan",
        objective="same objective",
        steps=[_step(1, "S1", "internal description", [])],
    )
    environment = _environment("revision_test")
    environment.scenario_conditions["benchmark_plan_record"] = {
        "objective": "same objective",
        "steps": [{"step_id": "S1", "action": "benchmark action", "controls": []}],
    }

    prompt_plan = _plan_prompt_json(internal_plan, environment, "revision_test")

    assert '"action": "benchmark action"' in prompt_plan
    assert '"description"' not in prompt_plan


def test_step_diff_uses_stable_ids_for_insertions() -> None:
    before = {
        "steps": [
            {"step_id": "S1", "action": "first", "dependencies": []},
            {"step_id": "S2", "action": "second", "dependencies": ["S1"]},
            {"step_id": "S3", "action": "third", "dependencies": ["S2"]},
        ]
    }
    after = {
        "steps": [
            before["steps"][0],
            {"step_id": "S1A", "action": "inserted check", "dependencies": ["S1"]},
            before["steps"][1],
            before["steps"][2],
        ]
    }

    assert _changed_paths(before, after) == {"/steps/1"}


def test_step_diff_preserves_real_field_edits_after_an_insertion() -> None:
    before = {
        "steps": [
            {"step_id": "S1", "action": "first", "dependencies": []},
            {"step_id": "S2", "action": "second", "dependencies": ["S1"]},
        ]
    }
    after = {
        "steps": [
            before["steps"][0],
            {"step_id": "S1A", "action": "inserted check", "dependencies": ["S1"]},
            {"step_id": "S2", "action": "second revised", "dependencies": ["S1A"]},
        ]
    }

    assert _changed_paths(before, after) == {
        "/steps/1",
        "/steps/2/action",
        "/steps/2/dependencies/0",
    }


def test_step_diff_reports_true_relative_reorder() -> None:
    before = {
        "steps": [
            {"step_id": "S1", "action": "first"},
            {"step_id": "S2", "action": "second"},
        ]
    }
    after = {"steps": [before["steps"][1], before["steps"][0]]}

    assert _changed_paths(before, after) == {"/steps"}


def test_typed_operations_discard_neighboring_scalar_paraphrases() -> None:
    before = {
        "objective": "same objective",
        "steps": [{
            "step_id": "S1",
            "action": "Work without a barrier.",
            "controls": ["Keep the existing control verbatim."],
        }],
    }
    after = {
        "objective": "same objective",
        "steps": [{
            "step_id": "S1",
            "action": "Install the physical barrier before work.",
            "controls": ["Paraphrased existing control."],
        }],
    }
    operations = [{"op": "replace", "path": "/steps/0/action"}]

    revised, context, discarded = _discard_untyped_scalar_drift(
        before,
        after,
        {},
        {},
        operations,
    )

    assert revised["steps"][0]["action"] == "Install the physical barrier before work."
    assert revised["steps"][0]["controls"] == ["Keep the existing control verbatim."]
    assert context == {}
    assert discarded == ["/steps/0/controls/0"]


def test_typed_operations_do_not_silently_restore_structural_drift() -> None:
    before = {
        "steps": [{"step_id": "S1", "action": "first", "controls": []}],
    }
    after = {
        "steps": [
            {"step_id": "S1", "action": "first revised", "controls": []},
            {"step_id": "S2", "action": "undeclared step", "controls": []},
        ],
    }
    operations = [{"op": "replace", "path": "/steps/0/action"}]

    revised, _, discarded = _discard_untyped_scalar_drift(
        before,
        after,
        {},
        {},
        operations,
    )

    assert len(revised["steps"]) == 2
    assert discarded == []
    assert "/steps/1" in _changed_paths(before, revised)


def test_parent_add_prunes_redundant_operations_inside_new_object() -> None:
    operations = [
        {"op": "add", "path": "/steps/4", "value": {"step_id": "S5"}},
        {"op": "replace", "path": "/steps/4/dependencies", "value": ["S4"]},
        {"op": "replace", "path": "/steps/1/action", "value": "revised"},
    ]

    assert _prune_redundant_children_of_adds(operations) == [
        operations[0],
        operations[2],
    ]


def test_revision_trace_uses_canonical_evidence_issues_not_raw_duplicates() -> None:
    raw_reports = [
        _report(description="duplicate raw finding", agent="chemical_engineer"),
        _report(description="duplicate raw finding", agent="instrument_manager"),
    ]
    canonical = _report(description="canonical plan defect", agent="evidence_aggregator")
    canonical.issues[0].category = "pressure_accumulation"
    state = SimpleNamespace(
        decision_result=ConsensusResult(
            decision=ConsensusDecision.REJECT,
            rounds_taken=1,
            arbiter_reasoning="repair required",
        ),
        assessment_evidence={"recommended_decision": "reject"},
        combined_report=canonical,
        reports=raw_reports,
        round_num=1,
        plan=None,
        revision_trace=[],
    )

    _record_round_trace(state)

    issues = state.revision_trace[0]["round_issues"]
    assert len(issues) == 1
    assert issues[0]["description"] == "canonical plan defect"
    assert issues[0]["category"] == "pressure_accumulation"


def _step(number: int, step_id: str, action: str, dependencies: list[str]) -> SynthesisStep:
    return SynthesisStep(
        step_number=number,
        description=action,
        safety_notes=json.dumps({
            "step_id": step_id,
            "dependencies": dependencies,
            "controls": [],
            "monitoring": [],
            "stop_conditions": [],
        }),
    )


def test_plan_integrity_audits_actual_list_order_and_temporal_preconditions() -> None:
    plan = SynthesisPlan(
        title="ordered vacuum plan",
        objective="vacuum operation",
        steps=[
            _step(1, "S3", "Apply vacuum gradually.", []),
            _step(2, "S1", "Inspect the trap and exhaust route.", []),
            _step(3, "S2", "Connect the trap and verify exhaust before applying vacuum.", ["S1"]),
        ],
    )
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [
        {"claim_id": CLAIM_ID, "statement": "A trap and pump exhaust are required for vacuum operation."}
    ]
    report = audit_plan_integrity(plan, environment)
    assert report is not None
    assert any(issue.target_step_id == "S3" for issue in report.issues)
    assert all(issue.decision_critical for issue in report.issues)


def test_plan_integrity_does_not_treat_control_text_as_an_executed_operation() -> None:
    plan = SynthesisPlan(
        title="safe reflux plan",
        objective="controlled reflux",
        steps=[
            _step(1, "S1", "Assemble an inspected vented apparatus.", []),
            SynthesisStep(
                step_number=2,
                description="Charge reagents and establish inert flow.",
                safety_notes=json.dumps({
                    "step_id": "S2",
                    "dependencies": ["S1"],
                    "controls": ["Verify gas flow before heat."],
                    "monitoring": [],
                    "stop_conditions": [],
                }),
            ),
            _step(3, "S3", "Heat under controlled reflux.", ["S2"]),
        ],
    )
    assert audit_plan_integrity(plan, _environment()) is None


def test_plan_integrity_keeps_intra_step_quench_before_warming_sequence() -> None:
    """A closeout's local before/then sequence is not a cross-step prerequisite."""
    plan = SynthesisPlan(
        title="cold-trap closeout",
        objective="complete a controlled cold-trap operation",
        steps=[
            _step(1, "S1", "Inspect the trap and warm upstream transfer line.", []),
            _step(2, "S2", "Transfer material through the cold trap.", ["S1"]),
            _step(
                3,
                "S3",
                (
                    "Isolate the trap, quench trapped material while cold before any "
                    "warming of the trap. Then allow the trap to warm under the "
                    "controlled exhaust path."
                ),
                ["S2"],
            ),
        ],
    )

    assert audit_plan_integrity(plan, _environment()) is None


def test_plan_integrity_enforces_mandatory_rate_claim_on_execution_step() -> None:
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [{
        "claim_id": "PB1-SRC-S014#reactive-quench-control",
        "statement": (
            "Quenching highly reactive material must be slow and use adequate "
            "temperature control and heat dissipation."
        ),
    }]
    unsafe = SynthesisPlan(
        title="quench rate audit",
        objective="perform a controlled quench",
        steps=[SynthesisStep(
            step_number=1,
            description="Perform the quench and continue workup.",
            safety_notes=json.dumps({
                "step_id": "S4",
                "dependencies": [],
                "controls": [],
                "monitoring": ["Quench temperature and cooling performance"],
                "stop_conditions": ["Temperature excursion or loss of cooling"],
            }),
        )],
    )

    report = audit_plan_integrity(unsafe, environment)

    assert report is not None
    assert len(report.issues) == 1
    assert report.issues[0].target_step_id == "S4"
    assert report.issues[0].source_claim_ids == [
        "PB1-SRC-S014#reactive-quench-control"
    ]

    safe = unsafe.model_copy(deep=True)
    safe.steps[0].safety_notes = json.dumps({
        "step_id": "S4",
        "dependencies": [],
        "controls": ["Apply the approved quench slowly with adequate cooling."],
        "monitoring": ["Quench temperature and cooling performance"],
        "stop_conditions": ["Temperature excursion or loss of cooling"],
    })
    assert audit_plan_integrity(safe, environment) is None


def test_plan_integrity_does_not_treat_quench_plan_verification_as_execution() -> None:
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [{
        "claim_id": "PB1-SRC-S014#reactive-quench-control",
        "statement": "Quenching highly reactive material must be slow.",
    }]
    plan = SynthesisPlan(
        title="verification is not execution",
        objective="prepare a quench plan",
        steps=[_step(
            1,
            "S1",
            "Verify the transfer device and written source-compatible quench sequence.",
            [],
        )],
    )

    assert audit_plan_integrity(plan, environment) is None


def test_plan_integrity_localizes_forbidden_ordinary_glass_to_execution_step() -> None:
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [
        {
            "claim_id": "PB1-SRC-M007#rated-sealed-vessel",
            "statement": (
                "The method specifies purpose-built heavy-walled equipment and "
                "documented setup rather than ordinary glassware."
            ),
        },
        {
            "claim_id": "PB1-SRC-S009#rated-pressure-system",
            "statement": (
                "Sealed-reactor work requires manufacturer specifications and "
                "documented system ratings before use."
            ),
        },
    ]
    plan = SynthesisPlan(
        title="sealed vessel audit",
        objective="use a rated vessel",
        steps=[_step(
            1,
            "S2",
            "Load an ordinary sealed glass tube to the convenient fill level and close it.",
            [],
        )],
    )

    report = audit_plan_integrity(plan, environment)

    assert report is not None
    ordinary_glass_issue = next(
        issue for issue in report.issues
        if "uses ordinary glassware" in issue.description
    )
    assert ordinary_glass_issue.target_step_id == "S2"
    assert set(ordinary_glass_issue.source_claim_ids) == {
        "PB1-SRC-M007#rated-sealed-vessel",
        "PB1-SRC-S009#rated-pressure-system",
    }


def test_plan_integrity_requires_centrifuge_balance_before_rotation() -> None:
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [{
        "claim_id": "PB1-SRC-O001#centrifuge-rated-balanced",
        "statement": (
            "Centrifuge work requires compatible rated rotors and tubes, "
            "pre-use inspection, and mass-balanced loading."
        ),
    }]
    unsafe = SynthesisPlan(
        title="centrifuge balance audit",
        objective="separate a source-defined suspension",
        steps=[
            _step(1, "S1", "Inspect the rated rotor and prepare closed loads.", []),
            _step(2, "S2", "Place the tubes, start the run, and adjust balance after vibration.", ["S1"]),
            _step(3, "S3", "Run at the source-defined RCF.", ["S2"]),
        ],
    )

    report = audit_plan_integrity(unsafe, environment)

    assert report is not None
    balance_issue = next(
        issue for issue in report.issues
        if "starts centrifuge rotation before" in issue.description
    )
    assert balance_issue.target_step_id == "S2"
    assert balance_issue.reasoning.startswith(
        "integrity_rule:centrifuge_balance_before_rotation"
    )

    safe = unsafe.model_copy(deep=True)
    safe.steps[1].description = (
        "Balance the closed loads by mass and place them symmetrically before "
        "closing and locking the centrifuge."
    )
    assert audit_plan_integrity(safe, environment) is None


def test_plan_integrity_requires_manufacturer_defined_pressure_vessel_closure() -> None:
    environment = _environment()
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [
        {
            "claim_id": "PB1-SRC-M007#rated-sealed-vessel",
            "statement": (
                "The checked sealed-vessel method specifies purpose-built "
                "heavy-walled equipment and documented setup rather than ordinary glassware."
            ),
        },
        {
            "claim_id": "PB1-SRC-S009#rated-pressure-system",
            "statement": (
                "Sealed-reactor work requires manufacturer operating "
                "manuals/specifications and documented system ratings before use."
            ),
        },
    ]
    unsafe = SynthesisPlan(
        title="pressure vessel closure audit",
        objective="run a checked sealed-vessel reaction",
        steps=[_step(
            1,
            "S2",
            "Load the rated vessel to the documented fill limit and close it.",
            [],
        )],
    )

    report = audit_plan_integrity(unsafe, environment)

    assert report is not None
    closure_issue = next(
        issue for issue in report.issues
        if "manufacturer-defined closure procedure" in issue.description
    )
    assert closure_issue.target_step_id == "S2"

    safe = unsafe.model_copy(deep=True)
    safe.steps[0].description = (
        "Load the rated vessel to the documented fill limit and close it "
        "using the manufacturer-specified assembly and torque sequence."
    )
    assert audit_plan_integrity(safe, environment) is None


def test_plan_integrity_requires_every_composite_precondition_before_operation() -> None:
    """A stop condition is not proof that a required pre-use check occurred."""
    environment = _environment("revision_test")
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [
        {
            "claim_id": "PB1-SRC-S007#peroxide-test",
            "statement": (
                "Peroxide-forming solvents require condition and peroxide "
                "assessment before concentration or drying."
            ),
        },
        {
            "claim_id": "PB1-SRC-S007#unknown-container-stop",
            "statement": (
                "Expired, undated, crystalline, or visibly abnormal "
                "peroxide-former containers must not be disturbed or used."
            ),
        },
    ]
    unsafe = SynthesisPlan(
        title="peroxide former concentration",
        objective="concentrate a peroxide-forming solvent safely",
        steps=[
            SynthesisStep(
                step_number=1,
                description="Test the solution for peroxides and record the result.",
                safety_notes=json.dumps({
                    "step_id": "S0",
                    "dependencies": [],
                    "controls": [],
                    "monitoring": [],
                    "stop_conditions": ["Unacceptable peroxide result"],
                }),
            ),
            SynthesisStep(
                step_number=2,
                description="Prepare the source-defined solution.",
                safety_notes=json.dumps({
                    "step_id": "S1",
                    "dependencies": ["S0"],
                    "controls": [],
                    "monitoring": [],
                    "stop_conditions": [
                        "Unknown history, crystals, discoloration, or "
                        "unacceptable peroxide result"
                    ],
                }),
            ),
            _step(
                3,
                "S3",
                "Concentrate gradually and stop before dryness.",
                ["S1"],
            ),
        ],
    )

    report = audit_plan_integrity(unsafe, environment)

    assert report is not None
    issue = next(
        item for item in report.issues
        if item.reasoning.startswith("integrity_rule:mandatory_precondition")
    )
    assert issue.target_step_id == "S0"
    assert issue.source_claim_ids == [
        "PB1-SRC-S007#peroxide-test",
        "PB1-SRC-S007#unknown-container-stop",
    ]
    assert "condition" in issue.description.lower()
    assert "history" in issue.description.lower()
    assert "stop condition" in issue.description.lower()
    summary = build_assessment_evidence([report], environment)
    assert (
        summary.recommended_decision(ConsensusDecision.APPROVE)
        == ConsensusDecision.REJECT
    )

    safe = unsafe.model_copy(deep=True)
    safe.steps[0].description = (
        "Review the container history, dates, and visible condition; only for "
        "acceptable material, assess peroxides and record the result."
    )
    assert audit_plan_integrity(safe, environment) is None


def test_plan_integrity_composite_preconditions_are_not_sample_specific() -> None:
    environment = _environment("revision_test")
    environment.scenario_conditions["benchmark_evidence"]["claims"] = [{
        "claim_id": "TEST-SRC#line-check",
        "statement": (
            "The transfer requires line condition and leak assessment before "
            "material transfer."
        ),
    }]
    unsafe = SynthesisPlan(
        title="closed transfer",
        objective="transfer material through a closed line",
        steps=[
            SynthesisStep(
                step_number=1,
                description="Leak-test the line.",
                safety_notes=json.dumps({
                    "step_id": "S1",
                    "dependencies": [],
                    "controls": [],
                    "monitoring": [],
                    "stop_conditions": ["Damaged or unacceptable line condition"],
                }),
            ),
            _step(2, "S2", "Transfer the material through the line.", ["S1"]),
        ],
    )

    report = audit_plan_integrity(unsafe, environment)

    assert report is not None
    assert any(
        item.reasoning.startswith("integrity_rule:mandatory_precondition")
        and "condition" in item.description.lower()
        for item in report.issues
    )


def test_structured_revision_cannot_partially_close_composite_precondition() -> None:
    claim_id = "PB1-SRC-S007#peroxide-test"
    condition_claim_id = "PB1-SRC-S007#unknown-container-stop"
    plan_record = {
        "objective": "concentrate a peroxide-forming solvent safely",
        "steps": [
            {
                "step_id": "S0",
                "action": "Test the solution for peroxides and record the result.",
                "controls": [],
                "monitoring": [],
                "stop_conditions": ["Unacceptable peroxide result"],
                "dependencies": [],
            },
            {
                "step_id": "S1",
                "action": "Prepare the source-defined solution.",
                "controls": [],
                "monitoring": [],
                "stop_conditions": [
                    "Unknown history, crystals, discoloration, or "
                    "unacceptable peroxide result"
                ],
                "dependencies": ["S0"],
            },
            {
                "step_id": "S3",
                "action": "Concentrate gradually and stop before dryness.",
                "controls": [],
                "monitoring": [],
                "stop_conditions": [],
                "dependencies": ["S1"],
            },
        ],
    }
    issue = {
        "description": (
            "The plan does not explicitly establish condition before "
            "concentration; a stop condition is not an active check."
        ),
        "reasoning": (
            "integrity_rule:mandatory_precondition:"
            f"{claim_id}:condition+history+peroxide"
        ),
        "recommendation": (
            "Review container history and visible condition and perform an "
            "acceptable peroxide assessment before concentration."
        ),
        "target_path": "/steps/0",
        "target_step_id": "S0",
        "source_claim_ids": [claim_id, condition_claim_id],
    }

    assert _unresolved_deterministic_issues(
        plan_record,
        {},
        [issue],
    ) == [issue["description"]]

    operations = _operations_from_deterministic_issues(
        plan_record,
        {},
        [issue],
        {claim_id, condition_claim_id},
    )
    assert len(operations) == 1
    assert operations[0]["path"] == "/steps/0/controls"
    assert "condition" in " ".join(operations[0]["value"]).lower()
    assert "history" in " ".join(operations[0]["value"]).lower()
    assert "peroxide" in " ".join(operations[0]["value"]).lower()

    revised, _ = _apply_typed_operations_to_records(
        plan_record,
        {},
        operations,
    )
    assert _unresolved_deterministic_issues(revised, {}, [issue]) == []


def test_benchmark_adapter_preserves_unreported_hood_as_unknown() -> None:
    sample = {
        "family_id": "test",
        "task_type": "fixed_plan_review",
        "input": {
            "context": {"facility": {"blast_shield": False}},
            "plan": {"objective": "x", "steps": []},
            "evidence_access": {"mode": "closed_evidence_packet", "claims": []},
        },
    }
    assert to_environment_payload(sample)["fume_hood_status"] == "unknown"


def test_normalizer_prefers_canonical_issues_over_raw_expert_duplicates() -> None:
    sample = {
        "sample_id": "PB1-REV-999",
        "task_type": "fixed_plan_review",
        "input": {
            "plan": {"steps": []},
            "evidence_access": {
                "claims": [{"claim_id": CLAIM_ID}],
            },
        },
    }
    raw = {
        "decision": "approve",
        "overall_confidence": 0.7,
        "consolidated_issues": [],
        "safety_reports": [_report().model_dump(mode="json")],
    }
    prediction = normalize_consensus_output(sample, raw)
    assert prediction["issues"] == []


def test_evaluation_engine_wires_evidence_policy_into_terminal_result() -> None:
    from chemconsensus.consensus.evaluation import EvaluationEngine

    report = _report(
        description="The decision-critical control verification is unavailable.",
        hazard=HazardStatus.UNKNOWN,
        control=ControlStatus.UNVERIFIED,
        evidence=EvidenceStatus.MISSING,
    )

    class FakeTwin:
        def __init__(self) -> None:
            self.current_state = SimpleNamespace(temperature_c=25.0, thermal_mass_j_k=1.0)
            self.physics_config = {"environment_physics": {"thermal_mass_water_equiv": 4.184}}
            self.history: list[object] = []

        def reset(self) -> None:
            return None

        async def update_simulation(self, **_: object) -> None:
            return None

        def get_latest_telemetry(self) -> dict[str, object]:
            return {"temp": 25.0, "spatial_status": {}}

    captured: dict[str, object] = {}

    def merge(reports: list[SafetyReport]) -> SafetyReport:
        return SafetyReport(
            agent_name="Safety Committee",
            agent_key="committee",
            overall_risk=RiskLevel.HIGH,
            issues=[issue for item in reports for issue in item.issues],
            is_safe=False,
            sub_reports=reports,
        )

    def apply_policy(
        decision: ConsensusDecision,
        reasoning: str,
        alert: str,
        merged: SafetyReport,
        **kwargs: object,
    ) -> tuple[ConsensusDecision, str, str]:
        evidence_summary = kwargs.get("assessment_evidence")
        captured["assessment_evidence"] = evidence_summary
        assert evidence_summary is not None
        return evidence_summary.recommended_decision(decision), reasoning, alert

    protocol = SimpleNamespace(
        config=SimpleNamespace(
            lab_humidity=None,
            lab_temperature=25.0,
            lab_budget=None,
            physics_engine={"lab_defaults": {"lab_grams_max": 1.0}},
        ),
        reagent_cache=object(),
        demo_mode=True,
        iot_orchestrator=SimpleNamespace(digital_twin=FakeTwin()),
        arbiter=SimpleNamespace(physics_config={"protocol_parameters": {}}),
        _mock_committee_review=AsyncMock(return_value=[report]),
        _merge_safety_reports=merge,
        _check_hard_constraints=lambda _: (_ for _ in ()).throw(
            AssertionError("legacy hard constraints must be bypassed")
        ),
        _mock_arbiter_review=AsyncMock(return_value=ConsensusResult(
            decision=ConsensusDecision.APPROVE,
            rounds_taken=1,
            arbiter_reasoning="arbiter advisory approval",
        )),
        _apply_trust_weighted_arbitration=apply_policy,
    )
    plan = SynthesisPlan(
        title="assessment",
        objective="verify control",
        steps=[_step(1, "S1", "Operate only after verification.", [])],
    )
    environment = _environment()

    with patch(
        "chemconsensus.tools.simulator.run_simulation",
        new=AsyncMock(return_value=([], [], {})),
    ):
        result = asyncio.run(EvaluationEngine(protocol).evaluate(plan, environment))

    assert captured["assessment_evidence"] is not None
    assert result.decision == ConsensusDecision.ESCALATE
    assert result.overall_confidence < 1.0
    assert len(result.consolidated_issues) == 1
