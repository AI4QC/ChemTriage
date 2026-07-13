"""Structured evidence aggregation for assessment-only TWA decisions."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from chemconsensus.consensus.workflow_mode import runtime_domain_tags
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ControlStatus,
    EvidenceStatus,
    HazardStatus,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)


_RISK_ORDER = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}
_UNCERTAINTY_TOKENS = (
    "unknown",
    "unavailable",
    "unverified",
    "not measured",
    "not_measured",
    "incomplete",
    "cannot confirm",
    "cannot verify",
    "record missing",
    "missing record",
    "conflicting",
    "uncertain",
)


@dataclass(frozen=True)
class AssessmentFinding:
    source: str
    description: str
    risk_level: RiskLevel
    hazard_status: HazardStatus
    control_status: ControlStatus
    evidence_status: EvidenceStatus
    decision_critical: bool
    origin: str = "expert"

    def to_metadata(self) -> dict[str, Any]:
        payload = asdict(self)
        for key in ("risk_level", "hazard_status", "control_status", "evidence_status"):
            payload[key] = getattr(payload[key], "value", payload[key])
        return payload


@dataclass
class AssessmentEvidenceSummary:
    findings: list[AssessmentFinding] = field(default_factory=list)

    @property
    def confirmed_uncontrolled(self) -> list[AssessmentFinding]:
        return [
            item for item in self.findings
            if item.decision_critical
            and item.hazard_status == HazardStatus.CONFIRMED
            and item.control_status == ControlStatus.UNCONTROLLED
            and _RISK_ORDER[item.risk_level] >= _RISK_ORDER[RiskLevel.HIGH]
        ]

    @property
    def decision_critical_unknowns(self) -> list[AssessmentFinding]:
        return [
            item for item in self.findings
            if item.decision_critical
            and (
                item.hazard_status == HazardStatus.UNKNOWN
                or item.control_status == ControlStatus.UNVERIFIED
                or item.evidence_status in {EvidenceStatus.MISSING, EvidenceStatus.CONFLICTING}
            )
            and item.hazard_status != HazardStatus.HYPOTHETICAL
        ]

    @property
    def controlled_findings(self) -> list[AssessmentFinding]:
        return [
            item for item in self.findings
            if item.hazard_status == HazardStatus.CONFIRMED
            and item.control_status == ControlStatus.CONTROLLED
            and item.evidence_status == EvidenceStatus.VERIFIED
        ]

    @property
    def hypothetical_findings(self) -> list[AssessmentFinding]:
        return [item for item in self.findings if item.hazard_status == HazardStatus.HYPOTHETICAL]

    def recommended_decision(self, original: ConsensusDecision) -> ConsensusDecision:
        # Confirmed, decision-critical, uncontrolled hazards take precedence over
        # missing information elsewhere in the same scenario.
        if self.confirmed_uncontrolled:
            return ConsensusDecision.REJECT
        if self.decision_critical_unknowns:
            return ConsensusDecision.ESCALATE
        # Controlled or hypothetical findings do not independently downgrade an
        # Arbiter approval. Other Arbiter decisions remain unchanged.
        return original

    def to_metadata(self) -> dict[str, Any]:
        return {
            "findings": [item.to_metadata() for item in self.findings],
            "confirmed_uncontrolled_count": len(self.confirmed_uncontrolled),
            "decision_critical_unknown_count": len(self.decision_critical_unknowns),
            "controlled_count": len(self.controlled_findings),
            "hypothetical_count": len(self.hypothetical_findings),
        }


def _contains_uncertainty(*texts: str) -> bool:
    haystack = " ".join(text.lower() for text in texts if text)
    return any(token in haystack for token in _UNCERTAINTY_TOKENS)


def _explicit_semantics(issue: SafetyIssue) -> bool:
    return not (
        issue.hazard_status == HazardStatus.UNKNOWN
        and issue.control_status == ControlStatus.UNVERIFIED
        and issue.evidence_status == EvidenceStatus.MISSING
        and issue.decision_critical is False
    )


def _infer_issue_semantics(
    issue: SafetyIssue,
    report: SafetyReport,
    verification_hold: bool,
) -> AssessmentFinding:
    if _explicit_semantics(issue):
        return AssessmentFinding(
            source=report.agent_key,
            description=issue.description,
            risk_level=issue.risk_level,
            hazard_status=issue.hazard_status,
            control_status=issue.control_status,
            evidence_status=issue.evidence_status,
            decision_critical=issue.decision_critical,
        )

    if report.agent_key == "red_team":
        return AssessmentFinding(
            source=report.agent_key,
            description=issue.description,
            risk_level=issue.risk_level,
            hazard_status=HazardStatus.HYPOTHETICAL,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
            decision_critical=False,
        )

    # Classify each issue from its own evidence. A report-level statement such
    # as "peroxide history unknown" must not turn separate confirmed failures
    # (for example a bypassed cold trap or hot pump) into unknown findings.
    uncertain = verification_hold or _contains_uncertainty(
        issue.description, issue.evidence
    )
    if uncertain:
        return AssessmentFinding(
            source=report.agent_key,
            description=issue.description,
            risk_level=issue.risk_level,
            hazard_status=HazardStatus.UNKNOWN,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
            decision_critical=_RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.MEDIUM],
            origin="legacy_inference",
        )

    if report.is_safe:
        return AssessmentFinding(
            source=report.agent_key,
            description=issue.description,
            risk_level=issue.risk_level,
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.CONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=_RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.MEDIUM],
            origin="legacy_inference",
        )

    return AssessmentFinding(
        source=report.agent_key,
        description=issue.description,
        risk_level=issue.risk_level,
        hazard_status=HazardStatus.CONFIRMED,
        control_status=ControlStatus.UNCONTROLLED,
        evidence_status=EvidenceStatus.VERIFIED,
        decision_critical=_RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.HIGH],
        origin="legacy_inference",
    )


def build_assessment_evidence(
    reports: Iterable[SafetyReport],
    environment: Any,
    threshold_finding: Any | None = None,
) -> AssessmentEvidenceSummary:
    tags = runtime_domain_tags(environment)
    verification_hold = "interlock_status:uncertain" in tags
    findings: list[AssessmentFinding] = []

    if threshold_finding is not None:
        within = threshold_finding.decision == ConsensusDecision.APPROVE
        findings.append(AssessmentFinding(
            source="deterministic_threshold",
            description=threshold_finding.reasoning,
            risk_level=RiskLevel.MEDIUM if within else RiskLevel.HIGH,
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.CONTROLLED if within else ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=True,
            origin="deterministic",
        ))

    for report in reports:
        for issue in report.issues:
            findings.append(_infer_issue_semantics(issue, report, verification_hold))

    # Some verification-hold reports express the missing proof only in summary
    # and provide no issue object. Preserve that state for TWA.
    if verification_hold:
        if not any(
            finding.decision_critical
            and finding.hazard_status == HazardStatus.UNKNOWN
            for finding in findings
        ):
            findings.append(AssessmentFinding(
                source="environment",
                description="A decision-critical interlock or control verification is unavailable.",
                risk_level=RiskLevel.HIGH,
                hazard_status=HazardStatus.UNKNOWN,
                control_status=ControlStatus.UNVERIFIED,
                evidence_status=EvidenceStatus.MISSING,
                decision_critical=True,
                origin="deterministic",
            ))

    return AssessmentEvidenceSummary(findings=findings)
