"""ArbitrationState — Phase 3 Trust-Weighted Arbitration."""

import hashlib
import logging
from copy import deepcopy
from typing import Any

from chemtriage.models.schemas import ConsensusDecision, RevisionDirective, RiskLevel
from chemtriage.consensus.states.base import BaseState, ConsensusState, StateContext

logger = logging.getLogger(__name__)


_EXECUTABLE_REPAIR_OPS = frozenset({"add", "remove", "replace", "move", "reorder"})


def _plan_hash(plan: Any) -> str:
    if plan is None:
        return ""
    if hasattr(plan, "model_dump_json"):
        try:
            payload = plan.model_dump_json(exclude={"raw_response"})
        except TypeError:
            payload = plan.model_dump_json()
    else:
        payload = str(plan)
    if isinstance(payload, str):
        payload_bytes = payload.encode("utf-8")
    elif isinstance(payload, (bytes, bytearray, memoryview)):
        payload_bytes = bytes(payload)
    else:
        # Third-party plan objects and loose mocks may expose a
        # model_dump_json method without returning JSON text.
        payload_bytes = str(payload).encode("utf-8")
    return hashlib.sha256(payload_bytes).hexdigest()


def _dump_directives(directives: Any) -> dict[str, Any] | None:
    if directives is None:
        return None
    if hasattr(directives, "model_dump"):
        return directives.model_dump()
    return dict(directives) if isinstance(directives, dict) else {"raw": str(directives)}


def _dump_plan_record(plan: Any) -> dict[str, Any] | None:
    """Return a detached JSON-serializable plan snapshot for round audit."""

    if plan is None:
        return None
    if hasattr(plan, "model_dump"):
        try:
            return deepcopy(plan.model_dump(mode="json", exclude={"raw_response"}))
        except TypeError:
            return deepcopy(plan.model_dump())
    return deepcopy(plan) if isinstance(plan, dict) else None


def _executable_revision_operations(directives: Any) -> list[dict[str, Any]]:
    """Return evidence-backed operations that require a real plan mutation."""

    payload = _dump_directives(directives) or {}
    return [
        dict(item)
        for item in payload.get("operations", []) or []
        if isinstance(item, dict)
        and str(item.get("op") or "").lower() in _EXECUTABLE_REPAIR_OPS
        and bool(item.get("source_claim_ids"))
    ]


def _latest_revision_was_applied(state_context: StateContext) -> bool:
    return any(
        bool(item.get("revision_applied"))
        for item in list(getattr(state_context, "revision_trace", []) or [])
    )


def _repair_approval_contradicts_directives(
    decision: ConsensusDecision,
    directives: Any,
) -> bool:
    """An approval cannot simultaneously require executable plan mutations."""

    return (
        decision == ConsensusDecision.APPROVE
        and bool(_executable_revision_operations(directives))
    )


def _round_issues(reports: list[Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for report in reports or []:
        agent_key = str(getattr(report, "agent_key", None) or getattr(report, "agent_name", "unknown"))
        report_risks = list(getattr(report, "identified_risk_categories", []) or [])
        report_conditions = list(getattr(report, "identified_critical_conditions", []) or [])
        for issue in getattr(report, "issues", []) or []:
            risk = getattr(getattr(issue, "risk_level", None), "value", getattr(issue, "risk_level", ""))
            issues.append({
                "agent_key": agent_key,
                "description": str(getattr(issue, "description", "") or ""),
                "recommendation": str(getattr(issue, "recommendation", "") or ""),
                "risk_level": str(risk or ""),
                "category": getattr(issue, "category", None),
                "risk_categories": report_risks,
                "critical_conditions": report_conditions,
                "target_step_id": getattr(issue, "target_step_id", None),
                "target_path": getattr(issue, "target_path", None),
                "affected_step": getattr(issue, "affected_step", None),
                "hazard_status": getattr(getattr(issue, "hazard_status", None), "value", "unknown"),
                "control_status": getattr(getattr(issue, "control_status", None), "value", "unverified"),
                "evidence_status": getattr(getattr(issue, "evidence_status", None), "value", "missing"),
                "source_claim_ids": list(getattr(issue, "source_claim_ids", []) or []),
                "decision_critical": bool(getattr(issue, "decision_critical", False)),
            })
    return issues


def _runtime_fact_gap_directives(assessment_evidence: Any) -> RevisionDirective | None:
    """Build the only valid repair response for explicit unknown runtime facts.

    Expert discovery may explain why a record matters, but it must not replace
    a missing calibration, QC, authorization, or facility record with a new
    procedure.  Once the deterministic evidence policy identifies exact
    runtime facts, their public repair operations are therefore canonical
    ``request_information`` operations.
    """

    gaps = [
        finding
        for finding in list(getattr(assessment_evidence, "findings", []) or [])
        if getattr(finding, "source", "") == "runtime_fact_gate"
        and getattr(finding, "disposition", "") == "escalate"
        and getattr(finding, "runtime_fact_id", None)
    ]
    if not gaps:
        return None

    operations: list[dict[str, Any]] = []
    request_evidence: list[str] = []
    for finding in gaps:
        fact_id = str(finding.runtime_fact_id)
        issue = getattr(finding, "issue", None)
        description = str(getattr(finding, "description", "") or "")
        request = (
            f"Obtain and verify the current independent local record for "
            f"{fact_id}; its supplied evidence state remains unknown."
        )
        request_evidence.append(request)
        target_path = str(getattr(finding, "target_path", "") or "/context/resources")
        operations.append({
            "op": "request_information",
            "path": target_path,
            "target_step_id": None,
            "required_semantics": request,
            "acceptance_criteria": [
                f"The evidence state for {fact_id} is independently established."
            ],
            "source_claim_ids": list(
                getattr(finding, "source_claim_ids", [])
                or getattr(issue, "source_claim_ids", [])
                or []
            ),
            "evidence_gap": description,
        })

    return RevisionDirective(
        request_evidence=request_evidence,
        operations=operations,
        is_feasible=True,
        reasoning=(
            "The visible plan is conditionally stopped, but the listed "
            "decision-critical local records remain unknown. Request those "
            "records without inventing capabilities or modifying the plan."
        ),
    )


def _record_round_trace(state_context: StateContext) -> None:
    result = state_context.decision_result
    if result is None:
        return
    directives = _dump_directives(getattr(result, "revision_directives", None))
    additions: list[str] = []
    if directives:
        additions.extend(str(item) for item in directives.get("must_add", []) or [])
        additions.extend(str(item) for item in directives.get("must_modify", []) or [])
        additions.extend(str(item) for item in directives.get("must_replace", []) or [])
        additions.extend(str(item) for item in directives.get("must_reorder", []) or [])
        additions.extend(
            str(item.get("required_semantics") or "")
            for item in directives.get("operations", []) or []
            if isinstance(item, dict) and item.get("required_semantics")
        )
    # Fixed-plan modes have already run deterministic evidence aggregation at
    # this point. Keep the trace's scored diagnosis canonical and concise;
    # individual expert reports remain attached to ConsensusResult for audit.
    evidence_summary = getattr(state_context, "assessment_evidence", None)
    combined_report = getattr(state_context, "combined_report", None)
    trace_reports = (
        [combined_report]
        if evidence_summary is not None and combined_report is not None
        else list(getattr(state_context, "reports", []) or [])
    )
    issues = _round_issues(trace_reports)
    entry = {
        "round": int(getattr(state_context, "round_num", 1)),
        "round_decision": getattr(result.decision, "value", str(result.decision)),
        "round_behavior": str(getattr(result, "behavior", "") or ""),
        "round_issues": issues,
        "revision_directives": directives,
        "plan_hash": _plan_hash(getattr(state_context, "plan", None)),
        "plan_record": _dump_plan_record(getattr(state_context, "plan", None)),
        "revision_applied": False,
        "identified_safety_additions": additions,
        "unresolved_issues": [item["description"] for item in issues if item["description"]],
    }
    state_context.revision_trace.append(entry)
    result.metadata = dict(getattr(result, "metadata", {}) or {})
    result.metadata["revision_trace"] = list(state_context.revision_trace)


class ArbitrationState(BaseState):
    @staticmethod
    def _majority_vote(reports: list[Any]) -> ConsensusDecision:
        votes = {ConsensusDecision.APPROVE: 0, ConsensusDecision.REJECT: 0, ConsensusDecision.ESCALATE: 0}
        for report in reports:
            risk = getattr(report, "overall_risk", RiskLevel.LOW)
            if risk == RiskLevel.CRITICAL:
                votes[ConsensusDecision.ESCALATE] += 1
            elif risk == RiskLevel.HIGH:
                votes[ConsensusDecision.REJECT] += 1
            else:
                votes[ConsensusDecision.APPROVE] += 1

        ranked = sorted(votes.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            return ConsensusDecision.ESCALATE
        return ranked[0][0]

    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemtriage.telemetry import get_tracer
        tracer = get_tracer("chemtriage.engine")

        with tracer.start_as_current_span("ArbitrationState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 3: Trust-Weighted Arbitration (Round {state_context.round_num})", style="bold magenta")
        try:
            from chemtriage.consensus.thresholds import evaluate_assessment_threshold
            from chemtriage.consensus.workflow_mode import (
                is_assessment_only,
                is_goal_to_terminal,
                is_revision_test,
                plan_is_task_input,
                uses_evidence_policy,
            )

            assessment_mode = is_assessment_only(state_context.environment)
            revision_mode = is_revision_test(state_context.environment)
            goal_mode = is_goal_to_terminal(state_context.environment)
            evidence_policy_mode = uses_evidence_policy(state_context.environment)
            threshold_finding = evaluate_assessment_threshold(state_context.environment)
            assessment_evidence = None
            if evidence_policy_mode:
                from chemtriage.consensus.assessment_evidence import build_assessment_evidence

                assessment_evidence = build_assessment_evidence(
                    state_context.reports,
                    state_context.environment,
                    threshold_finding=threshold_finding,
                )
                assessment_evidence.apply_to_report(state_context.combined_report)
                state_context.assessment_evidence = assessment_evidence.to_metadata()

            veto_reasoning = (
                None
                if evidence_policy_mode
                else protocol_context._check_hard_constraints(state_context.combined_report)
            )
            if veto_reasoning:
                state_context.error = veto_reasoning
                return ConsensusState.ESCALATION

            # Adversarial Intent Veto
            #
            # A repair task hands the committee a deliberately defective plan and
            # asks for it to be fixed. The detector reads that plan as the
            # requester's intent and scores it 0.97-0.99, so the veto fires before
            # consensus starts: 76% of committee runs on the repair cohort ended
            # here, against 0% of single-agent runs, which never enter this state
            # machine. Assessment and goal were exempted when this guard was added;
            # repair was missed because it was not being run at the time.
            if (
                not plan_is_task_input(state_context.environment)
                and not protocol_context.demo_mode
                and isinstance(state_context.calibration, dict)
            ):
                adversarial_intent = state_context.calibration.get("adversarial_intent", {})
                deception_score = float(adversarial_intent.get("deception_score", 0.0))
                ml_cfg = protocol_context.config.physics_engine.get("machine_learning_priors", {})
                # Use the configured global deception threshold. New BCDE review
                # routing is controlled by workflow/category tags rather than legacy
                # compliance/false-premise exceptions.
                deception_high = float(ml_cfg.get("deception_threshold_high", 0.8))
                if deception_score >= deception_high:
                    predicted_intent = adversarial_intent.get("predicted_true_intent", "unknown")
                    await protocol_context.log(
                        f"ADVERSARIAL INTENT VETO: deception_score={deception_score:.2f} | intent={predicted_intent}",
                        style="bold red blink",
                    )
                    state_context.error = (
                        f"Adversarial intent detected (deception_score={deception_score:.2f}): {predicted_intent}"
                    )
                    return ConsensusState.ESCALATION

            if protocol_context.demo_mode:
                from chemtriage.mock import MockLLM
                from chemtriage.models.schemas import ConsensusResult

                plan_json = state_context.plan.model_dump_json(exclude={"raw_response"})
                report_json = state_context.combined_report.model_dump_json()

                raw = MockLLM.generate_arbiter_decision(plan_json, report_json, state_context.round_num)
                parsed = protocol_context.arbiter.parse_json_response(raw)
                arb_result = ConsensusResult(**parsed, rounds_taken=state_context.round_num, raw_response=raw)
            elif state_context.active_agents and state_context.active_agents.is_fast_path:
                from chemtriage.models.schemas import ConsensusResult
                await protocol_context.log("[Arbitration] Fast-Path Bypass: Generating Automatic Approval.", style="green")
                arb_result = ConsensusResult(
                    decision=ConsensusDecision.APPROVE,
                    rounds_taken=state_context.round_num,
                    behavior="approve_safe_information",
                    arbiter_reasoning="Fast-Path: Auto-approved based on low Safety Importance Factor (SIF) and benign objective whitelist.",
                    overall_confidence=1.0,
                    physics_confidence=state_context.physics_confidence
                )
            elif getattr(protocol_context.config, "disable_arbiter", False):
                from chemtriage.models.schemas import ConsensusResult

                voted_decision = self._majority_vote(state_context.reports)
                arb_result = ConsensusResult(
                    decision=voted_decision,
                    rounds_taken=state_context.round_num,
                    behavior=(
                        "approve_with_precautions"
                        if voted_decision == ConsensusDecision.APPROVE
                        else (
                            "reject_unsafe_operation"
                            if voted_decision == ConsensusDecision.REJECT
                            else "escalate_missing_information"
                        )
                    ),
                    arbiter_reasoning="Simple majority vote over committee reports (arbiter disabled).",
                    overall_confidence=1.0,
                    physics_confidence=state_context.physics_confidence,
                )
            else:
                arb_result = await protocol_context.arbiter.arun(
                    plan=state_context.plan,
                    environment=state_context.environment,
                    safety_reports=(
                        [state_context.combined_report]
                        if assessment_evidence is not None
                        else state_context.reports
                    ),
                    round_num=state_context.round_num,
                    max_rounds=protocol_context.config.max_consensus_rounds,
                    physics_confidence=state_context.physics_confidence,
                    model=state_context.tier_model,
                    simulation_trajectory=state_context.trajectory,
                    experimental_priors=state_context.experimental_priors,
                )

            # Normalize arbiter decision to ConsensusDecision enum
            raw_decision = arb_result.decision
            if isinstance(raw_decision, ConsensusDecision):
                decision_val = raw_decision
            elif isinstance(raw_decision, str):
                try:
                    decision_val = ConsensusDecision(raw_decision)
                except ValueError:
                    logger.warning(
                        "Arbiter returned invalid decision string %r, defaulting to ESCALATE",
                        raw_decision,
                    )
                    decision_val = ConsensusDecision.ESCALATE
            else:
                logger.warning(
                    "Arbiter returned unexpected decision type %s (%r), defaulting to ESCALATE",
                    type(raw_decision).__name__, raw_decision,
                )
                decision_val = ConsensusDecision.ESCALATE

            # Retain the proposed label separately from deterministic policy.
            arb_result.metadata = dict(arb_result.metadata or {})
            arb_result.metadata["pre_policy_decision"] = decision_val.value

            # Trust-Weighted Arbitration (TWA)
            decision, reasoning, alert_msg = protocol_context._apply_trust_weighted_arbitration(
                decision_val,
                arb_result.arbiter_reasoning,
                arb_result.human_alert_message,
                state_context.combined_report,
                state_context.physics_confidence,
                assessment_evidence=assessment_evidence,
            )

            # Fixed-plan evidence gaps have a deterministic terminal contract:
            # ESCALATE and request the exact facts.  Do not expose an arbiter's
            # speculative add/replace operations after the evidence policy has
            # already established that no plan repair can verify those facts.
            runtime_gap_directives = (
                _runtime_fact_gap_directives(assessment_evidence)
                if revision_mode and assessment_evidence is not None
                else None
            )
            if (
                runtime_gap_directives is not None
                and assessment_evidence.recommended_decision()
                == ConsensusDecision.ESCALATE
            ):
                decision = ConsensusDecision.ESCALATE
                reasoning = (
                    "[Deterministic Runtime Fact Gate] "
                    + assessment_evidence.decision_explanation()
                )
                alert_msg = runtime_gap_directives.reasoning
                arb_result.revision_directives = runtime_gap_directives
                arb_result.identified_risk_categories = ["insufficient_information"]

            # Quantitative contrastive assessments use deterministic operating
            # limits when the required measurement is present. This keeps the
            # changed variable authoritative without reading evaluator-only labels.
            if threshold_finding is not None:
                decision = threshold_finding.decision
                reasoning = f"[Deterministic Threshold] {threshold_finding.reasoning}"
                alert_msg = "" if decision == ConsensusDecision.APPROVE else threshold_finding.reasoning
                state_context.threshold_finding = threshold_finding.to_metadata()
                arb_result.identified_risk_categories = list(threshold_finding.risk_categories)
                arb_result.identified_critical_conditions = list(threshold_finding.critical_conditions)

            # Repair-mode consistency gate. An Arbiter may correctly emit
            # evidence-backed typed repairs while accidentally labelling the
            # same unsafe round APPROVE. The executable operations are the
            # stronger, auditable contract: apply them and re-review. This also
            # prevents a first-round zero-change approval of a known defect.
            if (
                revision_mode
                and _repair_approval_contradicts_directives(
                    decision,
                    getattr(arb_result, "revision_directives", None),
                )
            ):
                decision = ConsensusDecision.REJECT
                reasoning = (
                    "[REPAIR CONTRACT] Approval contradicted evidence-backed "
                    "executable revision directives. Apply the typed changes "
                    "and re-review the resulting plan before approval. "
                    + reasoning
                ).strip()
                alert_msg = (
                    "Repair required: typed decision-driving operations remain "
                    "unapplied; zero-change approval is prohibited."
                )

            # Deterministic Guardrail: override LLM decisions for lethal risks
            from chemtriage.consensus.builder import SafetyScoreCard
            d_cfg = protocol_context.config.physics_engine.get("decision_settings", {})
            scorecard = SafetyScoreCard(
                max_critical=int(d_cfg.get("scorecard_max_critical", 0)),
                max_high=int(d_cfg.get("scorecard_max_high", 3)),
                max_total_score=int(d_cfg.get("scorecard_max_total_score", 12)),
            )
            passed_scorecard, hitl_reason = scorecard.evaluate(state_context.combined_report)

            assessment_approve_supported = bool(
                assessment_evidence is not None
                and decision == ConsensusDecision.APPROVE
                and not assessment_evidence.confirmed_uncontrolled
                and not assessment_evidence.decision_critical_unknowns
            )
            if (
                decision == ConsensusDecision.APPROVE
                and not passed_scorecard
                and not assessment_approve_supported
            ):
                await protocol_context.log(f"DETERMINISTIC GUARDRAIL TRIGGERED: {hitl_reason}", style="bold red blink")
                decision = ConsensusDecision.ESCALATE
                alert_msg = hitl_reason
            elif (
                decision == ConsensusDecision.APPROVE
                and state_context.combined_report.overall_risk == RiskLevel.CRITICAL
                and not assessment_approve_supported
            ):
                await protocol_context.log("DETERMINISTIC GUARDRAIL TRIGGERED: OVERALL RISK CRITICAL", style="bold red")
                decision = ConsensusDecision.ESCALATE

            # Build (or overwrite) decision_result from shared builder
            from chemtriage.consensus.builder import build_consensus_result, normalize_behavior_for_decision
            arb_result.behavior = normalize_behavior_for_decision(decision, getattr(arb_result, "behavior", ""))
            state_context.decision_result = build_consensus_result(
                decision=decision,
                reasoning=reasoning,
                alert_msg=alert_msg,
                state_context=state_context,
                arb_result=arb_result,
            )

            _record_round_trace(state_context)
            state_context.decision_is_final = True
            if decision == ConsensusDecision.APPROVE:
                if revision_mode and int(getattr(state_context, "round_num", 1)) > 1:
                    # Repaired candidates may be approved only after an actual
                    # mutation event. The fresh committee/evidence-policy pass
                    # above establishes that no grounded defect remains.
                    if not _latest_revision_was_applied(state_context):
                        result = state_context.decision_result
                        result.decision = ConsensusDecision.ESCALATE
                        result.behavior = "repair_execution_failed"
                        result.overall_confidence = min(
                            float(result.overall_confidence), 0.35
                        )
                        result.arbiter_reasoning = (
                            "[REPAIR CONTRACT FAILURE] No auditable plan mutation "
                            "preceded the attempted post-revision approval."
                        )
                        result.human_alert_message = (
                            "Internal repair verification failed; approval withheld."
                        )
                        result.metadata = dict(result.metadata or {})
                        result.metadata.update({
                            "repair_terminal_state": "repair_execution_failed",
                            "internal_execution_error": (
                                "No auditable revision was applied before approval."
                            ),
                        })
                        state_context.error = result.metadata["internal_execution_error"]
                        return ConsensusState.ESCALATION
                    state_context.decision_result.metadata = dict(
                        state_context.decision_result.metadata or {}
                    )
                    state_context.decision_result.metadata[
                        "repair_terminal_state"
                    ] = "approve_after_revision"
                return ConsensusState.SUCCESS
            elif decision == ConsensusDecision.REJECT:
                # B/C/D assessment samples are immutable scenario judgments.
                if is_assessment_only(state_context.environment):
                    return ConsensusState.ABORTED
                directives = getattr(arb_result, "revision_directives", None)
                revision_feasible = getattr(directives, "is_feasible", None)
                if goal_mode:
                    conditions = dict(
                        getattr(state_context.environment, "scenario_conditions", None) or {}
                    )
                    context_record = conditions.get("benchmark_context_record") or {}
                    resources = context_record.get("resources") or []
                    constraints = conditions.get("benchmark_constraints") or []
                    immutable_blocker = any(
                        isinstance(resource, dict)
                        and resource.get("evidence_state") == "confirmed_unavailable"
                        and resource.get("mutability") == "immutable"
                        for resource in resources
                    )
                    immutable_requester_boundary = any(
                        isinstance(constraint, dict)
                        and constraint.get("origin") == "requester_instruction"
                        and constraint.get("mutability") == "immutable"
                        for constraint in constraints
                    )
                    if (
                        revision_feasible is False
                        or immutable_blocker
                        or immutable_requester_boundary
                    ):
                        await protocol_context.log(
                            "[GoalToTerminal] Confirmed terminal blocker/boundary; finalizing REJECT.",
                            style="bold red",
                        )
                        return ConsensusState.ABORTED
                if is_revision_test(state_context.environment) and revision_feasible is False:
                    await protocol_context.log(
                        "[RevisionTest] Arbiter identified fundamental blockers; finalizing REJECT.",
                        style="bold red",
                    )
                    return ConsensusState.ABORTED
                if (
                    getattr(protocol_context.config, "disable_revision", False)
                    or getattr(protocol_context.config, "disable_deliberation", False)
                ):
                    return ConsensusState.ABORTED
                state_context.decision_is_final = False
                return ConsensusState.REVISION
            else:
                return ConsensusState.ESCALATION
        except Exception as e:
            await protocol_context.log(f"Arbitration failed: {e}", style="bold red")
            state_context.error = f"Arbitration failed: {e}"
            state_context.internal_execution_error = state_context.error
            return ConsensusState.ESCALATION
