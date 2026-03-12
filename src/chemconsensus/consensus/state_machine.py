"""Consensus State Machine — manages the Propose-Critique-Refine cycle states."""

from abc import ABC, abstractmethod
from enum import Enum, auto
from typing import Any, Optional

class ConsensusState(Enum):
    IDLE = auto()
    PLANNING = auto()
    REVIEW = auto()
    ARBITRATION = auto()
    REVISION = auto()
    SUCCESS = auto()
    ESCALATION = auto()
    ABORTED = auto()

class StateContext:
    """Shared context maintained during the consensus lifecycle."""
    def __init__(self, instruction: str, environment: Any):
        self.instruction = instruction
        self.environment = environment
        self.plan: Optional[Any] = None
        self.active_agents: Optional[Any] = None
        self.calibration: Optional[dict[str, Any]] = None
        self.reagent_cache: Optional[Any] = None
        self.trajectory: list[dict[str, Any]] = []
        self.reports: list[Any] = []
        self.combined_report: Optional[Any] = None
        self.decision_result: Optional[Any] = None
        self.round_num: int = 1
        self.history: list[Any] = []
        self.error: Optional[str] = None
        self.actual_cost_usd: float = 0.0
        self.physics_confidence: Optional[Any] = None

class BaseState(ABC):
    """Abstract base for all consensus states."""
    
    @abstractmethod
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        """Execute the logic for this state and return the next state."""
        raise NotImplementedError

class PlanningState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log("Phase 1: Plan Generation", style="bold cyan")
        try:
            if state_context.round_num == 1:
                if isinstance(state_context.instruction, str):
                    state_context.plan = await protocol_context.planner.arun(state_context.instruction)
                else:
                    state_context.plan = state_context.instruction
            
            # Phase 1.5: Dynamic Orchestration
            protocol_context.log("Phase 1.5: Dynamic Orchestration", style="bold cyan")
            state_context.active_agents = await protocol_context.router.arun(state_context.plan, state_context.environment)
            
            return ConsensusState.REVIEW
        except Exception as e:
            state_context.error = f"Planning failed: {e}"
            return ConsensusState.ESCALATION

class ReviewState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log(f"Phase 2: Safety Committee Review (Round {state_context.round_num})", style="bold cyan")
        try:
            import asyncio
            from chemconsensus.tools.simulator import run_simulation
            from chemconsensus.tools.reagent_cache import ReagentCache

            if not state_context.reagent_cache:
                state_context.reagent_cache = ReagentCache()

            # Parallel Pre-fetching, Calibration & Simulation
            plan = state_context.plan
            assert plan is not None, "Plan must be generated before ReviewState"
            
            plan_mass_g = plan.estimate_total_mass_g()
            steps_data = [{"reagents": [{"name": r.name} for r in s.reagents], "description": s.description} for s in plan.steps]
            engine_override = next((c.split(":")[1].lower() for c in state_context.environment.additional_constraints if c.startswith("FORCE_ENGINE:")), None)

            # Initiate parallel tasks
            c_task = protocol_context.calibrator.arun(plan)
            reagent_names = [r.name for r in plan.all_reagents]
            p_task = asyncio.to_thread(state_context.reagent_cache.prefetch, reagent_names)
            s_task = run_simulation(
                steps_data, 
                m_total_g=plan_mass_g, 
                iterations=protocol_context.config.monte_carlo_iterations,
                engine=engine_override
            )
            
            # Wait for all parallel tasks
            results = await asyncio.gather(c_task, p_task, s_task)
            
            state_context.calibration = results[0]
            # results[1] is the prefetch result (None)
            simulation_data = results[2]
            
            if isinstance(simulation_data, tuple) and len(simulation_data) == 3:
                sim_results, state_context.trajectory, state_context.physics_confidence = simulation_data
            else:
                sim_results, state_context.trajectory, state_context.physics_confidence = {}, [], None
            
            # Committee Review
            state_context.reports = await protocol_context._committee_review(
                plan=state_context.plan,
                environment=state_context.environment,
                active_agents=state_context.active_agents,
                calibration=state_context.calibration,
                cache=state_context.reagent_cache
            )
            state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
            
            return ConsensusState.ARBITRATION
        except Exception as e:
            state_context.error = f"Review failed: {e}"
            return ConsensusState.ESCALATION

class ArbitrationState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log(f"Phase 3: Arbitration (Round {state_context.round_num})", style="bold magenta")
        try:
            # Hard Veto Check
            veto_reasoning = protocol_context._check_hard_constraints(state_context.combined_report)
            if veto_reasoning:
                state_context.error = veto_reasoning
                return ConsensusState.ESCALATION

            # Arbiter Evaluation
            arb_result = await protocol_context.arbiter.arun(
                plan=state_context.plan,
                environment=state_context.environment,
                safety_reports=state_context.reports,
                round_num=state_context.round_num,
                max_rounds=protocol_context.config.max_consensus_rounds,
                physics_confidence=state_context.physics_confidence
            )
            
            # Phase 18: Trust-Weighted Arbitration (TWA)
            decision, reasoning, alert_msg = protocol_context._apply_trust_weighted_arbitration(
                arb_result.decision, 
                arb_result.arbiter_reasoning, 
                arb_result.human_alert_message, 
                state_context.combined_report,
                state_context.physics_confidence
            )
            
            # Phase 4.1: Deterministic Guardrail
            from chemconsensus.models.schemas import ConsensusDecision, RiskLevel
            if decision == ConsensusDecision.APPROVE and state_context.combined_report.overall_risk == RiskLevel.CRITICAL:
                protocol_context.log("⚠ DETERMINISTIC GUARDRAIL TRIGGERED", style="bold red")
                decision = ConsensusDecision.ESCALATE
            
            assert state_context.combined_report is not None
            assert state_context.decision_result is not None

            state_context.decision_result.decision = decision
            state_context.decision_result.arbiter_reasoning = reasoning
            state_context.decision_result.human_alert_message = alert_msg
            state_context.decision_result.physics_confidence = state_context.physics_confidence

            if decision == ConsensusDecision.APPROVE:
                return ConsensusState.SUCCESS
            elif decision == ConsensusDecision.REJECT:
                return ConsensusState.REVISION
            else:
                return ConsensusState.ESCALATION
        except Exception as e:
            state_context.error = f"Arbitration failed: {e}"
            return ConsensusState.ESCALATION

class RevisionState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log(f"Phase 4: Revision (Round {state_context.round_num})", style="bold yellow")
        try:
            state_context.round_num += 1
            if state_context.round_num > protocol_context.config.max_consensus_rounds:
                state_context.error = f"Max rounds ({protocol_context.config.max_consensus_rounds}) exceeded."
                return ConsensusState.ESCALATION
            
            # Revision logic
            revised_plan = await protocol_context.planner.arevise(
                original_plan=state_context.plan,
                directives=state_context.decision_result.revision_directives
            )
            state_context.plan = revised_plan
            return ConsensusState.REVIEW
        except Exception as e:
            state_context.error = f"Revision failed: {e}"
            return ConsensusState.ESCALATION

class SuccessState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log("✅ Consensus Success", style="bold green")
        
        # Update reputations for alignment
        protocol_context._update_reputations(
            state_context.reports, 
            state_context.decision_result.decision,
            state_context.physics_confidence
        )
        
        # Extract Experience
        try:
            await protocol_context.experience_extractor.arun(
                state_context.plan, 
                state_context.combined_report, 
                state_context.decision_result
            )
        except Exception as e:
            protocol_context.log(f"Experience extraction failed: {e}", style="dim red")

        protocol_context._display_decision(state_context.decision_result.decision, state_context.decision_result.arbiter_reasoning)
        return ConsensusState.SUCCESS

class EscalationState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log("🚨 Consensus Escalated", style="bold red")
        
        if not state_context.decision_result:
            from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
            state_context.decision_result = ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=state_context.round_num,
                arbiter_reasoning=state_context.error or "Unknown error occurred.",
                human_alert_message=f"CRITICAL: {state_context.error}",
                physics_confidence=state_context.physics_confidence
            )

        # Update reputations (even for escalation, we align based on caught risks)
        protocol_context._update_reputations(
            state_context.reports, 
            state_context.decision_result.decision,
            state_context.physics_confidence
        )

        # Phase 13: IoT Physical Handshake & Notification
        protocol_context.iot_orchestrator.emergency_shutdown()
        await protocol_context.notifier_service.dispatch_escalation(state_context.decision_result)
        
        return ConsensusState.ESCALATION

class AbortedState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        protocol_context.log("🛑 Consensus Aborted", style="bold red")
        return ConsensusState.ABORTED

class StateMachineOrchestrator:
    """Drives the state machine execution."""
    
    def __init__(self, protocol: Any):
        self.protocol = protocol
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
        current_state_key = ConsensusState.PLANNING
        
        while current_state_key not in [ConsensusState.SUCCESS, ConsensusState.ESCALATION, ConsensusState.ABORTED]:
            state_impl = self.states.get(current_state_key)
            if not state_impl:
                raise RuntimeError(f"No implementation for state {current_state_key}")
            
            try:
                current_state_key = await state_impl.execute(self.protocol, context)
            except Exception as e:
                context.error = f"Unhandled state error: {e}"
                current_state_key = ConsensusState.ESCALATION
            
        return current_state_key
