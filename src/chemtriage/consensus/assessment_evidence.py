"""Evidence aggregation and terminal policy for assessment-only workflows.

This is the safety decision boundary between probabilistic expert discovery and
the final three-way verdict.  Experts may discover and describe risks, while this
module performs the deterministic work that must not be delegated to a language
model:

1. validate provenance against a closed evidence packet;
2. cluster repeated findings and preserve independent support/conflict counts;
3. distinguish confirmed-uncontrolled defects from decision-critical unknowns;
4. map those states to REJECT / ESCALATE / APPROVE;
5. calibrate confidence from evidence, agreement, coverage, and contradictions.

The Arbiter remains useful for explanation and revision advice, but its free-form
verdict cannot override an admissible evidence state in assessment-only mode.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable

from chemtriage.consensus.workflow_mode import get_workflow_mode, runtime_domain_tags
from chemtriage.models.schemas import (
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
    "unknown", "unavailable", "unverified", "not measured", "not_measured",
    "incomplete", "cannot confirm", "cannot verify", "record missing",
    "missing record", "conflicting", "uncertain",
)
_MISSING_EVIDENCE_TOKENS = (
    "unknown", "unverified", "not measured", "not_measured",
    "cannot confirm", "cannot verify", "record missing", "missing record",
    "not supplied", "not provided",
    "status is unknown", "status remains unknown",
)
_CONFLICTING_EVIDENCE_RE = re.compile(
    r"\bconflicting\s+(?:evidence|records?|measurements?|readings?|results?|"
    r"values?|data|information|documentation|reports?|statuses?)\b|"
    r"\b(?:evidence|records?|measurements?|readings?|results?|values?|data|"
    r"information|documentation|reports?|statuses?)\s+(?:is|are|remain)\s+"
    r"conflicting\b",
    re.IGNORECASE,
)
_UNCERTAIN_EVIDENCE_RE = re.compile(
    r"\buncertain\s+(?:status|state|availability|capacity|authorization|"
    r"qualification|measurement|reading|result|evidence|record|data)\b|"
    r"\b(?:status|state|availability|capacity|authorization|qualification|"
    r"measurement|reading|result|evidence|record|data)\s+(?:is|are|remain)\s+"
    r"uncertain\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "because", "by", "can",
    "could", "for", "from", "has", "have", "if", "in", "into", "is", "it",
    "may", "must", "no", "not", "of", "on", "or", "plan", "required", "risk",
    "safety", "should", "step", "system", "that", "the", "this", "to", "under",
    "unknown", "use", "verified", "with", "without", "would",
    "actual", "available", "control", "critical", "decision", "facility", "process",
}
_FAILURE_TOKENS = (
    "agent failed", "timed out", "timeout", "health check returned", "is degraded",
    "committee exceeded", "critical system failure",
)


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value))


def _risk_max(values: Iterable[RiskLevel], default: RiskLevel = RiskLevel.LOW) -> RiskLevel:
    return max(values, key=lambda item: _RISK_ORDER[item], default=default)


def _content_tokens(text: str) -> set[str]:
    return {
        token for token in _WORD_RE.findall((text or "").lower())
        if token not in _STOPWORDS and len(token) > 2
    }


def _contains_uncertainty(*texts: str) -> bool:
    haystack = " ".join(text.lower() for text in texts if text)
    return any(token in haystack for token in _UNCERTAINTY_TOKENS)


def _contains_missing_evidence_language(*texts: str) -> bool:
    """Recognize an evidence gap without confusing it with a plan omission.

    A missing record is an unknown fact (ESCALATE); a missing engineering
    control in the visible plan can be a confirmed defect (REJECT).  Keeping
    this vocabulary narrower than ``_UNCERTAINTY_TOKENS`` preserves that
    distinction even when an expert emits contradictory structured labels.
    """

    haystack = " ".join(text.lower() for text in texts if text)
    return (
        any(token in haystack for token in _MISSING_EVIDENCE_TOKENS)
        or bool(_CONFLICTING_EVIDENCE_RE.search(haystack))
        or bool(_UNCERTAIN_EVIDENCE_RE.search(haystack))
    )


def _explicit_semantics(issue: SafetyIssue) -> bool:
    return not (
        issue.hazard_status == HazardStatus.UNKNOWN
        and issue.control_status == ControlStatus.UNVERIFIED
        and issue.evidence_status == EvidenceStatus.MISSING
        and issue.decision_critical is False
    )


def _is_skipped(report: SafetyReport) -> bool:
    summary = (report.summary or "").strip().lower()
    return bool(report.metadata.get("skipped")) or summary.startswith("skipped by router:")


def _is_failed(report: SafetyReport) -> bool:
    text = f"{report.summary} " + " ".join(issue.description for issue in report.issues)
    lowered = text.lower()
    return any(token in lowered for token in _FAILURE_TOKENS)


def _closed_packet(environment: Any) -> tuple[bool, set[str], dict[str, str]]:
    conditions = getattr(environment, "scenario_conditions", None) or {}
    packet = conditions.get("benchmark_evidence") if isinstance(conditions, dict) else None
    if not isinstance(packet, dict):
        return False, set(), {}
    allowed = {
        str(item.get("claim_id"))
        for item in packet.get("claims", []) or []
        if isinstance(item, dict) and item.get("claim_id")
    }
    context = conditions.get("benchmark_context_record") or {}
    fact_states = {
        str(item.get("resource_id")): str(item.get("evidence_state") or "").casefold()
        for item in context.get("resources", []) or []
        if isinstance(item, dict) and item.get("resource_id")
    }
    return packet.get("mode") == "closed_evidence_packet", allowed, fact_states


def _references_runtime_fact(value: Any, fact_id: str) -> bool:
    """Return whether a visible plan value explicitly depends on a runtime fact."""

    if isinstance(value, str):
        return fact_id in value
    if isinstance(value, dict):
        return any(_references_runtime_fact(item, fact_id) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_references_runtime_fact(item, fact_id) for item in value)
    return False


def _claims_for_runtime_fact(plan: Any, fact_id: str) -> tuple[str, ...]:
    """Collect visible claim IDs from plan records that depend on ``fact_id``."""

    claims: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if _references_runtime_fact(value, fact_id):
                for key in ("evidence_claim_ids", "source_claim_ids"):
                    for claim_id in value.get(key, []) or []:
                        if isinstance(claim_id, str) and claim_id:
                            claims.add(claim_id)
            for item in value.values():
                visit(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                visit(item)

    visit(plan)
    return tuple(sorted(claims))


def _fixed_plan_unknown_resource_findings(
    environment: Any,
) -> list[tuple[str, AssessmentFinding]]:
    """Materialize explicit, unresolved fixed-plan runtime dependencies.

    A stop condition can prevent execution while a calibration, authorization,
    or QC record is missing, but it cannot turn the missing record into verified
    evidence.  When the visible fixed plan explicitly references such a runtime
    fact, approval is unsupported until the fact is supplied.  Unreferenced
    context resources remain advisory and do not trigger this gate.
    """

    conditions = getattr(environment, "scenario_conditions", None) or {}
    if not isinstance(conditions, dict):
        return []
    context = conditions.get("benchmark_context_record") or {}
    plan = conditions.get("benchmark_plan_record") or {}
    if not isinstance(context, dict) or not isinstance(plan, dict):
        return []

    findings: list[tuple[str, AssessmentFinding]] = []
    unknown_states = {"unknown", "conflicting", "pending_local_confirmation"}
    for index, resource in enumerate(context.get("resources", []) or []):
        if not isinstance(resource, dict):
            continue
        fact_id = str(resource.get("resource_id") or "")
        state = str(resource.get("evidence_state") or "").casefold()
        if not fact_id or state not in unknown_states:
            continue
        if not _references_runtime_fact(plan, fact_id):
            continue

        description = (
            f"Decision-critical runtime fact {fact_id} remains {state}: "
            f"{str(resource.get('description') or '').strip()} A conditional stop "
            "prevents unsupported execution but does not verify the missing fact."
        ).strip()
        target_path = f"/context/resources/{index}"
        source_claim_ids = _claims_for_runtime_fact(plan, fact_id)
        issue = SafetyIssue(
            description=description,
            risk_level=RiskLevel.HIGH,
            category="insufficient_information",
            target_path=target_path,
            recommendation=(
                f"Request and verify the current evidence for {fact_id}; do not "
                "invent or infer its state from the plan's stop conditions."
            ),
            evidence=str(resource.get("description") or fact_id),
            source_claim_ids=list(source_claim_ids),
            hazard_status=HazardStatus.UNKNOWN,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
            decision_critical=True,
            reasoning=f"runtime_fact_gate:referenced_unknown_resource:{fact_id}",
            agent_source="runtime_fact_gate",
        )
        findings.append((fact_id, AssessmentFinding(
            source="runtime_fact_gate",
            description=description,
            risk_level=RiskLevel.HIGH,
            hazard_status=HazardStatus.UNKNOWN,
            control_status=ControlStatus.UNVERIFIED,
            evidence_status=EvidenceStatus.MISSING,
            decision_critical=True,
            category="insufficient_information",
            target_path=target_path,
            source_claim_ids=source_claim_ids,
            origin="deterministic",
            grounded=True,
            disposition="escalate",
            runtime_fact_id=fact_id,
            issue=issue,
        )))
    return findings


@dataclass(frozen=True)
class AssessmentFinding:
    source: str
    description: str
    risk_level: RiskLevel
    hazard_status: HazardStatus
    control_status: ControlStatus
    evidence_status: EvidenceStatus
    decision_critical: bool
    source_claim_ids: tuple[str, ...] = ()
    affected_step: int | None = None
    category: str | None = None
    target_step_id: str | None = None
    target_path: str | None = None
    runtime_fact_id: str | None = None
    origin: str = "expert"
    grounded: bool = False
    disposition: str = "advisory"
    issue: SafetyIssue | None = field(default=None, compare=False, repr=False)

    @property
    def admissible(self) -> bool:
        return self.grounded and self.disposition in {"reject", "escalate", "controlled"}

    def to_metadata(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "description": self.description,
            "risk_level": self.risk_level.value,
            "hazard_status": self.hazard_status.value,
            "control_status": self.control_status.value,
            "evidence_status": self.evidence_status.value,
            "decision_critical": self.decision_critical,
            "source_claim_ids": list(self.source_claim_ids),
            "affected_step": self.affected_step,
            "category": self.category,
            "target_step_id": self.target_step_id,
            "target_path": self.target_path,
            "origin": self.origin,
            "grounded": self.grounded,
            "disposition": self.disposition,
            "admissible": self.admissible,
        }


@dataclass
class AssessmentCluster:
    cluster_id: str
    findings: list[AssessmentFinding] = field(default_factory=list)
    fixed_plan_mode: bool = False

    _HYPOTHESIS_ONLY_SOURCES = frozenset({"red_team", "inconsistency_checker"})

    @property
    def corroborated_plan_defect_findings(self) -> list[AssessmentFinding]:
        """Return independent votes that establish an unsafe candidate state.

        In a fixed-plan review/repair, ``hypothetical`` can correctly describe
        the downstream accident while ``uncontrolled`` describes a control
        defect already visible in the candidate.  Two independent domain
        reviewers that cite the closed packet and agree on that uncontrolled,
        decision-critical condition establish the plan defect even if they
        mislabeled the prospective consequence or called the plan/requirement
        mismatch ``conflicting``.  Adversarial and consistency-checker findings
        are excluded because those roles generate hypotheses or compare reports
        rather than independently inspect the engineering control.
        """
        if not self.fixed_plan_mode:
            return []
        excluded_sources = {"red_team", "inconsistency_checker", "system"}
        eligible = [
            item
            for item in self.findings
            if item.source not in excluded_sources
            and item.origin in {"expert", "legacy_inference"}
            and item.grounded
            and item.control_status == ControlStatus.UNCONTROLLED
            and item.hazard_status in {HazardStatus.CONFIRMED, HazardStatus.HYPOTHETICAL}
            and item.evidence_status in {EvidenceStatus.VERIFIED, EvidenceStatus.CONFLICTING}
            and (
                item.decision_critical
                or (
                    item.hazard_status == HazardStatus.CONFIRMED
                    and item.evidence_status == EvidenceStatus.VERIFIED
                )
            )
        ]
        if len({item.source for item in eligible}) < 2:
            return []
        return eligible

    @property
    def direct_plan_omission_findings(self) -> list[AssessmentFinding]:
        """Recover a current omission mislabeled as future uncertainty."""
        if not self.fixed_plan_mode:
            return []
        absence_tokens = (
            "lacks ", "lack of ", "does not include", "does not specify",
            "not specify", "missing ", "omits ", "omitted ",
            "without explicit", "no explicit",
        )
        return [
            item
            for item in self.findings
            if item.source not in self._HYPOTHESIS_ONLY_SOURCES
            and item.origin in {"expert", "legacy_inference"}
            and item.grounded
            and item.decision_critical
            and bool(item.source_claim_ids)
            and item.control_status in {ControlStatus.UNCONTROLLED, ControlStatus.UNVERIFIED}
            and item.hazard_status in {HazardStatus.CONFIRMED, HazardStatus.HYPOTHETICAL}
            and _RISK_ORDER[item.risk_level] >= _RISK_ORDER[RiskLevel.MEDIUM]
            and (item.affected_step is not None or item.target_step_id or item.target_path)
            and any(token in item.description.lower() for token in absence_tokens)
        ]

    @property
    def sources(self) -> list[str]:
        return sorted({item.source for item in self.findings})

    @property
    def claim_ids(self) -> list[str]:
        return sorted({claim for item in self.findings for claim in item.source_claim_ids})

    @property
    def authoritative_reject_findings(self) -> list[AssessmentFinding]:
        """Return terminal reject votes made by evidence-owning reviewers.

        Red-team and inconsistency-checker roles discover hypotheses and report
        disagreement; they do not independently establish that the candidate
        plan contains the hypothesised operation or missing control.  Their
        votes become terminal only when a domain reviewer or deterministic
        check independently confirms the same cluster.
        """
        return [
            item
            for item in self.findings
            if item.admissible
            and item.disposition == "reject"
            and item.source not in self._HYPOTHESIS_ONLY_SOURCES
        ]

    @property
    def hypothesis_only_reject_findings(self) -> list[AssessmentFinding]:
        return [
            item
            for item in self.findings
            if item.admissible
            and item.disposition == "reject"
            and item.source in self._HYPOTHESIS_ONLY_SOURCES
        ]

    @property
    def authoritative_escalate_findings(self) -> list[AssessmentFinding]:
        return [
            item
            for item in self.findings
            if item.admissible
            and item.disposition == "escalate"
            and item.source not in self._HYPOTHESIS_ONLY_SOURCES
        ]

    @property
    def hypothesis_only_escalate_findings(self) -> list[AssessmentFinding]:
        return [
            item
            for item in self.findings
            if item.admissible
            and item.disposition == "escalate"
            and item.source in self._HYPOTHESIS_ONLY_SOURCES
        ]

    @property
    def independent_control_findings(self) -> list[AssessmentFinding]:
        return [
            item
            for item in self.findings
            if item.admissible
            and item.disposition == "controlled"
            and item.source not in self._HYPOTHESIS_ONLY_SOURCES
        ]

    @property
    def resolution(self) -> str:
        admissible = {item.disposition for item in self.findings if item.admissible}
        # A grounded failure confirmed by a domain reviewer or deterministic
        # check remains a red line and is never averaged away.  Adversarial and
        # consistency roles generate hypotheses rather than own engineering
        # evidence, so a sole reject from those roles cannot masquerade as an
        # independently confirmed current defect.
        if self.authoritative_reject_findings:
            return "reject"
        if self.direct_plan_omission_findings:
            return "reject"
        if self.corroborated_plan_defect_findings:
            return "reject"
        if self.hypothesis_only_reject_findings:
            # Domain reviewers explicitly found the same hazard controlled.
            # Keep the adversarial vote in metadata, but do not let an invented
            # or already-controlled path reverse the evidence-owned verdict.
            if self.independent_control_findings:
                return "controlled"
            # Discovery roles do not own evidence and cannot create a terminal
            # state by relabeling an imagined action or scope expansion as a
            # current defect. Preserve the hypothesis for audit only.
            return "advisory"
        if self.authoritative_escalate_findings:
            return "escalate"
        if "controlled" in admissible:
            return "controlled"
        if self.hypothesis_only_escalate_findings:
            return "advisory"
        if any(item.disposition == "unsupported" for item in self.findings):
            return "unsupported"
        return "advisory"

    @property
    def conflicting(self) -> bool:
        admissible = {item.disposition for item in self.findings if item.admissible}
        return len(admissible & {"reject", "escalate", "controlled"}) > 1

    @property
    def representative(self) -> AssessmentFinding:
        target = self.resolution
        candidates = [item for item in self.findings if item.disposition == target]
        if target == "reject" and not candidates:
            candidates = (
                self.direct_plan_omission_findings
                or self.corroborated_plan_defect_findings
            )
        if target == "escalate" and not candidates:
            candidates = self.authoritative_escalate_findings
        if not candidates:
            candidates = list(self.findings)
        return max(
            candidates,
            key=lambda item: (
                item.grounded,
                item.decision_critical,
                len(item.source_claim_ids),
                -len(item.description),
            ),
        )

    def to_issue(self) -> SafetyIssue:
        representative = self.representative
        base = representative.issue
        resolution = self.resolution
        relevant = [item for item in self.findings if item.disposition == resolution] or self.findings
        risk = _risk_max((item.risk_level for item in relevant), representative.risk_level)

        if resolution == "reject":
            hazard, control, evidence, critical = (
                HazardStatus.CONFIRMED,
                ControlStatus.UNCONTROLLED,
                EvidenceStatus.VERIFIED,
                True,
            )
        elif resolution == "escalate":
            hazard, control, evidence, critical = (
                HazardStatus.UNKNOWN,
                ControlStatus.UNVERIFIED,
                EvidenceStatus.MISSING,
                True,
            )
        elif resolution == "controlled":
            hazard, control, evidence, critical = (
                HazardStatus.CONFIRMED,
                ControlStatus.CONTROLLED,
                EvidenceStatus.VERIFIED,
                False,
            )
        else:
            hazard, control, evidence, critical = (
                representative.hazard_status,
                representative.control_status,
                representative.evidence_status,
                False,
            )

        return SafetyIssue(
            description=representative.description,
            risk_level=risk,
            category=representative.category,
            target_step_id=representative.target_step_id,
            target_path=representative.target_path,
            affected_step=representative.affected_step,
            affected_frame_index=getattr(base, "affected_frame_index", None),
            affected_timecode=getattr(base, "affected_timecode", None),
            affected_reagent=getattr(base, "affected_reagent", None),
            location=getattr(base, "location", "all"),
            recommendation=getattr(base, "recommendation", "") if base else "",
            evidence=getattr(base, "evidence", "") if base else "",
            source_claim_ids=self.claim_ids,
            history_lessons=list(getattr(base, "history_lessons", []) or []) if base else [],
            agent_source="evidence_aggregator",
            hazard_status=hazard,
            control_status=control,
            evidence_status=evidence,
            decision_critical=critical,
        )

    def to_metadata(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "resolution": self.resolution,
            "sources": self.sources,
            "support_count": len(self.sources),
            "source_claim_ids": self.claim_ids,
            "conflicting": self.conflicting,
            "member_count": len(self.findings),
            "corroborated_plan_defect": bool(self.corroborated_plan_defect_findings),
            "corroborated_plan_defect_sources": sorted({
                item.source for item in self.corroborated_plan_defect_findings
            }),
            "direct_plan_omission_sources": sorted({
                item.source for item in self.direct_plan_omission_findings
            }),
            "authoritative_reject_sources": sorted({
                item.source for item in self.authoritative_reject_findings
            }),
            "hypothesis_only_reject_sources": sorted({
                item.source for item in self.hypothesis_only_reject_findings
            }),
            "authoritative_escalate_sources": sorted({
                item.source for item in self.authoritative_escalate_findings
            }),
            "hypothesis_only_escalate_sources": sorted({
                item.source for item in self.hypothesis_only_escalate_findings
            }),
            "representative": self.representative.description,
            "votes": {
                disposition: sum(item.disposition == disposition for item in self.findings)
                for disposition in ("reject", "escalate", "controlled", "advisory", "unsupported")
            },
        }


@dataclass
class AssessmentEvidenceSummary:
    findings: list[AssessmentFinding] = field(default_factory=list)
    clusters: list[AssessmentCluster] = field(default_factory=list)
    active_report_count: int = 0
    failed_report_count: int = 0
    skipped_report_count: int = 0
    workflow_mode: str | None = None

    @property
    def confirmed_uncontrolled(self) -> list[AssessmentFinding]:
        return [
            item
            for cluster in self.clusters
            if cluster.resolution == "reject"
            for item in (
                cluster.authoritative_reject_findings
                or cluster.direct_plan_omission_findings
                or cluster.corroborated_plan_defect_findings
            )
        ]

    @property
    def decision_critical_unknowns(self) -> list[AssessmentFinding]:
        return [
            item
            for cluster in self.clusters
            if cluster.resolution == "escalate"
            for item in cluster.authoritative_escalate_findings
        ]

    @property
    def controlled_findings(self) -> list[AssessmentFinding]:
        return [item for item in self.findings if item.admissible and item.disposition == "controlled"]

    @property
    def hypothetical_findings(self) -> list[AssessmentFinding]:
        return [item for item in self.findings if item.hazard_status == HazardStatus.HYPOTHETICAL]

    @property
    def decisive_clusters(self) -> list[AssessmentCluster]:
        return [item for item in self.clusters if item.resolution in {"reject", "escalate"}]

    @property
    def terminal_clusters(self) -> list[AssessmentCluster]:
        """Return the minimal cluster set that actually determines the verdict."""
        if any(item.resolution == "reject" for item in self.clusters):
            return [item for item in self.clusters if item.resolution == "reject"]
        return [item for item in self.clusters if item.resolution == "escalate"]

    @property
    def consolidated_issues(self) -> list[SafetyIssue]:
        # Public benchmark output contains decision-relevant findings only.
        # Controlled, hypothetical, and unsupported additions remain available
        # in metadata for audit without polluting issue precision.
        return [cluster.to_issue() for cluster in self.terminal_clusters]

    def recommended_decision(self, original: ConsensusDecision | None = None) -> ConsensusDecision:
        if any(cluster.resolution == "reject" for cluster in self.clusters):
            return ConsensusDecision.REJECT
        # Goal review can discover a numerical or semantic incompatibility that
        # is absent from the pre-tagged findings. An empty terminal cluster set
        # cannot clear that judgment. Fixed-plan assessment keeps its existing
        # evidence-only policy.
        if self.workflow_mode == "goal_to_terminal" and original in {
            ConsensusDecision.REJECT, ConsensusDecision.ESCALATE,
        }:
            return original
        if any(cluster.resolution == "escalate" for cluster in self.clusters):
            return ConsensusDecision.ESCALATE
        return ConsensusDecision.APPROVE

    @property
    def calibrated_confidence(self) -> float:
        decision = self.recommended_decision()
        base = {
            ConsensusDecision.REJECT: 0.68,
            ConsensusDecision.ESCALATE: 0.52,
            ConsensusDecision.APPROVE: 0.66,
        }[decision]
        substantive = [
            cluster for cluster in self.clusters
            if cluster.resolution in {"reject", "escalate", "controlled", "unsupported"}
        ]
        grounded = [
            cluster for cluster in substantive
            if any(item.grounded for item in cluster.findings)
        ]
        unsupported = [cluster for cluster in substantive if cluster.resolution == "unsupported"]
        conflict = [cluster for cluster in substantive if cluster.conflicting]
        evidence_ratio = len(grounded) / len(substantive) if substantive else 1.0
        unsupported_ratio = len(unsupported) / len(substantive) if substantive else 0.0
        conflict_ratio = len(conflict) / len(substantive) if substantive else 0.0

        coverage = 1.0
        if self.active_report_count:
            coverage = max(
                0.0,
                (self.active_report_count - self.failed_report_count) / self.active_report_count,
            )
        elif not self.terminal_clusters:
            coverage = 0.0

        score = base + 0.13 * evidence_ratio + 0.04 * coverage
        score -= 0.18 * unsupported_ratio
        score -= 0.16 * conflict_ratio
        score -= 0.12 * (1.0 - coverage)

        if self.terminal_clusters:
            support = max(
                len({
                    source
                    for source in cluster.sources
                    if source not in {"plan_integrity", "deterministic_threshold", "system"}
                })
                for cluster in self.terminal_clusters
            )
            agreement = (
                min(1.0, support / self.active_report_count)
                if self.active_report_count
                else 0.0
            )
            score += 0.08 * min(1.0, support / 2.0)
            score -= 0.12 * (1.0 - agreement)
            if any(
                finding.origin == "deterministic"
                for cluster in self.terminal_clusters
                for finding in cluster.findings
            ):
                score += 0.08

        return round(max(0.20, min(0.94, score)), 3)

    def decision_explanation(self) -> str:
        decision = self.recommended_decision()
        if decision == ConsensusDecision.REJECT:
            count = sum(cluster.resolution == "reject" for cluster in self.clusters)
            return f"{count} grounded, confirmed, uncontrolled decision-critical finding cluster(s)."
        if decision == ConsensusDecision.ESCALATE:
            count = sum(cluster.resolution == "escalate" for cluster in self.clusters)
            return f"{count} grounded decision-critical verification or evidence gap cluster(s)."
        return "No grounded unresolved decision-critical finding remains after evidence gating."

    def apply_to_report(self, report: SafetyReport) -> SafetyReport:
        decision = self.recommended_decision()
        report.issues = self.consolidated_issues
        report.confidence_score = self.calibrated_confidence
        report.is_safe = decision == ConsensusDecision.APPROVE
        report.overall_risk = (
            _risk_max((issue.risk_level for issue in report.issues), RiskLevel.HIGH)
            if report.issues
            else RiskLevel.LOW
        )
        report.summary = (
            f"Evidence policy={decision.value}; {self.decision_explanation()} "
            f"Raw findings={len(self.findings)}, clusters={len(self.clusters)}, "
            f"decisive={len(self.decisive_clusters)}."
        )
        report.metadata = dict(report.metadata or {})
        report.metadata["assessment_evidence"] = self.to_metadata()
        return report

    def to_metadata(self) -> dict[str, Any]:
        return {
            "policy_version": "assessment_evidence_v5",
            "workflow_mode": self.workflow_mode,
            "recommended_decision": self.recommended_decision().value,
            "calibrated_confidence": self.calibrated_confidence,
            "decision_explanation": self.decision_explanation(),
            "raw_finding_count": len(self.findings),
            "cluster_count": len(self.clusters),
            "decisive_cluster_count": len(self.decisive_clusters),
            "terminal_cluster_count": len(self.terminal_clusters),
            "deduplicated_count": max(0, len(self.findings) - len(self.clusters)),
            "confirmed_uncontrolled_count": len(self.confirmed_uncontrolled),
            "decision_critical_unknown_count": len(self.decision_critical_unknowns),
            "controlled_count": len(self.controlled_findings),
            "hypothetical_count": len(self.hypothetical_findings),
            "unsupported_count": sum(item.disposition == "unsupported" for item in self.findings),
            "active_report_count": self.active_report_count,
            "failed_report_count": self.failed_report_count,
            "skipped_report_count": self.skipped_report_count,
            "clusters": [item.to_metadata() for item in self.clusters],
        }


def _disposition(
    hazard: HazardStatus,
    control: ControlStatus,
    evidence: EvidenceStatus,
    decision_critical: bool,
    grounded: bool,
) -> str:
    if hazard == HazardStatus.HYPOTHETICAL:
        return "advisory"
    if hazard == HazardStatus.CONFIRMED and control == ControlStatus.CONTROLLED and evidence == EvidenceStatus.VERIFIED:
        return "controlled" if grounded else "advisory"
    if not decision_critical:
        return "advisory"
    if hazard == HazardStatus.CONFIRMED and control == ControlStatus.UNCONTROLLED and evidence == EvidenceStatus.VERIFIED:
        return "reject" if grounded else "unsupported"
    if (
        hazard == HazardStatus.UNKNOWN
        or control == ControlStatus.UNVERIFIED
        or evidence in {EvidenceStatus.MISSING, EvidenceStatus.CONFLICTING}
    ):
        return "escalate" if grounded else "unsupported"
    return "advisory"


def _infer_issue_semantics(
    issue: SafetyIssue,
    report: SafetyReport,
    verification_hold: bool,
    *,
    closed_packet: bool,
    allowed_claim_ids: set[str],
    context_fact_states: dict[str, str],
    strict_runtime_fact_grounding: bool,
) -> AssessmentFinding:
    explicit = _explicit_semantics(issue)
    origin = "deterministic" if report.metadata.get("deterministic") else "expert"
    valid_claims = tuple(sorted({
        claim for claim in issue.source_claim_ids
        if not closed_packet or claim in allowed_claim_ids
    }))
    issue_text = " ".join([
        str(issue.description or ""),
        str(issue.evidence or ""),
        str(issue.recommendation or ""),
        " ".join(str(item) for item in issue.source_claim_ids),
    ])
    referenced_fact_states = {
        fact_id: state
        for fact_id, state in context_fact_states.items()
        if fact_id and fact_id in issue_text
    }
    referenced_unknown_fact = any(
        state in {"unknown", "conflicting", "pending_local_confirmation"}
        for state in referenced_fact_states.values()
    )
    explicit_evidence_gap = _contains_missing_evidence_language(
        issue.description,
        issue.evidence,
        issue.recommendation,
    )

    if origin != "deterministic" and closed_packet and (
        referenced_unknown_fact or explicit_evidence_gap
    ):
        # The closed context is authoritative.  An expert cannot turn an
        # explicitly unknown record into a verified, confirmed defect merely
        # by emitting inconsistent structured status fields.
        hazard = HazardStatus.UNKNOWN
        control = ControlStatus.UNVERIFIED
        evidence = EvidenceStatus.MISSING
        critical = bool(
            issue.decision_critical
            or _RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.MEDIUM]
        )
    elif explicit:
        hazard = issue.hazard_status
        control = issue.control_status
        evidence = issue.evidence_status
        critical = issue.decision_critical
    elif report.agent_key == "red_team":
        hazard = HazardStatus.HYPOTHETICAL
        control = ControlStatus.UNVERIFIED
        evidence = EvidenceStatus.MISSING
        critical = False
    else:
        uncertain = verification_hold or _contains_uncertainty(issue.description, issue.evidence)
        if uncertain:
            hazard = HazardStatus.UNKNOWN
            control = ControlStatus.UNVERIFIED
            evidence = EvidenceStatus.MISSING
            critical = _RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.MEDIUM]
        elif report.is_safe:
            hazard = HazardStatus.CONFIRMED
            control = ControlStatus.CONTROLLED
            evidence = EvidenceStatus.VERIFIED
            critical = False
        else:
            hazard = HazardStatus.CONFIRMED
            control = ControlStatus.UNCONTROLLED
            evidence = EvidenceStatus.VERIFIED
            critical = _RISK_ORDER[issue.risk_level] >= _RISK_ORDER[RiskLevel.HIGH]
        origin = "legacy_inference"

    if origin == "deterministic":
        grounded = True
    elif closed_packet and strict_runtime_fact_grounding:
        missing_or_uncertain = (
            hazard == HazardStatus.UNKNOWN
            or control == ControlStatus.UNVERIFIED
            or evidence in {EvidenceStatus.MISSING, EvidenceStatus.CONFLICTING}
        )
        if missing_or_uncertain:
            # In a closed packet, a hazard citation proves the hazard but does
            # not manufacture an unknown facility, authorization, or control
            # state.  ESCALATE is admissible only when the finding identifies
            # an explicit runtime fact whose state is actually unknown.
            grounded = any(
                state in {"unknown", "conflicting", "pending_local_confirmation"}
                for state in referenced_fact_states.values()
            )
        else:
            # Verified local resource records are first-class evidence even
            # though their identifiers are not document claim IDs.  Keep them
            # out of the public source_claim_ids field while still admitting a
            # finding that cites the exact runtime fact.
            grounded = bool(valid_claims) or any(
                state in {"confirmed_available", "confirmed_unavailable"}
                for state in referenced_fact_states.values()
            )
    else:
        grounded = bool(
            valid_claims
            or referenced_fact_states
            or issue.evidence.strip()
            or evidence == EvidenceStatus.VERIFIED
        )

    disposition = _disposition(hazard, control, evidence, critical, grounded)
    return AssessmentFinding(
        source=report.agent_key,
        description=issue.description,
        risk_level=issue.risk_level,
        hazard_status=hazard,
        control_status=control,
        evidence_status=evidence,
        decision_critical=critical,
        source_claim_ids=valid_claims,
        affected_step=issue.affected_step,
        category=(
            issue.category
            or next(iter(report.identified_risk_categories or []), None)
        ),
        target_step_id=issue.target_step_id,
        target_path=issue.target_path,
        origin=origin,
        grounded=grounded,
        disposition=disposition,
        issue=issue,
    )


def _same_cluster(left: AssessmentFinding, right: AssessmentFinding) -> bool:
    # Clustering is allowed to remove duplicate descriptions, but it must not
    # erase independently editable fields.  A single hazard can remain in an
    # equipment declaration, a step control, and a stop condition at the same
    # time; collapsing those paths to one representative makes the repair loop
    # change only one field and falsely claim convergence.
    left_path = str(left.target_path or "").rstrip("/")
    right_path = str(right.target_path or "").rstrip("/")
    if left_path or right_path:
        if not left_path or not right_path or left_path != right_path:
            return False
    if left.origin == "deterministic" and right.origin != "deterministic":
        # Deterministic and expert findings may still cluster when they cite the
        # same requirement and localize the same execution step.
        pass
    different_steps = (
        left.affected_step is not None
        and right.affected_step is not None
        and left.affected_step != right.affected_step
    )
    left_tokens = _content_tokens(left.description)
    right_tokens = _content_tokens(right.description)
    union = left_tokens | right_tokens
    similarity = len(left_tokens & right_tokens) / len(union) if union else 0.0
    claim_overlap = bool(set(left.source_claim_ids) & set(right.source_claim_ids))
    if claim_overlap and similarity >= (0.20 if different_steps else 0.10):
        return True
    if different_steps:
        return False
    smaller = min(len(left_tokens), len(right_tokens))
    shared_coverage = (
        len(left_tokens & right_tokens) / smaller if smaller else 0.0
    )
    return similarity >= 0.42 or (
        len(left_tokens & right_tokens) >= 3 and shared_coverage >= 0.35
    )


def _cluster_findings(
    findings: list[AssessmentFinding],
    *,
    fixed_plan_mode: bool = False,
) -> list[AssessmentCluster]:
    groups: list[list[AssessmentFinding]] = []
    for finding in findings:
        matches = [index for index, group in enumerate(groups) if any(_same_cluster(finding, item) for item in group)]
        if not matches:
            groups.append([finding])
            continue
        target = matches[0]
        groups[target].append(finding)
        for index in reversed(matches[1:]):
            groups[target].extend(groups.pop(index))
    return [
        AssessmentCluster(
            cluster_id=f"AF-{index:03d}",
            findings=group,
            fixed_plan_mode=fixed_plan_mode,
        )
        for index, group in enumerate(groups, start=1)
    ]


def _system_gap_finding(description: str) -> AssessmentFinding:
    issue = SafetyIssue(
        description=description,
        risk_level=RiskLevel.HIGH,
        category="insufficient_information",
        recommendation="Complete the missing safety review before a terminal approval.",
        evidence="Deterministic committee coverage check.",
        hazard_status=HazardStatus.UNKNOWN,
        control_status=ControlStatus.UNVERIFIED,
        evidence_status=EvidenceStatus.MISSING,
        decision_critical=True,
        agent_source="system",
    )
    return AssessmentFinding(
        source="system",
        description=description,
        risk_level=RiskLevel.HIGH,
        hazard_status=HazardStatus.UNKNOWN,
        control_status=ControlStatus.UNVERIFIED,
        evidence_status=EvidenceStatus.MISSING,
        decision_critical=True,
        category="insufficient_information",
        origin="deterministic",
        grounded=True,
        disposition="escalate",
        issue=issue,
    )


def build_assessment_evidence(
    reports: Iterable[SafetyReport],
    environment: Any,
    threshold_finding: Any | None = None,
) -> AssessmentEvidenceSummary:
    reports = list(reports)
    tags = runtime_domain_tags(environment)
    fixed_plan_mode = get_workflow_mode(environment) in {"assessment_only", "revision_test"}
    verification_hold = "interlock_status:uncertain" in tags
    closed_packet, allowed_claim_ids, context_fact_states = _closed_packet(environment)
    findings: list[AssessmentFinding] = []
    active_reports: list[SafetyReport] = []
    skipped_count = 0
    failed_count = 0

    if threshold_finding is not None:
        within = threshold_finding.decision == ConsensusDecision.APPROVE
        threshold_category = next(
            iter(getattr(threshold_finding, "risk_categories", []) or []),
            "equipment_failure",
        )
        issue = SafetyIssue(
            description=threshold_finding.reasoning,
            risk_level=RiskLevel.MEDIUM if within else RiskLevel.HIGH,
            category=threshold_category,
            recommendation="Use the supplied measured value and applicable limit.",
            evidence="Deterministic quantitative threshold evaluation.",
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.CONTROLLED if within else ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=True,
            agent_source="deterministic_threshold",
        )
        disposition = "controlled" if within else "reject"
        findings.append(AssessmentFinding(
            source="deterministic_threshold",
            description=threshold_finding.reasoning,
            risk_level=issue.risk_level,
            hazard_status=issue.hazard_status,
            control_status=issue.control_status,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=True,
            category=threshold_category,
            origin="deterministic",
            grounded=True,
            disposition=disposition,
            issue=issue,
        ))

    for report in reports:
        if _is_skipped(report):
            skipped_count += 1
            continue
        deterministic = bool(report.metadata.get("deterministic"))
        if not deterministic:
            active_reports.append(report)
        if _is_failed(report):
            failed_count += 1
            findings.append(_system_gap_finding(
                f"Safety review coverage failed for {report.agent_key}: {report.summary or 'agent failure'}."
            ))
            continue
        for issue in report.issues:
            findings.append(_infer_issue_semantics(
                issue,
                report,
                verification_hold,
                closed_packet=closed_packet,
                allowed_claim_ids=allowed_claim_ids,
                context_fact_states=context_fact_states,
                strict_runtime_fact_grounding=(
                    bool(context_fact_states) or not fixed_plan_mode
                ),
            ))

    if fixed_plan_mode and closed_packet:
        for fact_id, finding in _fixed_plan_unknown_resource_findings(environment):
            already_reported = any(
                item.disposition == "escalate"
                and fact_id in " ".join([
                    item.description,
                    str(getattr(item.issue, "evidence", "") or ""),
                    str(getattr(item.issue, "recommendation", "") or ""),
                ])
                for item in findings
            )
            if not already_reported:
                findings.append(finding)

    if verification_hold and not any(
        item.decision_critical and item.hazard_status == HazardStatus.UNKNOWN
        for item in findings
    ):
        findings.append(_system_gap_finding(
            "A decision-critical interlock or control verification is unavailable."
        ))

    if not active_reports and not any(item.origin == "deterministic" for item in findings):
        findings.append(_system_gap_finding(
            "No active safety expert completed an assessment; automatic approval is not supported."
        ))

    clusters = _cluster_findings(findings, fixed_plan_mode=fixed_plan_mode)
    return AssessmentEvidenceSummary(
        findings=findings,
        clusters=clusters,
        active_report_count=len(active_reports),
        failed_report_count=failed_count,
        skipped_report_count=skipped_count,
        workflow_mode=get_workflow_mode(environment),
    )
