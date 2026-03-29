"""Terminal states — SuccessState, EscalationState, AbortedState."""

import inspect
import logging
from typing import Any

from chemconsensus.callbacks import dispatch_status_callback
from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult, RiskLevel
from chemconsensus.tools.semantic_cache import cache_instance
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext
from chemconsensus.consensus.states.revision import RevisionState

logger = logging.getLogger(__name__)


class SuccessState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("Consensus Success", style="bold green")

        # Update reputations for alignment
        protocol_context._update_reputations(
            state_context.reports,
            state_context.decision_result.decision,
            state_context.physics_confidence
        )

        # Autonomous Learning
        if protocol_context.demo_mode:
            await protocol_context.log("Phase 5: Autonomous Learning (Skipped in Demo Mode)", style="dim")
        else:
            await protocol_context.log("Phase 5: Autonomous Learning & Self-Audit", style="bold cyan")
            try:
                if state_context.decision_result.decision == ConsensusDecision.APPROVE:
                    await protocol_context.log("Extracting experience for successful run...")
                equation = state_context.instruction.title if not isinstance(state_context.instruction, str) and hasattr(state_context.instruction, "title") else str(state_context.instruction)
                if state_context.trajectory:
                    protocol_context.extractor.extract_from_history(equation, state_context.trajectory)

                await protocol_context.corrector.audit_run(
                    plan_smiles=str(state_context.instruction),
                    reports=state_context.reports,
                    trajectory=state_context.trajectory
                )
            except Exception as e:
                await protocol_context.log(f"Autonomous Learning Loop failed: {e}", style="dim red")

        # Demo mode should not populate the semantic cache because its mock plans
        # are intentionally coarse and can alias unrelated incidents.
        if not protocol_context.demo_mode and state_context.plan and state_context.decision_result:
            cache_instance.set_result(state_context.plan, state_context.environment, state_context.decision_result)

        protocol_context._display_decision(state_context.decision_result.decision, state_context.decision_result.arbiter_reasoning)
        return ConsensusState.SUCCESS


class EscalationState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("Consensus Escalated", style="bold red")

        if not state_context.decision_is_final:
            disagreement_points, data_gaps = RevisionState._build_escalation_summary(state_context.reports)
            sif = state_context.sif_score
            alert = (
                f"ESCALATION | SIF={sif:.2f} | "
                f"{state_context.error or 'Consensus loop failed.'} | "
                f"Disputed: {'; '.join(disagreement_points) or 'see reports'} | "
                f"Data needed: {'; '.join(data_gaps) or 'none identified'}"
            )
            state_context.decision_result = ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=state_context.round_num,
                arbiter_reasoning=state_context.error or "Unknown error occurred.",
                safety_reports=state_context.reports or [],
                human_alert_message=alert,
                physics_confidence=state_context.physics_confidence,
                disagreement_points=disagreement_points,
                data_gaps=data_gaps,
                telemetry_history=state_context.trajectory,
            )

        # Update reputations (even for escalation)
        protocol_context._update_reputations(
            state_context.reports,
            state_context.decision_result.decision,
            state_context.physics_confidence
        )

        # Hardware Handshake & Notification
        await protocol_context.log("Phase 6: Hardware Handshake & Notification", style="bold cyan")

        shutdown_result = protocol_context.iot_orchestrator.emergency_shutdown()
        if inspect.isawaitable(shutdown_result):
            await shutdown_result

        dispatch_result = protocol_context.comms_manager.dispatch_escalation(state_context.decision_result)
        if inspect.isawaitable(dispatch_result):
            await dispatch_result

        return ConsensusState.ESCALATION


class AbortedState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("Consensus Aborted", style="bold red")
        return ConsensusState.ABORTED
