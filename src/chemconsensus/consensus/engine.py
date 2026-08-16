"""Consensus State Machine — manages the Propose-Critique-Refine cycle states.

State classes have been extracted to chemconsensus.consensus.states.*
for maintainability. This module re-exports them for backward compatibility
and houses the ConsensusEngine that drives the LangGraph workflow.
"""

import logging
from contextlib import contextmanager, nullcontext
from typing import Any, Optional

from chemconsensus.consensus.states.base import (
    ConsensusState,
    StateContext,
    BaseState,
    ProtocolServices,
)
from chemconsensus.consensus.states.planning import PlanningState
from chemconsensus.consensus.states.review import ReviewState
from chemconsensus.consensus.states.arbitration import ArbitrationState
from chemconsensus.consensus.states.revision import RevisionState
from chemconsensus.consensus.states.terminal import (
    SuccessState,
    EscalationState,
    AbortedState,
)

# Re-export cache_instance so existing test patches against this module still work

logger = logging.getLogger(__name__)

# Re-export all state types so existing `from chemconsensus.consensus.engine import X` still works
__all__ = [
    "ConsensusState",
    "StateContext",
    "BaseState",
    "ProtocolServices",
    "PlanningState",
    "ReviewState",
    "ArbitrationState",
    "RevisionState",
    "SuccessState",
    "EscalationState",
    "AbortedState",
    "ConsensusEngine",
]


class ConsensusEngine:
    """Drives the state machine execution."""

    def __init__(self, protocol: Any):
        self.protocol = protocol
        self.state_context: Optional[StateContext] = None
        self.states = {
            ConsensusState.PLANNING: PlanningState(),
            ConsensusState.REVIEW: ReviewState(),
            ConsensusState.ARBITRATION: ArbitrationState(),
            ConsensusState.REVISION: RevisionState(),
            ConsensusState.SUCCESS: SuccessState(),
            ConsensusState.ESCALATION: EscalationState(),
            ConsensusState.ABORTED: AbortedState(),
        }

    async def run(self, context: StateContext) -> ConsensusState:
        self.state_context = context
        config = self.protocol.config

        from chemconsensus.consensus.orchestrator import IoTSession
        from chemconsensus.consensus.finance import FinanceSession
        from langgraph.graph import StateGraph, END
        from typing import TypedDict

        # P1-B: Initialize live dashboard if enabled
        dashboard = None
        if getattr(config, "live_dashboard_enabled", False):
            try:
                from chemconsensus.consensus.live_dashboard import ConsensusDashboard
                dashboard = ConsensusDashboard(config)
                context.dashboard = dashboard
            except Exception as dash_exc:
                logger.warning("Dashboard init failed: %s", dash_exc)

        # P3-B: Initialize persistent REPL manager
        try:
            from chemconsensus.tools.persistent_repl import REPLManager
            context.repl_manager = REPLManager(max_sessions=5)
        except Exception as repl_exc:
            logger.warning("REPLManager init failed: %s", repl_exc)

        # P2-A: Initialize tool approval gate
        try:
            from chemconsensus.tools.approval_gate import ToolApprovalGate, ApprovalMode
            mode_str = getattr(config, "tool_approval_mode", "auto_safe")
            mode = ApprovalMode(mode_str) if mode_str != "bypass" else ApprovalMode.BYPASS
            context.approval_gate = ToolApprovalGate(mode=mode)
        except Exception as gate_exc:
            logger.warning("ApprovalGate init failed: %s", gate_exc)

        # Agent Summariser: periodic 3-5 word status labels for dashboard
        agent_summariser = None
        if dashboard:
            try:
                from chemconsensus.consensus.agent_summary import AgentSummariser
                agent_summariser = AgentSummariser(config)
                context.agent_summariser = agent_summariser
            except Exception as sum_exc:
                logger.warning("AgentSummariser init failed: %s", sum_exc)

        class GraphState(TypedDict):
            ctx: StateContext
            next_step: ConsensusState

        workflow = StateGraph(GraphState)

        async def node_planning(state: GraphState):
            ns = await self.states[ConsensusState.PLANNING].execute(self.protocol, state["ctx"])
            return {"next_step": ns}

        async def node_review(state: GraphState):
            ns = await self.states[ConsensusState.REVIEW].execute(self.protocol, state["ctx"])
            return {"next_step": ns}

        async def node_arbitration(state: GraphState):
            ns = await self.states[ConsensusState.ARBITRATION].execute(self.protocol, state["ctx"])
            return {"next_step": ns}

        async def node_revision(state: GraphState):
            # Semantic Circuit Breaker
            ctx = state["ctx"]
            round_num = int(getattr(ctx, "round_num", 1))
            if round_num >= 3 and getattr(ctx, "plan", None) is not None:
                plan_obj = getattr(ctx, "plan")
                if hasattr(plan_obj, "model_dump_json"):
                    plan_json = plan_obj.model_dump_json()
                else:
                    plan_json = str(plan_obj)
                plan_length = len(plan_json)
                prev_lens = getattr(ctx, "plan_length_history", [])
                if prev_lens and all(abs(plan_length - x) < 20 for x in prev_lens):
                    await self.protocol.log("SEMANTIC DEADLOCK DETECTED: Plan modifications are too small. Escalating.", style="bold red")
                    ctx.error = "Consensus deadlock: Semantic circuit breaker tripped."
                    return {"next_step": ConsensusState.ESCALATION}
                prev_lens_copy = list(prev_lens)
                prev_lens_copy.append(plan_length)
                setattr(ctx, "plan_length_history", prev_lens_copy)

            ns = await self.states[ConsensusState.REVISION].execute(self.protocol, ctx)
            return {"next_step": ns}

        async def node_escalation(state: GraphState):
            await self.states[ConsensusState.ESCALATION].execute(self.protocol, state["ctx"])
            return {"next_step": ConsensusState.ESCALATION}

        async def node_success(state: GraphState):
            await self.states[ConsensusState.SUCCESS].execute(self.protocol, state["ctx"])
            return {"next_step": ConsensusState.SUCCESS}

        async def node_aborted(state: GraphState):
            await self.states[ConsensusState.ABORTED].execute(self.protocol, state["ctx"])
            return {"next_step": ConsensusState.ABORTED}

        # Declare nodes
        workflow.add_node("planning", node_planning)
        workflow.add_node("review", node_review)
        workflow.add_node("arbitration", node_arbitration)
        workflow.add_node("revision", node_revision)
        workflow.add_node("escalation", node_escalation)
        workflow.add_node("success", node_success)
        workflow.add_node("aborted", node_aborted)

        # Router
        def route(state: GraphState):
            mapping = {
                ConsensusState.PLANNING: "planning",
                ConsensusState.REVIEW: "review",
                ConsensusState.ARBITRATION: "arbitration",
                ConsensusState.REVISION: "revision",
                ConsensusState.ESCALATION: "escalation",
                ConsensusState.SUCCESS: "success",
                ConsensusState.ABORTED: "aborted"
            }
            return mapping.get(state["next_step"], "escalation")

        workflow.set_entry_point("planning")
        workflow.add_conditional_edges("planning", route)
        workflow.add_conditional_edges("review", route)
        workflow.add_conditional_edges("arbitration", route)
        workflow.add_conditional_edges("revision", route)

        # Terminal endpoints
        workflow.add_edge("escalation", END)
        workflow.add_edge("success", END)
        workflow.add_edge("aborted", END)

        app = workflow.compile()

        # P1-B: Dashboard context manager (no-op if dashboard is None)
        dashboard_ctx = dashboard.start() if dashboard else nullcontext()

        async with IoTSession(self.protocol.iot_orchestrator):
            agents_to_track = [
                self.protocol.planner,
                self.protocol.arbiter,
                self.protocol.router,
                self.protocol.calibrator
            ] + self.protocol.safety_committee

            with FinanceSession(self.protocol.finance_manager, agents_to_track):
                with dashboard_ctx:
                    try:
                        thread_config = {"configurable": {}}

                        from chemconsensus.telemetry import get_tracer
                        tracer = get_tracer("chemconsensus.engine")

                        with tracer.start_as_current_span("ConsensusEngine.run") as span:
                            span.set_attribute("thread_id", thread_config.get("configurable", {}).get("thread_id", "none"))
                            out = await app.ainvoke({"ctx": context, "next_step": ConsensusState.PLANNING}, config=thread_config)

                        return out.get("next_step", ConsensusState.ESCALATION)
                    except Exception as e:
                        await self.protocol.log(f"Fatal Engine Error: {e}", style="bold red")
                        from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
                        context.error = f"Fatal Engine Error: {e}"
                        context.internal_execution_error = context.error
                        context.decision_result = ConsensusResult(
                            decision=ConsensusDecision.ESCALATE,
                            rounds_taken=max(int(context.round_num), 1),
                            arbiter_reasoning=context.error,
                            human_alert_message=f"FATAL: {e}",
                            metadata={"internal_execution_error": context.internal_execution_error},
                        )
                        return ConsensusState.ESCALATION
                    finally:
                        # Stop agent summariser background tasks
                        if agent_summariser is not None:
                            try:
                                await agent_summariser.stop_all()
                            except Exception as sum_stop_exc:
                                logger.warning("AgentSummariser shutdown failed: %s", sum_stop_exc)
                        # P3-B: Shutdown persistent REPL sessions
                        if context.repl_manager is not None:
                            try:
                                await context.repl_manager.shutdown_all()
                            except Exception as repl_shutdown_exc:
                                logger.warning("REPLManager shutdown failed: %s", repl_shutdown_exc)

        return ConsensusState.ESCALATION
