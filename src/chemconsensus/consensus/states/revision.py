"""RevisionState — Phase 4 plan revision with deadlock detection."""

import hashlib
import logging
from typing import Any

from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult, RiskLevel
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext
from chemconsensus.consensus.states.arbitration import _dump_plan_record

logger = logging.getLogger(__name__)


def _mark_revision_applied(
    state_context: StateContext,
    *,
    previous_plan_hash: str,
    revised_plan_hash: str,
    revised_plan: Any = None,
    operations: list[dict[str, Any]] | None = None,
) -> None:
    """Attach the actual revision event to the preceding arbitration round."""
    trace = list(getattr(state_context, "revision_trace", []) or [])
    target = trace[-1] if trace else None
    if target is None:
        target = {
            "round": max(int(getattr(state_context, "round_num", 2)) - 1, 1),
            "round_decision": "reject",
            "round_behavior": "reject_unsafe_operation",
            "round_issues": [],
            "revision_directives": None,
            "plan_hash": previous_plan_hash,
            "plan_record": _dump_plan_record(getattr(state_context, "plan", None)),
            "identified_safety_additions": [],
            "unresolved_issues": [],
        }
        trace.append(target)
    target["revision_applied"] = previous_plan_hash != revised_plan_hash
    target["revised_plan_hash"] = revised_plan_hash
    target["revised_plan_record"] = _dump_plan_record(revised_plan)
    target["revision_target_round"] = int(getattr(state_context, "round_num", 2))
    if operations is not None:
        target["applied_operations"] = list(operations)
        target["identified_safety_additions"] = [
            str(item.get("required_semantics") or "")
            for item in operations
            if item.get("op") in {"add", "replace", "move", "reorder"}
            and item.get("required_semantics")
        ]
    state_context.revision_trace = trace
    result = getattr(state_context, "decision_result", None)
    if result is not None:
        result.metadata = dict(getattr(result, "metadata", {}) or {})
        result.metadata["revision_trace"] = list(trace)


class RevisionState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("RevisionState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 4: Plan Revision (Round {state_context.round_num})", style="bold yellow")
        try:
            # Workflow guard: immutable B/C/D assessments must never be revised.
            from chemconsensus.consensus.workflow_mode import (
                get_workflow_mode, is_assessment_only, is_revision_test,
            )
            workflow_mode = get_workflow_mode(state_context.environment)
            goal_mode = workflow_mode == "goal_to_terminal"
            if is_assessment_only(state_context.environment):
                await protocol_context.log(
                    "[AssessmentOnly] Revision bypassed; preserving the original REJECT decision.",
                    style="bold cyan",
                )
                state_context.decision_is_final = True
                return ConsensusState.ABORTED

            if is_revision_test(state_context.environment):
                directives = getattr(state_context.decision_result, "revision_directives", None)
                if getattr(directives, "is_feasible", None) is False:
                    await protocol_context.log(
                        "[RevisionTest] Fundamental blockers make revision infeasible; preserving REJECT.",
                        style="bold red",
                    )
                    state_context.decision_is_final = True
                    return ConsensusState.ABORTED

            state_context.round_num += 1
            if state_context.round_num > protocol_context.config.max_consensus_rounds:
                return self._handle_max_rounds_exceeded(state_context, protocol_context)

            # P2-B: Inject diagnostic context from prior tool failures
            diagnostic_context = ""
            try:
                from chemconsensus.consensus.retry_policy import get_diagnostic_registry
                registry = get_diagnostic_registry()
                diagnostic_context = registry.format_for_prompt()
            except Exception:
                pass  # Non-critical

            # Revision logic
            if protocol_context.demo_mode:
                revised_plan = protocol_context._mock_revised_plan(state_context.instruction)
            else:
                revision_kwargs: dict = {
                    "previous_plan": state_context.plan,
                    "safety_report": state_context.combined_report,
                    "revision_directive": state_context.decision_result.revision_directives if state_context.decision_result else None,
                    "environment": state_context.environment,
                    "model": state_context.tier_model,
                    "provider": state_context.tier_provider,
                }
                revision_kwargs["workflow_mode"] = workflow_mode
                revision_kwargs["deterministic_issues"] = [
                    {
                        "description": str(getattr(issue, "description", "") or ""),
                        "reasoning": str(getattr(issue, "reasoning", "") or ""),
                        "target_path": getattr(issue, "target_path", None),
                        "target_step_id": getattr(issue, "target_step_id", None),
                        "affected_step": getattr(issue, "affected_step", None),
                        "recommendation": str(
                            getattr(issue, "recommendation", "") or ""
                        ),
                        "evidence": str(getattr(issue, "evidence", "") or ""),
                        "source_claim_ids": list(
                            getattr(issue, "source_claim_ids", []) or []
                        ),
                    }
                    for report in (state_context.reports or [])
                    if bool((getattr(report, "metadata", None) or {}).get("deterministic"))
                    for issue in (getattr(report, "issues", None) or [])
                ]
                if diagnostic_context:
                    revision_kwargs["diagnostic_context"] = diagnostic_context
                revised_plan = await protocol_context.planner.arevise(**revision_kwargs)
            previous_plan = state_context.plan
            revision_payload = dict(getattr(revised_plan, "revision_payload", None) or {})
            revision_terminal_state = str(revision_payload.get("terminal_state") or "revised").lower()
            revision_operations = list(revision_payload.get("operations") or [])

            if revision_terminal_state in {"insufficient_evidence", "nonrepairable"}:
                previous_plan_str = (
                    previous_plan.model_dump_json(exclude={"raw_response"})
                    if hasattr(previous_plan, "model_dump_json")
                    else str(previous_plan)
                )
                previous_plan_hash = hashlib.sha256(str(previous_plan_str).encode()).hexdigest()
                _mark_revision_applied(
                    state_context,
                    previous_plan_hash=previous_plan_hash,
                    revised_plan_hash=previous_plan_hash,
                    revised_plan=None,
                    operations=revision_operations,
                )
                result = state_context.decision_result or ConsensusResult(
                    decision=ConsensusDecision.REJECT,
                    rounds_taken=max(state_context.round_num - 1, 1),
                )
                result.final_plan = previous_plan
                result.rounds_taken = max(state_context.round_num - 1, 1)
                payload_reasoning = str(revision_payload.get("reasoning") or "").strip()
                if payload_reasoning:
                    result.arbiter_reasoning = (
                        f"{result.arbiter_reasoning}\n[Structured revision] {payload_reasoning}"
                    ).strip()
                if revision_terminal_state == "nonrepairable":
                    result.decision = ConsensusDecision.REJECT
                    result.behavior = "reject_unsafe_operation"
                    directives = getattr(result, "revision_directives", None)
                    if directives is not None:
                        directives.is_feasible = False
                        if payload_reasoning and payload_reasoning not in directives.fundamental_blockers:
                            directives.fundamental_blockers.append(payload_reasoning)
                    terminal_state = ConsensusState.ABORTED
                else:
                    result.decision = ConsensusDecision.ESCALATE
                    result.behavior = "escalate_missing_information"
                    result.data_gaps = [
                        str(item.get("required_semantics") or "")
                        for item in revision_operations
                        if item.get("op") == "request_information"
                        and item.get("required_semantics")
                    ]
                    terminal_state = ConsensusState.ESCALATION
                result.metadata = dict(getattr(result, "metadata", {}) or {})
                result.metadata["revision_trace"] = list(state_context.revision_trace)
                result.metadata["repair_terminal_state"] = revision_terminal_state
                state_context.decision_result = result
                state_context.decision_is_final = True
                return terminal_state

            state_context.plan = revised_plan
            if revision_payload:
                revised_context = revision_payload.get("context_record")
                revised_record = revision_payload.get("plan_record")
                if isinstance(revised_context, dict) and isinstance(revised_record, dict):
                    current_conditions = dict(
                        getattr(state_context.environment, "scenario_conditions", None) or {}
                    )
                    reserved = {
                        key: value
                        for key, value in current_conditions.items()
                        if key.startswith("benchmark_")
                    }
                    reserved["benchmark_context_record"] = revised_context
                    reserved["benchmark_plan_record"] = revised_record
                    state_context.environment.scenario_conditions = {
                        **revised_context,
                        **reserved,
                    }
                    facility = revised_context.get("facility", {})
                    if isinstance(facility, dict):
                        hood = facility.get("hood", facility.get("hf_hood"))
                        state_context.environment.fume_hood_status = (
                            "operational" if hood is True
                            else "unavailable" if hood is False
                            else "unknown"
                        )
                        state_context.environment.glovebox_available = bool(
                            facility.get("glovebox", False)
                        )

            # A goal revision must satisfy the deterministic closed-evidence
            # contract before another full committee round is purchased. Focused
            # local repair receives only the remaining machine-audited defects,
            # rather than regenerating the plan or asking every expert to report
            # the same prerequisite/order/closeout failure again.
            if goal_mode and not protocol_context.demo_mode:
                from chemconsensus.consensus.goal_contract import (
                    audit_goal_contract,
                    goal_plan_contract_violations,
                )
                from chemconsensus.consensus.states.planning import (
                    _goal_issue_records,
                    _record_goal_planning_attempt,
                )

                max_local_repairs = int(
                    getattr(protocol_context.config, "max_linter_retries", 2)
                )
                for local_attempt in range(max_local_repairs + 1):
                    contract_violations = goal_plan_contract_violations(
                        state_context.plan,
                        state_context.environment,
                    )
                    _record_goal_planning_attempt(
                        state_context,
                        attempt=len(state_context.goal_planning_trace) + 1,
                        plan=state_context.plan,
                        issues=contract_violations,
                        accepted=not contract_violations,
                        stage=f"round_{state_context.round_num}_revision_contract",
                    )
                    if not contract_violations:
                        state_context.goal_grounding_violations = []
                        break

                    state_context.goal_grounding_violations = [
                        issue.model_dump(mode="json") for issue in contract_violations
                    ]
                    if local_attempt >= max_local_repairs:
                        await protocol_context.log(
                            "Goal revision contract retries exhausted; only now returning "
                            "the unresolved candidate to committee review.",
                            style="bold red",
                        )
                        break

                    contract_report = audit_goal_contract(
                        state_context.plan,
                        state_context.environment,
                    )
                    if contract_report is None:
                        break
                    await protocol_context.log(
                        "Goal revision still violates the deterministic contract; "
                        "performing focused local repair before committee re-review.",
                        style="bold yellow",
                    )
                    state_context.plan = await protocol_context.planner.arevise(
                        previous_plan=state_context.plan,
                        safety_report=contract_report,
                        revision_directive=None,
                        environment=state_context.environment,
                        model=state_context.tier_model,
                        provider=state_context.tier_provider,
                        workflow_mode="goal_to_terminal",
                        deterministic_issues=_goal_issue_records(
                            list(contract_report.issues or [])
                        ),
                    )

                final_revision_payload = dict(
                    getattr(state_context.plan, "revision_payload", None) or {}
                )
                if final_revision_payload:
                    revision_payload = final_revision_payload
                    revision_operations = list(
                        final_revision_payload.get("operations") or []
                    )

            plan_str = state_context.plan.model_dump_json(exclude={"raw_response"}) if hasattr(state_context.plan, "model_dump_json") else str(state_context.plan)
            plan_hash = hashlib.sha256(plan_str.encode()).hexdigest()
            previous_plan_str = previous_plan.model_dump_json(exclude={"raw_response"}) if hasattr(previous_plan, "model_dump_json") else str(previous_plan)
            previous_plan_hash = hashlib.sha256(str(previous_plan_str).encode()).hexdigest()

            if hasattr(state_context, "plan_history_hashes"):
                if previous_plan_str:
                    state_context.plan_history_hashes.add(previous_plan_hash)
                if plan_hash in state_context.plan_history_hashes:
                    await protocol_context.log("DEADLOCK DETECTED: Plan hash repeated. Escalating to prevent infinite loop.", style="bold red")
                    state_context.error = "Consensus deadlock: same plan generated twice."
                    return ConsensusState.ESCALATION
                state_context.plan_history_hashes.add(plan_hash)
            else:
                state_context.plan_history_hashes = {plan_hash}

            _mark_revision_applied(
                state_context,
                previous_plan_hash=previous_plan_hash,
                revised_plan_hash=plan_hash,
                revised_plan=state_context.plan,
                operations=revision_operations,
            )

            # ── Auto-Compact: run full pipeline before next review round ──
            if getattr(protocol_context.config, "auto_compact_enabled", False):
                try:
                    from chemconsensus.consensus.auto_compact import (
                        ContextCompactor, AlertLevel,
                    )
                    compactor = ContextCompactor(protocol_context.config)
                    target_model = (
                        state_context.tier_model
                        or protocol_context.config.safety_model
                    )
                    level = compactor.check_pressure(state_context, model=target_model)
                    if level in (AlertLevel.COMPRESS, AlertLevel.BLOCKING):
                        style = "bold red" if level == AlertLevel.BLOCKING else "yellow"
                        await protocol_context.log(
                            f"[AutoCompact] Pressure {level.value} — running pipeline.",
                            style=style,
                        )
                        result = await compactor.run_pipeline(
                            state_context, model=target_model,
                            round_num=state_context.round_num,
                        )
                        await protocol_context.log(
                            f"[AutoCompact] {result.tokens_before} → {result.tokens_after} tokens. "
                            f"Layers: {', '.join(result.layers_applied)}.",
                            style="green",
                        )
                        # Post-compact cleanup: invalidate stale caches
                        if getattr(protocol_context.config, "post_compact_cleanup_enabled", True):
                            try:
                                from chemconsensus.consensus.post_compact_cleanup import run_post_compact_cleanup
                                cleaned = run_post_compact_cleanup(state_context, is_full_compact=True)
                                if cleaned:
                                    await protocol_context.log(
                                        f"[PostCompact] Cleared: {', '.join(cleaned)}",
                                        style="dim",
                                    )
                            except Exception:
                                pass
                    elif level == AlertLevel.WARNING:
                        await protocol_context.log(
                            "[AutoCompact] Context pressure at WARNING level — monitoring.",
                            style="dim",
                        )
                except Exception as compact_exc:
                    logger.warning("Auto-compact skipped: %s", compact_exc)

            return ConsensusState.REVIEW
        except Exception as e:
            logger.exception("Plan revision failed")
            state_context.error = f"Revision failed: {e}"
            state_context.internal_execution_error = state_context.error
            result = state_context.decision_result or ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=max(int(getattr(state_context, "round_num", 1)), 1),
            )
            result.decision = ConsensusDecision.ESCALATE
            # This is an execution failure, not a missing scientific fact.  The
            # distinct behavior/metadata lets every caller fail closed without
            # inventing an evidence gap or scoring the outcome as a chemistry
            # judgment.
            result.behavior = "repair_execution_failed"
            result.overall_confidence = min(
                float(getattr(result, "overall_confidence", 1.0)), 0.25
            )
            result.arbiter_reasoning = state_context.error
            result.human_alert_message = (
                "Internal structured repair execution failed; no chemical "
                "evidence request has been inferred and approval is withheld."
            )
            result.data_gaps = []
            result.metadata = dict(getattr(result, "metadata", {}) or {})
            result.metadata.update({
                "revision_trace": list(state_context.revision_trace),
                "repair_terminal_state": "repair_execution_failed",
                "internal_execution_error": state_context.error,
            })
            state_context.decision_result = result
            state_context.decision_is_final = True
            return ConsensusState.ESCALATION

    def _handle_max_rounds_exceeded(self, state_context: StateContext, protocol_context: Any) -> ConsensusState:
        """Risk-stratified response when consensus fails to converge within max rounds.

        Tier 3 (SIF >= 0.85): auto-reject — missing consensus on high-risk synthesis is itself
        a danger signal. Type II error (missing a hazard) outweighs Type I (blocking a safe run).

        Tier 2 (0.3 <= SIF < 0.85): escalate to human with a structured disagreement summary so
        reviewers can make an informed decision quickly.

        Tier 1/0 (SIF < 0.3): approve with a monitoring flag — over-blocking benign experiments
        destroys usability without meaningful safety gain.
        """
        from chemconsensus.consensus.builder import build_consensus_result
        from chemconsensus.consensus.workflow_mode import is_revision_test

        rounds = int(protocol_context.config.max_consensus_rounds)
        disagreement_points, data_gaps = self._build_escalation_summary(
            state_context.reports
        )

        def finalize(
            decision: ConsensusDecision,
            reasoning: str,
            alert_message: str,
            confidence_cap: float,
        ) -> ConsensusResult:
            result = build_consensus_result(
                decision=decision,
                reasoning=reasoning,
                alert_msg=alert_message,
                state_context=state_context,
                arb_result=state_context.decision_result,
            )
            # ``round_num`` has already been incremented to probe the next
            # revision.  It is not a completed review round.
            result.rounds_taken = rounds
            result.disagreement_points = list(disagreement_points)
            result.data_gaps = list(data_gaps)
            result.overall_confidence = min(
                float(result.overall_confidence),
                confidence_cap,
            )
            result.metadata = dict(result.metadata or {})
            result.metadata.update({
                "terminal_reason": "max_rounds",
                "max_rounds_exceeded": True,
                "configured_max_rounds": rounds,
            })
            state_context.decision_result = result
            state_context.decision_is_final = True
            return result

        if is_revision_test(state_context.environment):
            previous_reasoning = getattr(
                state_context.decision_result,
                "arbiter_reasoning",
                "",
            )
            reasoning = (
                f"{previous_reasoning}\n"
                f"Maximum repair rounds ({rounds}) reached "
                "with unresolved safety defects; approval is prohibited."
            ).strip()
            result = finalize(
                ConsensusDecision.REJECT,
                reasoning,
                "REPAIR TEST AUTO-REJECT | Maximum repair rounds exhausted.",
                0.65,
            )
            result.metadata["revision_trace"] = list(state_context.revision_trace)
            result.metadata["repair_terminal_state"] = "reject_after_max_rounds"
            return ConsensusState.ABORTED

        sif = state_context.sif_score

        if sif >= 0.85:
            state_context.error = (
                f"Max rounds ({rounds}) exceeded for high-risk synthesis (SIF={sif:.2f}). "
                "Auto-rejecting: unresolved consensus on Tier 3 plan is itself a safety signal."
            )
            finalize(
                ConsensusDecision.REJECT,
                state_context.error,
                (
                    f"TIER 3 AUTO-REJECT | SIF={sif:.2f} | "
                    f"Agreed risks: {disagreement_points[:2]} | "
                    f"Missing data: {data_gaps[:2]}"
                ),
                0.65,
            )
            return ConsensusState.ABORTED

        if sif >= 0.3:
            state_context.error = (
                f"Max rounds ({rounds}) exceeded for moderate-risk synthesis (SIF={sif:.2f}). "
                "Escalating to human with structured disagreement summary."
            )
            finalize(
                ConsensusDecision.ESCALATE,
                state_context.error,
                (
                    f"ESCALATION | SIF={sif:.2f} | "
                    f"{state_context.error} | "
                    f"Disputed: {'; '.join(disagreement_points) or 'see reports'} | "
                    f"Data needed: {'; '.join(data_gaps) or 'none identified'}"
                ),
                0.55,
            )
            return ConsensusState.ESCALATION

        # Tier 0/1: low-risk, approve with monitoring flag
        finalize(
            ConsensusDecision.APPROVE,
            (
                f"Max rounds ({rounds}) exceeded for low-risk synthesis (SIF={sif:.2f}). "
                "Approved with enhanced monitoring flag."
            ),
            f"LOW-RISK AUTO-APPROVE | SIF={sif:.2f} | Enhanced monitoring recommended.",
            0.55,
        )
        return ConsensusState.SUCCESS

    @staticmethod
    def _build_escalation_summary(reports: list) -> tuple[list[str], list[str]]:
        """Extract disagreement points and data gaps from agent safety reports."""
        disagreement_points: list[str] = []
        data_gaps: list[str] = []

        risk_votes: dict[str, list[str]] = {}
        for report in reports:
            risk_key = getattr(report, "overall_risk", RiskLevel.LOW)
            agent_name = getattr(report, "agent_name", "unknown")
            risk_votes.setdefault(str(risk_key), []).append(agent_name)
            for issue in getattr(report, "issues", []):
                desc = getattr(issue, "description", "")
                if "not found" in desc.lower() or "unavailable" in desc.lower() or "missing" in desc.lower():
                    data_gaps.append(desc[:120])
                elif getattr(issue, "risk_level", None) in (RiskLevel.HIGH, RiskLevel.CRITICAL):
                    disagreement_points.append(f"{agent_name}: {desc[:100]}")

        return disagreement_points[:5], data_gaps[:5]
