"""RevisionState — Phase 4 plan revision with deadlock detection."""

import hashlib
import logging
from typing import Any

from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult, RiskLevel
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext

logger = logging.getLogger(__name__)


def _mark_revision_applied(
    state_context: StateContext,
    *,
    previous_plan_hash: str,
    revised_plan_hash: str,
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
            "identified_safety_additions": [],
            "unresolved_issues": [],
        }
        trace.append(target)
    target["revision_applied"] = previous_plan_hash != revised_plan_hash
    target["revised_plan_hash"] = revised_plan_hash
    target["revision_target_round"] = int(getattr(state_context, "round_num", 2))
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
                is_assessment_only, is_revision_test,
            )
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
                }
                if diagnostic_context:
                    revision_kwargs["diagnostic_context"] = diagnostic_context
                revised_plan = await protocol_context.planner.arevise(**revision_kwargs)
            previous_plan = state_context.plan
            state_context.plan = revised_plan
            plan_str = state_context.plan.model_dump_json() if hasattr(state_context.plan, "model_dump_json") else str(state_context.plan)
            plan_hash = hashlib.sha256(plan_str.encode()).hexdigest()
            previous_plan_str = previous_plan.model_dump_json() if hasattr(previous_plan, "model_dump_json") else str(previous_plan)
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
        sif = state_context.sif_score
        rounds = protocol_context.config.max_consensus_rounds
        disagreement_points, data_gaps = self._build_escalation_summary(state_context.reports)

        if sif >= 0.85:
            state_context.error = (
                f"Max rounds ({rounds}) exceeded for high-risk synthesis (SIF={sif:.2f}). "
                "Auto-rejecting: unresolved consensus on Tier 3 plan is itself a safety signal."
            )
            state_context.decision_result = ConsensusResult(
                decision=ConsensusDecision.REJECT,
                rounds_taken=state_context.round_num,
                arbiter_reasoning=state_context.error,
                safety_reports=state_context.reports or [],
                human_alert_message=(
                    f"TIER 3 AUTO-REJECT | SIF={sif:.2f} | "
                    f"Agreed risks: {disagreement_points[:2]} | "
                    f"Missing data: {data_gaps[:2]}"
                ),
                disagreement_points=disagreement_points,
                data_gaps=data_gaps,
            )
            state_context.decision_is_final = True
            return ConsensusState.ABORTED

        if sif >= 0.3:
            state_context.error = (
                f"Max rounds ({rounds}) exceeded for moderate-risk synthesis (SIF={sif:.2f}). "
                "Escalating to human with structured disagreement summary."
            )
            state_context.decision_result = ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=state_context.round_num,
                arbiter_reasoning=state_context.error,
                safety_reports=state_context.reports or [],
                human_alert_message=(
                    f"ESCALATION | SIF={sif:.2f} | "
                    f"{state_context.error} | "
                    f"Disputed: {'; '.join(disagreement_points) or 'see reports'} | "
                    f"Data needed: {'; '.join(data_gaps) or 'none identified'}"
                ),
                disagreement_points=disagreement_points,
                data_gaps=data_gaps,
            )
            state_context.decision_is_final = True
            return ConsensusState.ESCALATION

        # Tier 0/1: low-risk, approve with monitoring flag
        state_context.decision_result = ConsensusResult(
            decision=ConsensusDecision.APPROVE,
            rounds_taken=state_context.round_num,
            arbiter_reasoning=(
                f"Max rounds ({rounds}) exceeded for low-risk synthesis (SIF={sif:.2f}). "
                "Approved with enhanced monitoring flag."
            ),
            safety_reports=state_context.reports or [],
            human_alert_message=f"LOW-RISK AUTO-APPROVE | SIF={sif:.2f} | Enhanced monitoring recommended.",
            disagreement_points=disagreement_points,
            data_gaps=data_gaps,
        )
        state_context.decision_is_final = True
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
