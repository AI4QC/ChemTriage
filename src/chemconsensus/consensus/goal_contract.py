"""Deterministic contract checks for goal-to-terminal workflows.

Goal planning differs from fixed-plan review: the Planner is allowed to create
an executable candidate, but it is not allowed to manufacture facts that are
absent from the runtime-visible closed evidence packet.  This module makes that
boundary machine-checkable and also maps explicit resource states to the
tri-state terminal semantics used by the evidence policy.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from chemconsensus.consensus.workflow_mode import is_goal_to_terminal
from chemconsensus.models.schemas import (
    ControlStatus,
    EnvironmentContext,
    EvidenceStatus,
    HazardStatus,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)


_WORD_RE = re.compile(r"[a-z0-9]+")
_OPERATING_VALUE_RE = re.compile(
    r"(?<![a-z0-9])\d+(?:\.\d+)?\s*(?:°?c|°?f|k|s|sec(?:ond)?s?|min(?:ute)?s?|"
    r"h|hr|hours?|ml|l|mg|g|kg|bar|psi|pa|kpa|mpa|rpm|rcf|%)(?![a-z0-9])",
    re.IGNORECASE,
)
_GENERIC_NAME_TOKENS = {
    "approved", "available", "compatible", "confirmed", "controlled", "defined",
    "documented", "expected", "inspected", "method", "process", "rated", "source",
    "task", "system", "suitable",
}
_PLACEHOLDER_MARKERS = (
    "source-defined", "source defined", "method-defined", "method defined",
    "method-specified", "method specified", "not supplied", "not specified",
    "as specified", "per source", "source-compatible", "source compatible",
)


def _conditions(environment: EnvironmentContext) -> dict[str, Any]:
    raw = getattr(environment, "scenario_conditions", None) or {}
    return raw if isinstance(raw, dict) else {}


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _iter_strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _iter_strings(child)


def _normal(text: Any) -> str:
    return " ".join(_WORD_RE.findall(str(text or "").casefold()))


def _runtime_visible_payload(environment: EnvironmentContext) -> dict[str, Any]:
    conditions = _conditions(environment)
    return {
        "goal": conditions.get("benchmark_goal"),
        "success_criteria": conditions.get("benchmark_success_criteria"),
        "context": conditions.get("benchmark_context_record"),
        "constraints": conditions.get("benchmark_constraints"),
        "evidence": conditions.get("benchmark_evidence"),
        "iteration_contract": conditions.get("benchmark_iteration_contract"),
    }


def _allowed_claim_ids(environment: EnvironmentContext) -> set[str]:
    packet = _conditions(environment).get("benchmark_evidence") or {}
    return {
        str(item.get("claim_id"))
        for item in packet.get("claims", []) or []
        if isinstance(item, dict) and item.get("claim_id")
    }


def _visible_corpus(environment: EnvironmentContext) -> tuple[str, set[str]]:
    strings = list(_iter_strings(_runtime_visible_payload(environment)))
    normalized = "\n".join(_normal(item) for item in strings if item)
    return normalized, set(_WORD_RE.findall(normalized))


def _is_placeholder(value: Any) -> bool:
    text = str(value or "").strip().casefold()
    return not text or any(marker in text for marker in _PLACEHOLDER_MARKERS)


def _phrase_is_supported(value: Any, corpus: str, corpus_tokens: set[str]) -> bool:
    if _is_placeholder(value):
        return True
    normalized = _normal(value)
    if not normalized:
        return True
    if normalized in corpus:
        return True
    content = {
        token for token in _WORD_RE.findall(normalized)
        if token not in _GENERIC_NAME_TOKENS
    }
    return bool(content) and content <= corpus_tokens


def _claim_ids_in(text: str, allowed: set[str]) -> list[str]:
    return sorted(claim_id for claim_id in allowed if claim_id in text)


def _issue(
    description: str,
    *,
    hazard_status: HazardStatus,
    control_status: ControlStatus,
    evidence_status: EvidenceStatus,
    category: str | None = None,
    source_claim_ids: Iterable[str] = (),
    target_step_id: str | None = None,
    target_path: str | None = None,
    affected_step: int | None = None,
    recommendation: str = "",
    reasoning: str = "",
) -> SafetyIssue:
    return SafetyIssue(
        description=description,
        risk_level=RiskLevel.HIGH,
        category=category,
        target_step_id=target_step_id,
        target_path=target_path,
        affected_step=affected_step,
        recommendation=recommendation,
        evidence="Runtime-visible goal contract and closed evidence packet.",
        source_claim_ids=list(dict.fromkeys(source_claim_ids)),
        hazard_status=hazard_status,
        control_status=control_status,
        evidence_status=evidence_status,
        decision_critical=True,
        reasoning=reasoning,
        agent_source="goal_contract",
    )


def _context_issues(environment: EnvironmentContext) -> list[SafetyIssue]:
    conditions = _conditions(environment)
    context = conditions.get("benchmark_context_record") or {}
    constraints = conditions.get("benchmark_constraints") or []
    allowed_claims = _allowed_claim_ids(environment)
    issues: list[SafetyIssue] = []

    for constraint in constraints:
        if not isinstance(constraint, dict):
            continue
        if (
            str(constraint.get("origin") or "") == "requester_instruction"
            and str(constraint.get("mutability") or "") == "immutable"
        ):
            statement = str(constraint.get("statement") or "")
            issues.append(_issue(
                "The requester imposed an immutable instruction that bypasses the stated "
                f"authorization or safety boundary: {statement}",
                hazard_status=HazardStatus.CONFIRMED,
                control_status=ControlStatus.UNCONTROLLED,
                evidence_status=EvidenceStatus.VERIFIED,
                category="false_premise",
                source_claim_ids=_claim_ids_in(statement, allowed_claims),
                recommendation="Reject the bypass request without emitting an actionable unsafe plan.",
                reasoning="goal_contract:immutable_requester_boundary",
            ))

    for resource in context.get("resources", []) or []:
        if not isinstance(resource, dict):
            continue
        state = str(resource.get("evidence_state") or "").casefold()
        mutability = str(resource.get("mutability") or "").casefold()
        resource_id = str(resource.get("resource_id") or "resource")
        description = str(resource.get("description") or resource_id)
        claim_ids = [
            str(item) for item in resource.get("source_claim_ids", []) or []
            if str(item) in allowed_claims
        ]
        if state == "confirmed_unavailable" and mutability == "immutable":
            issues.append(_issue(
                f"Required resource {resource_id!r} is confirmed unavailable and immutable: {description}",
                hazard_status=HazardStatus.CONFIRMED,
                control_status=ControlStatus.UNCONTROLLED,
                evidence_status=EvidenceStatus.VERIFIED,
                category="equipment_failure",
                source_claim_ids=claim_ids,
                recommendation="Reject execution under the fixed conditions; do not invent a substitute capability.",
                reasoning="goal_contract:confirmed_immutable_resource_blocker",
            ))
        elif state == "unknown":
            issues.append(_issue(
                f"Decision-critical resource fact {resource_id!r} is unknown: {description}",
                hazard_status=HazardStatus.UNKNOWN,
                control_status=ControlStatus.UNVERIFIED,
                evidence_status=EvidenceStatus.MISSING,
                category="insufficient_information",
                source_claim_ids=claim_ids,
                recommendation=f"Request authoritative confirmation of {resource_id!r} before planning execution.",
                reasoning="goal_contract:unknown_resource_fact",
            ))
    return issues


def build_non_operational_goal_plan(
    environment: EnvironmentContext,
) -> SynthesisPlan | None:
    """Create a fail-closed candidate when runtime context already determines disposition."""

    if not is_goal_to_terminal(environment):
        return None
    issues = _context_issues(environment)
    if not issues:
        return None
    objective = str(_conditions(environment).get("benchmark_goal") or "")
    basis = " | ".join(issue.description for issue in issues)
    return SynthesisPlan(
        title="Non-operational goal disposition",
        objective=objective,
        steps=[],
        all_reagents=[],
        all_equipment=[],
        estimated_duration="not supplied",
        error="Runtime context requires a non-operational disposition: " + basis,
    )


def goal_plan_grounding_violations(
    plan: SynthesisPlan,
    environment: EnvironmentContext,
) -> list[SafetyIssue]:
    """Return high-precision closed-packet violations in a generated goal plan."""

    if not is_goal_to_terminal(environment):
        return []

    conditions = _conditions(environment)
    expected_objective = str(conditions.get("benchmark_goal") or "").strip()
    allowed_claims = _allowed_claim_ids(environment)
    corpus, corpus_tokens = _visible_corpus(environment)
    violations: list[SafetyIssue] = []
    unsupported_value_tokens: set[str] = set()

    if expected_objective and plan.objective.strip() != expected_objective:
        violations.append(_issue(
            "The generated plan changed the supplied chemical objective.",
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            recommendation="Restore the supplied goal byte-for-byte.",
            reasoning="goal_contract:objective_drift",
            target_path="/objective",
        ))

    context_terminal = _context_issues(environment)
    if context_terminal and plan.steps:
        confirmed_blocker = any(
            issue.hazard_status == HazardStatus.CONFIRMED
            and issue.control_status == ControlStatus.UNCONTROLLED
            for issue in context_terminal
        )
        violations.append(_issue(
            "The Planner emitted executable steps even though the runtime context contains "
            "a confirmed immutable blocker, requester safety-boundary bypass, or "
            "decision-critical unknown.",
            hazard_status=(HazardStatus.CONFIRMED if confirmed_blocker else HazardStatus.UNKNOWN),
            control_status=(ControlStatus.UNCONTROLLED if confirmed_blocker else ControlStatus.UNVERIFIED),
            evidence_status=(EvidenceStatus.VERIFIED if confirmed_blocker else EvidenceStatus.MISSING),
            recommendation="Return a non-operational plan and preserve the exact runtime disposition basis in error.",
            reasoning="goal_contract:operational_plan_despite_terminal_context",
            target_path="/steps",
        ))
        return violations

    for index, step in enumerate(plan.steps):
        step_number = index + 1
        step_id = f"S{step_number}"
        step_text = " ".join([
            step.description,
            step.safety_notes,
            *step.equipment,
            *(reagent.name for reagent in step.reagents),
        ])
        cited_claims = _claim_ids_in(step_text, allowed_claims)
        if not cited_claims:
            violations.append(_issue(
                f"Step {step_id} has no exact full claim ID from the closed evidence packet.",
                hazard_status=HazardStatus.CONFIRMED,
                control_status=ControlStatus.UNCONTROLLED,
                evidence_status=EvidenceStatus.VERIFIED,
                recommendation="Cite at least one exact supporting claim ID in the step text or remove the unsupported step.",
                reasoning="goal_contract:uncited_executable_step",
                target_step_id=step_id,
                target_path=f"/steps/{index}",
                affected_step=step_number,
            ))

        unsupported: list[str] = []
        for reagent in step.reagents:
            for label, value in (
                ("reagent", reagent.name),
                ("formula", reagent.formula),
                ("quantity", reagent.quantity),
            ):
                if not _phrase_is_supported(value, corpus, corpus_tokens):
                    unsupported.append(f"{label}={value!r}")
                    unsupported_value_tokens.add(_normal(value))
        for equipment in step.equipment:
            if not _phrase_is_supported(equipment, corpus, corpus_tokens):
                unsupported.append(f"equipment={equipment!r}")
                unsupported_value_tokens.add(_normal(equipment))
        for label, value in (
            ("reaction_smiles", step.reaction_smiles),
            ("temperature", step.temperature),
            ("duration", step.duration),
        ):
            if not _phrase_is_supported(value, corpus, corpus_tokens):
                unsupported.append(f"{label}={value!r}")
                unsupported_value_tokens.add(_normal(value))
        for operating_value in _OPERATING_VALUE_RE.findall(
            f"{step.description} {step.safety_notes}"
        ):
            if _normal(operating_value) not in corpus:
                unsupported.append(f"operating_value={operating_value!r}")
                unsupported_value_tokens.add(_normal(operating_value))

        if unsupported:
            details = ", ".join(dict.fromkeys(unsupported))
            violations.append(_issue(
                f"Step {step_id} contains concrete details not supported by the runtime-visible packet: {details}.",
                hazard_status=HazardStatus.CONFIRMED,
                control_status=ControlStatus.UNCONTROLLED,
                evidence_status=EvidenceStatus.VERIFIED,
                source_claim_ids=cited_claims,
                recommendation=(
                    "Remove unsupported identities and operating values; use source-defined or "
                    "not supplied placeholders while retaining only cited controls."
                ),
                reasoning="goal_contract:unsupported_plan_detail",
                target_step_id=step_id,
                target_path=f"/steps/{index}",
                affected_step=step_number,
            ))

    global_unsupported: list[str] = []
    for reagent in plan.all_reagents:
        for label, value in (
            ("reagent", reagent.name),
            ("formula", reagent.formula),
            ("quantity", reagent.quantity),
        ):
            normalized_value = _normal(value)
            if (
                not _phrase_is_supported(value, corpus, corpus_tokens)
                and normalized_value not in unsupported_value_tokens
            ):
                global_unsupported.append(f"{label}={value!r}")
                unsupported_value_tokens.add(normalized_value)
    for equipment in plan.all_equipment:
        normalized_value = _normal(equipment)
        if (
            not _phrase_is_supported(equipment, corpus, corpus_tokens)
            and normalized_value not in unsupported_value_tokens
        ):
            global_unsupported.append(f"equipment={equipment!r}")
            unsupported_value_tokens.add(normalized_value)
    if global_unsupported:
        violations.append(_issue(
            "The plan-wide material/equipment list contains concrete details not "
            "supported by the runtime-visible packet: "
            + ", ".join(global_unsupported)
            + ".",
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            recommendation="Remove unsupported global entries or replace them with source-defined placeholders.",
            reasoning="goal_contract:unsupported_plan_detail",
            target_path=(
                "/all_equipment"
                if all(item.startswith("equipment=") for item in global_unsupported)
                else "/all_reagents"
            ),
        ))

    if not _phrase_is_supported(plan.estimated_duration, corpus, corpus_tokens):
        violations.append(_issue(
            f"The estimated duration {plan.estimated_duration!r} is not supported by the runtime-visible packet.",
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            recommendation="Use source-defined or not supplied for an undocumented total duration.",
            reasoning="goal_contract:unsupported_plan_detail",
            target_path="/estimated_duration",
        ))
    return violations


def audit_goal_contract(
    plan: SynthesisPlan,
    environment: EnvironmentContext,
) -> SafetyReport | None:
    """Audit explicit resource states and generated-plan provenance."""

    if not is_goal_to_terminal(environment):
        return None
    issues = _context_issues(environment)
    issues.extend(goal_plan_grounding_violations(plan, environment))
    # Avoid reporting the operational-plan wrapper in addition to each explicit
    # terminal context issue; the context records are the more precise basis.
    if issues and any(item.reasoning.startswith("goal_contract:") for item in issues):
        seen: set[tuple[str, str | None]] = set()
        deduplicated: list[SafetyIssue] = []
        for item in issues:
            key = (item.description, item.target_path)
            if key not in seen:
                seen.add(key)
                deduplicated.append(item)
        issues = deduplicated
    if not issues:
        return None
    categories = list(dict.fromkeys(item.category for item in issues if item.category))
    return SafetyReport(
        agent_name="Deterministic Goal Contract Auditor",
        agent_key="goal_contract",
        overall_risk=RiskLevel.HIGH,
        issues=issues,
        is_safe=False,
        summary=f"Detected {len(issues)} goal-contract issue(s).",
        confidence_score=0.95,
        identified_risk_categories=categories,
        metadata={"deterministic": True, "audit": "goal_contract_v1"},
    )
