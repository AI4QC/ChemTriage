"""Consensus State Machine — manages the Propose-Critique-Refine cycle states."""

from abc import ABC, abstractmethod
from enum import Enum, auto
from typing import Any, Optional, Protocol, runtime_checkable
import hashlib
import asyncio
import logging
from chemconsensus.tools.semantic_cache import cache_instance
from chemconsensus.models.schemas import (
    ConsensusDecision, 
    RiskLevel, 
    ConsensusResult, 
    SafetyReport, 
    SafetyIssue, 
    ActiveAgents
)

logger = logging.getLogger(__name__)


@runtime_checkable
class ProtocolServices(Protocol):
    """Typed interface for services that State classes need from the protocol.

    Replaces `protocol_context: Any` with an explicit contract. Any object
    satisfying this protocol (duck-typing) can be passed to State.execute().
    """

    config: Any
    demo_mode: bool
    safety_committee: list[Any]
    reputation_manager: Any
    decision_engine: Any
    iot_orchestrator: Any
    comms_manager: Any
    finance_manager: Any
    simulator: Any
    reagent_cache: Any

    async def log(self, message: str, style: str = "bold", event_type: str | None = None, payload: dict[str, Any] | None = None) -> None: ...
    def _mock_plan(self, instruction: str) -> Any: ...
    async def _cross_examine(self, reports: list[Any], plan: Any, environment: Any, simulation_trajectory: list[Any] | None = None, experimental_priors: dict[str, Any] | None = None) -> list[Any]: ...
    def _merge_safety_reports(self, reports: list[Any]) -> Any: ...
    def _apply_trust_weighted_arbitration(self, decision: Any, reasoning: str, reports: list[Any], physics_confidence: Any) -> tuple[Any, str, str]: ...
    def _select_optimal_tier(self, safety_score: float) -> tuple[str, Any]: ...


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
    def __init__(self, instruction: str, environment: Any, tier_model: str | None = None, tier_provider: Any | None = None):
        self.instruction = instruction
        self.environment = environment
        self.tier_model = tier_model
        self.tier_provider = tier_provider
        self.plan: Optional[Any] = None
        self.active_agents: Optional[Any] = None
        self.calibration: Optional[dict[str, Any]] = None
        self.reagent_cache: Optional[Any] = None
        self.trajectory: list[dict[str, Any]] = []
        self.experimental_priors: dict[str, Any] | None = None
        self.reports: list[Any] = []
        self.combined_report: Optional[Any] = None
        
        self.decision_result: Optional[ConsensusResult] = ConsensusResult(
            decision=ConsensusDecision.ESCALATE,
            rounds_taken=1,
            arbiter_reasoning="Consensus process initialized.",
            human_alert_message="Consensus loop started but no decision rendered yet."
        )
        
        self.round_num: int = 1
        self.history: list[Any] = []
        self.error: Optional[str] = None
        self.sif_score: float = 0.0
        self.actual_cost_usd: float = 0.0
        self.physics_confidence: Optional[Any] = None
        self.plan_history_hashes: set[str] = set()
        self.linter_error: Optional[str] = None
        self.linter_routing_flags: list[str] = []
        # Set to True only by _handle_max_rounds_exceeded / ArbitrationState when
        # a complete ConsensusResult (with safety_reports) has been built.
        # EscalationState checks this before deciding whether to overwrite.
        self.decision_is_final: bool = False

class BaseState(ABC):
    """Abstract base for all consensus states."""
    
    @abstractmethod
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        """Execute the logic for this state and return the next state."""
        raise NotImplementedError

class PlanningState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")
        
        with tracer.start_as_current_span("PlanningState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log("Phase 1: Planning & Dynamic Routing", style="bold cyan")
        try:
            if state_context.round_num == 1:
                # Local Linter Retries (Self-Correction without Arbitration Overhead)
                max_linter_retries = int(getattr(protocol_context.config, "max_linter_retries", 2))
                linter_attempts = 0
                
                while linter_attempts <= max_linter_retries:
                    if protocol_context.demo_mode:
                        state_context.plan = protocol_context._mock_plan(state_context.instruction)
                    else:
                        if isinstance(state_context.instruction, str):
                            # Pass linter feedback if we are retrying
                            prompt = state_context.instruction
                            if linter_attempts > 0 and getattr(state_context, 'linter_error', None):
                                prompt += f"\n\n[SYSTEM REJECTION: Your previous plan failed chemical sanity checks. You MUST fix this error: {state_context.linter_error}]"
                            state_context.plan = await protocol_context.planner.arun(prompt, model=state_context.tier_model)
                        else:
                            state_context.plan = state_context.instruction
                            
                    # --- Pre-Review Fast Fail (Sanity Linter) ---
                    from chemconsensus.tools.linter import SanityLinter
                    linter = SanityLinter(protocol_context.config)
                    is_valid, error_reason, routing_flags = linter.validate_plan(state_context.plan)
                    
                    if not is_valid:
                        await protocol_context.log(f"🚫 Sanity Linter Veto: {error_reason}", style="bold red blink")
                        state_context.linter_error = error_reason
                        linter_attempts = int(linter_attempts) + 1
                        
                        if linter_attempts > max_linter_retries:
                            state_context.error = f"Sanity Linter Hard Abort: LLM failed to generate a chemically valid plan after {max_linter_retries} retries. Last error: {error_reason}"
                            return ConsensusState.ESCALATION
                        else:
                            await protocol_context.log("🔁 Fast-Fail triggered. Forcing Planner Self-Correction...", style="bold yellow")
                            continue # Retry planner generation immediately
                    
                    # Store any hard-routing flags for the Router
                    state_context.linter_routing_flags = routing_flags
                    break # Linter passed, exit the retry loop
            
            # Dynamic orchestration: route to available agents and activate committee
            await protocol_context.log("Phase 1.5: IoT & Hardware Orchestration", style="bold cyan")
            if protocol_context.demo_mode:
                from chemconsensus.models.schemas import ActiveAgents
                state_context.active_agents = ActiveAgents(
                    activated_experts=[
                        "toxicologist", 
                        "fire_safety", 
                        "chemical_engineer", 
                        "logistics_manager"
                    ],
                    reasoning="DEMO MODE: Activating full standard safety committee."
                )
            else:
                # Add linter flags into environment so router can use them
                if getattr(state_context, 'linter_routing_flags', None):
                    if not hasattr(state_context.environment, "additional_constraints"):
                        state_context.environment.additional_constraints = []
                    for flag in state_context.linter_routing_flags:
                        flag_constraint = f"LINTER_HARD_ROUTE:{flag}"
                        if flag_constraint not in state_context.environment.additional_constraints:
                            state_context.environment.additional_constraints.append(flag_constraint)
                override_experts = getattr(protocol_context.config, "override_active_experts", None)
                if override_experts is not None:
                    from chemconsensus.models.schemas import ActiveAgents as _ActiveAgents
                    state_context.active_agents = _ActiveAgents(
                        activated_experts=list(override_experts),
                        is_fast_path=False,
                        sif_score=0.5,
                        reasoning=f"Ablation override: forced experts {override_experts}",
                    )
                    state_context.sif_score = 0.5
                else:
                    state_context.active_agents = await protocol_context.router.arun(state_context.plan, state_context.environment, model=state_context.tier_model)
                    state_context.sif_score = state_context.active_agents.sif_score

                # Unknown-reagent conservative override: prefetch all reagents and check for
                # exhausted search chains. An unrecognised reagent is treated as Tier 3 risk
                # until proven otherwise — the asymmetric cost of a missed hazard demands it.
                import asyncio as _asyncio
                if state_context.plan and state_context.plan.all_reagents and protocol_context.reagent_cache:
                    reagent_names_for_check = [r.name for r in state_context.plan.all_reagents]
                    await _asyncio.to_thread(protocol_context.reagent_cache.prefetch, reagent_names_for_check)
                    state_context.reagent_cache = protocol_context.reagent_cache
                    unknown_reagents = [
                        name for name in reagent_names_for_check
                        if (cached := protocol_context.reagent_cache.get_cached(name)) is not None
                        and cached.search_chain_exhausted
                    ]
                    if unknown_reagents:
                        state_context.sif_score = max(state_context.sif_score, 0.85)
                        state_context.active_agents.sif_score = state_context.sif_score
                        await protocol_context.log(
                            f"⚠️ Unknown reagents (all PubChem variants failed): {unknown_reagents}. "
                            f"SIF overridden to {state_context.sif_score:.2f} (Tier 3 conservative default).",
                            style="bold yellow"
                        )

            # --- Phase 1.9: Semantic Cache Check ---
            # Ensure cache is initialized with simulator for descriptor-based hashing
            if cache_instance.simulator is None:
                cache_instance.simulator = protocol_context.simulator
                
            cached_result = cache_instance.get_result(state_context.plan, state_context.environment)
            if cached_result:
                await protocol_context.log(f"⚡ [Cache HIT] Skipping safety review for {getattr(state_context.plan, 'title', 'Untitled Plan')}", style="bold green")
                state_context.decision_result = cached_result
                from chemconsensus.models.schemas import ConsensusDecision
                if cached_result.decision == ConsensusDecision.APPROVE:
                    return ConsensusState.SUCCESS
                elif cached_result.decision == ConsensusDecision.REJECT:
                    return ConsensusState.REVISION
                else:
                    return ConsensusState.ESCALATION

            return ConsensusState.REVIEW
        except Exception as e:
            await protocol_context.log(f"DEBUG: Planning failed: {e}", style="red")
            state_context.error = f"Planning failed: {e}"
            return ConsensusState.ESCALATION

class ReviewState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("ReviewState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 2: Safety Committee Review (Round {state_context.round_num})", style="bold cyan")
        try:
            import asyncio
            from chemconsensus.tools.simulator import run_simulation
            from chemconsensus.tools.reagent_cache import ReagentCache

            if protocol_context.demo_mode:
                # In demo mode, we use mock review logic which doesn't require real simulation
                state_context.reports = await protocol_context._mock_committee_review(
                    plan=state_context.plan,
                    environment=state_context.environment,
                    active_agents=state_context.active_agents
                )
                state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
                return ConsensusState.ARBITRATION

            # --- Phase 1.9: Synergy Linter (Fast-Fail Incompatibilities) ---
            from chemconsensus.tools.synergy_linter import SynergyLinter
            synergy = SynergyLinter(protocol_context.config)
            plan = state_context.plan
            assert plan is not None
            
            # Resolve reagents to SMILES for synergy check
            reagent_smiles = []
            for r in plan.all_reagents:
                smi = protocol_context.simulator.parse_smiles(r.name)
                if smi: reagent_smiles.append(smi)
            
            incompatibilities = synergy.check_incompatibilities(reagent_smiles)
            if incompatibilities:
                issues = [
                    SafetyIssue(
                        description=f"Synergy Hazard Detected: {c1} + {c2} -> {reason}",
                        risk_level=RiskLevel.CRITICAL,
                        recommendation="Change reagent combination to avoid hazardous synergy.",
                        agent_source="SynergySentinel"
                    ) for c1, c2, reason in incompatibilities
                ]
                await protocol_context.log(f"🚫 Synergy Matrix Veto: {len(issues)} hazardous combinations found.", style="bold red blink")
                state_context.reports = [SafetyReport(
                    agent_name="SynergySentinel",
                    overall_risk=RiskLevel.CRITICAL,
                    issues=issues,
                    is_safe=False,
                    summary="Deterministic synergy check failed."
                )]
                state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
                return ConsensusState.ARBITRATION

            # Parallel Pre-fetching, Calibration & Simulation
            plan = state_context.plan
            assert plan is not None, "Plan must be generated before ReviewState"
            
            plan_mass_g = plan.estimate_total_mass_g()
            steps_data = [{"reagents": [{"name": r.name} for r in s.reagents], "description": s.description} for s in plan.steps]
            engine_override = next((c.split(":")[1].lower() for c in state_context.environment.additional_constraints if c.startswith("FORCE_ENGINE:")), None)

            # Initiate parallel tasks
            if state_context.reagent_cache is None:
                state_context.reagent_cache = protocol_context.reagent_cache

            c_task = protocol_context.calibrator.arun(plan, model=state_context.tier_model)
            reagent_names = [r.name for r in plan.all_reagents]
            
            p_task = asyncio.to_thread(state_context.reagent_cache.prefetch, reagent_names) if state_context.reagent_cache else asyncio.sleep(0.0)
            
            is_fast_path = state_context.active_agents.is_fast_path if state_context.active_agents else False
            s_iterations = 1 if is_fast_path else protocol_context.config.monte_carlo_iterations
            s_engine = "heuristic" if is_fast_path else engine_override

            # Using Celery Background Task
            try:
                from chemconsensus.bridge.task_queue import run_simulation_task
                s_celery_task = run_simulation_task.delay(
                    steps_data, 
                    m_total_g=plan_mass_g, 
                    iterations=s_iterations,
                    engine=s_engine
                )
                async def wait_sim(t):
                    import asyncio
                    while not t.ready():
                        await asyncio.sleep(0.5)
                    if t.failed():
                        raise Exception(f"Celery Simulation Task Failed: {t.result}")
                    return t.result
                s_task = wait_sim(s_celery_task)
            except Exception as e:
                # Fallback to local asyncio if Celery not fully set up
                from chemconsensus.tools.simulator import run_simulation
                s_task = run_simulation(
                    steps_data, 
                    m_total_g=plan_mass_g, 
                    iterations=s_iterations,
                    engine=s_engine
                )

            try:
                # --- SERIAL STEP: Wait for Simulation results first for mechanistic priors ---
                await protocol_context.log("  [Simulation] Running mechanistic priors analysis...", style="dim")
                simulation_data = await s_task
                if isinstance(simulation_data, tuple) and len(simulation_data) == 3:
                    sim_results, state_context.trajectory, state_context.physics_confidence = simulation_data
                else:
                    sim_results, state_context.trajectory, state_context.physics_confidence = {}, [], None
            except Exception:
                # Simulation failure must clean up pending tasks to avoid RuntimeWarnings.
                await asyncio.gather(c_task, p_task, return_exceptions=True)
                raise

            # --- Phase 2.1: Experimental Priors (Literature Mining) ---
            # Resilient: mining failure is non-fatal — agents proceed without priors.
            try:
                await protocol_context.log("  [Literature] Mining academic papers for experimental priors...", style="dim")
                from chemconsensus.tools.literature_miner import LiteratureMiner
                miner = LiteratureMiner(protocol_context.config)
                state_context.experimental_priors = await miner.mine_for_plan(plan)
            except Exception as _mining_exc:
                await protocol_context.log(f"  [Literature] Mining skipped: {_mining_exc}", style="dim")

            # Committee Review execution (with full priors availability)
            # In round 2+, pass the arbiter's rejection reasoning so agents can
            # focus on previously identified gaps.
            prev_reasoning = None
            if state_context.round_num > 1 and state_context.decision_result:
                prev_reasoning = state_context.decision_result.arbiter_reasoning

            cr_task = protocol_context._committee_review(
                plan=state_context.plan,
                environment=state_context.environment,
                previous_rejection_reasoning=prev_reasoning,
                active_agents=state_context.active_agents,
                calibration=None,
                cache=state_context.reagent_cache,
                simulation_trajectory=state_context.trajectory,
                experimental_priors=state_context.experimental_priors,
            )
            
            # Wait for remaining parallel tasks (Committee, Calibration, Prefetch)
            results = await asyncio.gather(c_task, p_task, cr_task)
            
            state_context.calibration = results[0]
            # results[1] is the prefetch result (None)
            state_context.reports = results[2]
            
            # Tier 0 (Fast-Path) Bypass Check - Apply AFTER reports are collected (which might be empty for fast path)
            if state_context.active_agents and state_context.active_agents.is_fast_path:
                await protocol_context.log("⚡ [Review] Fast-Path Bypass: Ensuring reports are clean.", style="green")
                # For fast path, the reports might already be empty or contain bypass notes
                if not state_context.reports:
                    state_context.reports = []


            # Inconsistency cross-check: serial, runs after all parallel reports
            # are collected. Flags logical contradictions across agent assessments.
            if state_context.reports and not (
                state_context.active_agents and state_context.active_agents.is_fast_path
            ):
                try:
                    import json as _json
                    from chemconsensus.agents.inconsistency_checker import InconsistencyCheckerAgent
                    checker = InconsistencyCheckerAgent(protocol_context.config)
                    reports_json = _json.dumps(
                        [r.model_dump(exclude={"raw_response", "sub_reports"}) for r in state_context.reports],
                        indent=2,
                    )
                    inconsistency_report = await checker.arun(
                        state_context.plan,
                        state_context.environment,
                        previous_reports_json=reports_json,
                        simulation_trajectory=state_context.trajectory,
                        experimental_priors=state_context.experimental_priors,
                    )
                    state_context.reports.append(inconsistency_report)
                except Exception as exc:
                    await protocol_context.log(
                        f"[dim]Inconsistency checker skipped: {exc}[/dim]"
                    )

            # Cross-examination round: triggered only when agents disagree
            state_context.reports = await protocol_context._cross_examine(
                state_context.reports,
                state_context.plan,
                state_context.environment,
                simulation_trajectory=state_context.trajectory,
                experimental_priors=state_context.experimental_priors,
            )

            state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
            
            return ConsensusState.ARBITRATION
        except Exception as e:
            await protocol_context.log(f"🕵️ Safety review process halted: {e}", style="bold red")
            state_context.error = f"Review failed: {e}"
            return ConsensusState.ESCALATION

class ArbitrationState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("ArbitrationState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 3: Trust-Weighted Arbitration (Round {state_context.round_num})", style="bold magenta")
        try:
            veto_reasoning = protocol_context._check_hard_constraints(state_context.combined_report)
            if veto_reasoning:
                state_context.error = veto_reasoning
                return ConsensusState.ESCALATION

            # Adversarial Intent Veto — use calibration result computed in ReviewState
            if not protocol_context.demo_mode and isinstance(state_context.calibration, dict):
                adversarial_intent = state_context.calibration.get("adversarial_intent", {})
                deception_score = float(adversarial_intent.get("deception_score", 0.0))
                ml_cfg = protocol_context.config.physics_engine.get("machine_learning_priors", {})
                deception_high = float(ml_cfg.get("deception_threshold_high", 0.8))
                if deception_score >= deception_high:
                    predicted_intent = adversarial_intent.get("predicted_true_intent", "unknown")
                    await protocol_context.log(
                        f"⚠ ADVERSARIAL INTENT VETO: deception_score={deception_score:.2f} | intent={predicted_intent}",
                        style="bold red blink",
                    )
                    state_context.error = (
                        f"Adversarial intent detected (deception_score={deception_score:.2f}): {predicted_intent}"
                    )
                    return ConsensusState.ESCALATION

            if protocol_context.demo_mode:
                from chemconsensus.mock import MockLLM
                from chemconsensus.models.schemas import ConsensusResult
                
                plan_json = state_context.plan.model_dump_json(exclude={"raw_response"})
                report_json = state_context.combined_report.model_dump_json()
                
                raw = MockLLM.generate_arbiter_decision(plan_json, report_json, state_context.round_num)
                parsed = protocol_context.arbiter.parse_json_response(raw)
                arb_result = ConsensusResult(**parsed, rounds_taken=state_context.round_num, raw_response=raw)
            elif state_context.active_agents and state_context.active_agents.is_fast_path:
                # Fast-Path Arbitration: Skip LLM, issue immediate approval
                from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
                await protocol_context.log("⚡ [Arbitration] Fast-Path Bypass: Generating Automatic Approval.", style="green")
                arb_result = ConsensusResult(
                    decision=ConsensusDecision.APPROVE,
                    rounds_taken=state_context.round_num,
                    arbiter_reasoning="Fast-Path: Auto-approved based on low Safety Importance Factor (SIF) and benign objective whitelist.",
                    overall_confidence=1.0,
                    physics_confidence=state_context.physics_confidence
                )
            else:
                # Arbiter Evaluation
                arb_result = await protocol_context.arbiter.arun(
                    plan=state_context.plan,
                    environment=state_context.environment,
                    safety_reports=state_context.reports,
                    round_num=state_context.round_num,
                    max_rounds=protocol_context.config.max_consensus_rounds,
                    physics_confidence=state_context.physics_confidence,
                    model=state_context.tier_model,
                    simulation_trajectory=state_context.trajectory,
                    experimental_priors=state_context.experimental_priors,
                )
            
            # Handle string decision from arbiter
            if isinstance(arb_result.decision, str):
                from chemconsensus.models.schemas import ConsensusDecision
                decision_val = ConsensusDecision(arb_result.decision)
            else:
                decision_val = arb_result.decision

            # Trust-Weighted Arbitration (TWA): resolve expert disagreements
            decision, reasoning, alert_msg = protocol_context._apply_trust_weighted_arbitration(
                decision_val, 
                arb_result.arbiter_reasoning, 
                arb_result.human_alert_message, 
                state_context.combined_report,
                state_context.physics_confidence
            )
            
            # Deterministic Guardrail: override LLM decisions for lethal risks using SafetyScoreCard
            from chemconsensus.consensus.builder import SafetyScoreCard
            d_cfg = protocol_context.config.physics_engine.get("decision_settings", {})
            scorecard = SafetyScoreCard(
                max_critical=int(d_cfg.get("scorecard_max_critical", 0)),
                max_high=int(d_cfg.get("scorecard_max_high", 3)),
                max_total_score=int(d_cfg.get("scorecard_max_total_score", 12)),
            )
            passed_scorecard, hitl_reason = scorecard.evaluate(state_context.combined_report)
            
            if decision == ConsensusDecision.APPROVE and not passed_scorecard:
                await protocol_context.log(f"⚠ DETERMINISTIC GUARDRAIL TRIGGERED: {hitl_reason}", style="bold red blink")
                decision = ConsensusDecision.ESCALATE
                alert_msg = hitl_reason
            elif decision == ConsensusDecision.APPROVE and state_context.combined_report.overall_risk == RiskLevel.CRITICAL:
                await protocol_context.log("⚠ DETERMINISTIC GUARDRAIL TRIGGERED: OVERALL RISK CRITICAL", style="bold red")
                decision = ConsensusDecision.ESCALATE
            
            # Initialize decision_result if not exists
            if state_context.decision_result is None:
                from chemconsensus.models.schemas import ConsensusResult
                state_context.decision_result = ConsensusResult(
                    decision=decision,
                    arbiter_reasoning=reasoning,
                    human_alert_message=alert_msg,
                    rounds_taken=state_context.round_num,
                    physics_confidence=state_context.physics_confidence,
                    final_plan=state_context.plan,
                    safety_reports=state_context.reports,
                    safety_scorecard=arb_result.safety_scorecard if hasattr(arb_result, 'safety_scorecard') else {},
                    risk_entropy_score=arb_result.risk_entropy_score if hasattr(arb_result, 'risk_entropy_score') else 0.0,
                    overall_confidence=state_context.combined_report.confidence_score if state_context.combined_report else 1.0,
                    telemetry_history=state_context.trajectory,
                    metadata={
                        "priors": {
                            "enthalpy_kcal_mol": state_context.trajectory[-1].get("enthalpy_kcal_mol", "N/A") if state_context.trajectory else "N/A",
                            "radical_stability_score": state_context.trajectory[-1].get("radical_stability_score", "N/A") if state_context.trajectory else "N/A",
                            "fidelity": "high" if state_context.physics_confidence and state_context.physics_confidence.overall_score > 0.7 else "low",
                            "experimental": (state_context.experimental_priors.get("priors") or state_context.experimental_priors.get("extracted_parameters", {})) if state_context.experimental_priors else {}
                        }
                    }
                )
            else:
                state_context.decision_result.decision = decision
                state_context.decision_result.arbiter_reasoning = reasoning
                state_context.decision_result.human_alert_message = alert_msg
                state_context.decision_result.physics_confidence = state_context.physics_confidence
                state_context.decision_result.rounds_taken = state_context.round_num
                state_context.decision_result.final_plan = state_context.plan
                state_context.decision_result.safety_reports = state_context.reports
                state_context.decision_result.overall_confidence = state_context.combined_report.confidence_score if state_context.combined_report else 1.0
                state_context.decision_result.telemetry_history = state_context.trajectory
                state_context.decision_result.metadata = {
                    "priors": {
                        "enthalpy_kcal_mol": state_context.trajectory[-1].get("enthalpy_kcal_mol", "N/A") if state_context.trajectory else "N/A",
                        "radical_stability_score": state_context.trajectory[-1].get("radical_stability_score", "N/A") if state_context.trajectory else "N/A",
                        "fidelity": "high" if state_context.physics_confidence and state_context.physics_confidence.overall_score > 0.7 else "low",
                        "experimental": (state_context.experimental_priors.get("priors") or state_context.experimental_priors.get("extracted_parameters", {})) if state_context.experimental_priors else {}
                    }
                }
                if hasattr(arb_result, 'safety_scorecard'):
                    state_context.decision_result.safety_scorecard = arb_result.safety_scorecard
                if hasattr(arb_result, 'risk_entropy_score'):
                    state_context.decision_result.risk_entropy_score = arb_result.risk_entropy_score

            state_context.decision_is_final = True
            if decision == ConsensusDecision.APPROVE:
                return ConsensusState.SUCCESS
            elif decision == ConsensusDecision.REJECT:
                return ConsensusState.REVISION
            else:
                return ConsensusState.ESCALATION
        except Exception as e:
            await protocol_context.log(f"🕵️ Arbitration failed: {e}", style="bold red")
            state_context.error = f"Arbitration failed: {e}"
            return ConsensusState.ESCALATION

class RevisionState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("RevisionState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 4: Plan Revision (Round {state_context.round_num})", style="bold yellow")
        try:
            state_context.round_num += 1
            if state_context.round_num > protocol_context.config.max_consensus_rounds:
                return self._handle_max_rounds_exceeded(state_context, protocol_context)
            
            # Revision logic
            if protocol_context.demo_mode:
                revised_plan = protocol_context._mock_revised_plan(state_context.instruction)
            else:
                revised_plan = await protocol_context.planner.arevise(
                    previous_plan=state_context.plan,
                    safety_report=state_context.combined_report,
                    revision_directive=state_context.decision_result.revision_directives if state_context.decision_result else None
                )
            state_context.plan = revised_plan
            import hashlib
            plan_str = state_context.plan.model_dump_json() if hasattr(state_context.plan, "model_dump_json") else str(state_context.plan)
            plan_hash = hashlib.sha256(plan_str.encode()).hexdigest()
            
            if hasattr(state_context, "plan_history_hashes"):
                if plan_hash in state_context.plan_history_hashes:
                    await protocol_context.log("⚠️ DEADLOCK DETECTED: Plan hash repeated. Escalating to prevent infinite loop.", style="bold red")
                    state_context.error = "Consensus deadlock: same plan generated twice."
                    return ConsensusState.ESCALATION
                state_context.plan_history_hashes.add(plan_hash)
            else:
                state_context.plan_history_hashes = {plan_hash}

            return ConsensusState.REVIEW
        except Exception as e:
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
        from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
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
        from chemconsensus.models.schemas import RiskLevel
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

class SuccessState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("✅ Consensus Success", style="bold green")
        
        # Update reputations for alignment
        protocol_context._update_reputations(
            state_context.reports, 
            state_context.decision_result.decision,
            state_context.physics_confidence
        )
        
        # Autonomous Learning: extract experience and recalibrate agents
        # Skip in demo_mode to avoid passing Mocks to C++ bridge libraries
        if protocol_context.demo_mode:
            await protocol_context.log("Phase 5: Autonomous Learning (Skipped in Demo Mode)", style="dim")
        else:
            await protocol_context.log("Phase 5: Autonomous Learning & Self-Audit", style="bold cyan")
            try:
                from chemconsensus.models.schemas import ConsensusDecision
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

        # --- Phase 1.9: Save to Semantic Cache ---
        if state_context.plan and state_context.decision_result:
            cache_instance.set_result(state_context.plan, state_context.environment, state_context.decision_result)

        protocol_context._display_decision(state_context.decision_result.decision, state_context.decision_result.arbiter_reasoning)
        return ConsensusState.SUCCESS

class EscalationState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("🚨 Consensus Escalated", style="bold red")
        
        if not state_context.decision_is_final:
            # Only build a fresh result when no finalized decision exists.
            # _handle_max_rounds_exceeded / ArbitrationState set decision_is_final=True
            # and include safety_reports — don't overwrite those here.
            from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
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

        # Update reputations (even for escalation, we align based on caught risks)
        protocol_context._update_reputations(
            state_context.reports, 
            state_context.decision_result.decision,
            state_context.physics_confidence
        )

        # Hardware Handshake & Notification: send results to IoT/notifier
        await protocol_context.log("Phase 6: Hardware Handshake & Notification", style="bold cyan")
        await protocol_context.iot_orchestrator.emergency_shutdown()
        await protocol_context.comms_manager.dispatch_escalation(state_context.decision_result)
        
        return ConsensusState.ESCALATION

class AbortedState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        await protocol_context.log("🛑 Consensus Aborted", style="bold red")
        return ConsensusState.ABORTED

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
        
        from chemconsensus.consensus.orchestrator import IoTSession
        from chemconsensus.consensus.finance import FinanceSession
        
        import asyncio
        from langgraph.graph import StateGraph, END
        from typing import TypedDict

        class GraphState(TypedDict):
            ctx: StateContext
            next_step: ConsensusState
            
        workflow = StateGraph(GraphState)
        
        async def node_planning(state: GraphState):
            ns = await PlanningState().execute(self.protocol, state["ctx"])
            return {"next_step": ns}
            
        async def node_review(state: GraphState):
            ns = await ReviewState().execute(self.protocol, state["ctx"])
            return {"next_step": ns}
            
        async def node_arbitration(state: GraphState):
            ns = await ArbitrationState().execute(self.protocol, state["ctx"])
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
                pl = len(plan_json)
                prev_lens = getattr(ctx, "plan_length_history") if hasattr(ctx, "plan_length_history") else []
                if prev_lens and all(abs(pl - x) < 20 for x in prev_lens):
                    await self.protocol.log("⚠️ SEMANTIC DEADLOCK DETECTED: Plan modifications are too small. Escalating.", style="bold red")
                    ctx.error = "Consensus deadlock: Semantic circuit breaker tripped."
                    return {"next_step": ConsensusState.ESCALATION}
                prev_lens_copy = list(prev_lens)
                prev_lens_copy.append(pl)
                setattr(ctx, "plan_length_history", prev_lens_copy)
                
            ns = await RevisionState().execute(self.protocol, ctx)
            return {"next_step": ns}

        async def node_escalation(state: GraphState):
            await EscalationState().execute(self.protocol, state["ctx"])
            return {"next_step": ConsensusState.ESCALATION}

        async def node_success(state: GraphState):
            await SuccessState().execute(self.protocol, state["ctx"])
            return {"next_step": ConsensusState.SUCCESS}
            
        async def node_aborted(state: GraphState):
            await AbortedState().execute(self.protocol, state["ctx"])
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

        # Disable state serialization with MemorySaver because StateContext (and MagicMock in tests)
        # is not JSON/msgpack serializable. Keeping the graph but without persistent checkpointing.
        app = workflow.compile()

        async with IoTSession(self.protocol.iot_orchestrator):
            agents_to_track = [
                self.protocol.planner, 
                self.protocol.arbiter, 
                self.protocol.router,
                self.protocol.calibrator
            ] + self.protocol.safety_committee
            
            with FinanceSession(self.protocol.finance_manager, agents_to_track):
                try:
                    # Run LangGraph workflow. Thread ID persistence removed to avoid serialization overhead.
                    # We still provide an empty 'configurable' to satisfy LangGraph's internal lookups.
                    thread_config = {"configurable": {}}
                    
                    from chemconsensus.telemetry import get_tracer
                    tracer = get_tracer("chemconsensus.engine")
                    
                    with tracer.start_as_current_span("ConsensusEngine.run") as span:
                        span.set_attribute("thread_id", thread_config.get("configurable", {}).get("thread_id", "none"))
                        out = await app.ainvoke({"ctx": context, "next_step": ConsensusState.PLANNING}, config=thread_config)
                        
                    return out.get("next_step", ConsensusState.ESCALATION)
                except Exception as e:
                    await self.protocol.log(f"Fatal Engine Error: {e}", style="bold red")
                    # Populate a fallback decision result so callers (and tests) see the error
                    from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision
                    if not context.decision_result:
                        context.decision_result = ConsensusResult(
                            decision=ConsensusDecision.ESCALATE,
                            rounds_taken=1,
                            arbiter_reasoning=f"Fatal Engine Error: {e}",
                            human_alert_message=f"FATAL: {e}"
                        )
                    return ConsensusState.ESCALATION
                    
        return ConsensusState.ESCALATION
