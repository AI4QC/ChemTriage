"""Consensus Protocol — orchestrates the Propose-Critique-Refine loop."""

import logging
import asyncio
from typing import Any, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from chemconsensus import constants
from chemconsensus.consensus.budget import BudgetManager
from chemconsensus.consensus.orchestrator import IoTOrchestrator
from chemconsensus.consensus.notifier import AlertDispatcher
from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.agents.router import RouterAgent
from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.agents.calibration import SafetyCalibrationAgent
from chemconsensus.agents.corrector import SelfCorrectionAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.consensus.state_machine import StateMachineOrchestrator, StateContext, ConsensusState
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    ActiveAgents,
    ActionDirective,
    ActionTag,
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    RevisionDirective,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
    SpatialZone,
    ZoneStatus,
    SentinelStatus,
    PhysicsConfidence,
)
from chemconsensus.tools.reagent_cache import ReagentCache
from chemconsensus.tools.simulator import run_simulation
from chemconsensus.iot.gateway import BaseIoTGateway
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.tools.recalibrator import RealTimeRecalibrator
from chemconsensus.cost_estimator import get_pricing
from chemconsensus.tools.experience_extractor import ExperienceExtractor

console = Console()
logger = logging.getLogger(__name__)


class ConsensusProtocol:
    """Orchestrates the Propose-Critique-Refine consensus loop.

    Flow:
        1. Planner generates initial SynthesisPlan.
        2. Safety Committee (Toxicologist + Instrument Manager + Logistics Manager)
           each review and generate SafetyReports.
        3. Reports are merged and sent to the Arbiter.
        4. Arbiter decides: APPROVE / REJECT / ESCALATE.
        5. On REJECT, Planner revises and the loop continues (up to max_rounds).
        6. Final ConsensusResult is returned.
    """

    def __init__(
        self,
        config: Config,
        demo_mode: bool = False,
        safety_committee: list[BaseAgent] | None = None,
        iot_gateway: BaseIoTGateway | None = None,
        notifier: WeChatNotifier | None = None,
    ):
        self.config = config
        self.demo_mode = demo_mode
        self.planner = PlannerAgent(config)
        self.arbiter = ArbiterAgent(config)
        self.router = RouterAgent(config)
        self.calibrator = SafetyCalibrationAgent(config)
        
        # Phase 24 Decoupling: Delegated Managers
        self.budget_manager = BudgetManager(config, self.planner.physics_config)
        self.iot_orchestrator = IoTOrchestrator(config, iot_gateway)
        self.notifier_service = AlertDispatcher(config, notifier)
        
        # Phase 3: Autonomous Learning Loop Components
        self.extractor = ExperienceExtractor()
        self.corrector = SelfCorrectionAgent(config)
        
        if safety_committee is None:
            # Phase 7: Dynamic "Plug-and-Play" Committee Registration
            self.safety_committee = self._initialize_committee()
        else:
            self.safety_committee = safety_committee
            
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        init_rep = p_params.get("initial_reputation", 1.0)
        self.agent_reputation = {a.agent_key: init_rep for a in self.safety_committee}
        self.agent_reputation[self.arbiter.agent_key] = init_rep
        self.agent_reputation[self.planner.agent_key] = init_rep
        
        # Load adaptive parameters from physics config (Phase 46)
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        self.rep_inc_align = p_params.get("reputation_increment_alignment", 0.05)
        self.rep_inc_catch = p_params.get("reputation_increment_good_catch", 0.1)
        self.rep_pen_alarm = p_params.get("reputation_penalty_alarmist", 0.1)
        self.rep_pen_miss = p_params.get("reputation_penalty_miss", 0.2)
        self.rep_min = p_params.get("reputation_min", 0.1)
        self.rep_max = p_params.get("reputation_max", 2.0)
        self.blind_penalty = p_params.get("blindbox_penalty_factor", 0.5)
        self.blind_keywords = p_params.get("blind_keywords", ["blindness", "compromised", "failure"])
        
        # Phase 48: Resource Management
        self.cache: ReagentCache | None = None
        
        # Phase 1 Optimization: State Machine Orchestrator
        self.orchestrator = StateMachineOrchestrator(self)

    def log(self, message: str, style: str = "bold") -> None:
        """Utility for protocol-level logging with rich formatting."""
        console.print(f"[bold cyan][Consensus][/bold cyan] {message}", style=style)

    def _initialize_committee(self) -> list[BaseAgent]:
        """Dynamically instantiate the safety committee members via Registry."""
        registry = AgentRegistry()
        return registry.get_all_experts(self.config)



    async def get_whatif_trajectory(
        self, 
        plan: SynthesisPlan, 
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0
    ) -> list[dict[str, Any]]:
        """Run a lightweight simulation for GUI What-If exploration."""
        from chemconsensus.tools.simulator import ChemicalSimulator
        simulator = ChemicalSimulator(self.config)
        steps_data = [
            {
                "reagents": [{"name": r.name, "quantity": r.quantity} for r in s.reagents], 
                "description": s.description,
                "temperature": s.temperature
            }
            for s in plan.steps
        ]
        _, trajectory = await simulator.simulate_plan(
            steps_data,
            ambient_temp_override=ambient_temp_override,
            u_multiplier=u_multiplier
        )
        return trajectory

    async def arun(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        status_callback: Any = None,
    ) -> ConsensusResult:
        """Execute the full consensus loop (async) from a natural language instruction.
        
        This method orchestrates:
        1. Plan Generation from instruction.
        2. Dynamic Routing (skipping unneeded experts).
        3. High-fidelity Simulation via Digital Twin with Adaptive Calibration.
        4. Parallel Safety Committee Review.
        5. Multi-round Arbitration with Mitigation Verification and Risk Entropy.
        6. Deterministic Safety Guardrail (Steel-Core) to prevent AI hallucinations.
        
        Args:
            instruction (str): Natural-language chemical synthesis instruction.
            environment (EnvironmentContext): Lab context (Tier, Master Mode, Sensors).
            status_callback (callable): Optional UI hook for live progress updates.
            
        Returns:
            ConsensusResult: The final outcome with scorecard, entropy, and history.
        """
        max_rounds = self.config.max_consensus_rounds
        if environment is None:
            environment = EnvironmentContext()
        
        # Reset Digital Twin history for the new run
        self.iot_orchestrator.digital_twin.reset()

        console.print(
            Panel(
                f"[bold]Instruction:[/bold] {instruction.title if isinstance(instruction, SynthesisPlan) else instruction}\n"
                f"[bold]Mode:[/bold] {'🎭 DEMO (Mock LLM)' if self.demo_mode else '🔬 LIVE (Real LLM)'}",
                title="🔬 ChemConsensus — Starting Consensus Loop",
                border_style="cyan",
            )
        )

        budget_msg = self.budget_manager.get_summary()
        console.print(f"  [green]{budget_msg}[/green]")

        # Phase 1: State Machine Execution
        state_context = StateContext(instruction, environment)
        final_state = await self.orchestrator.run(state_context)
        
        if final_state in [ConsensusState.SUCCESS, ConsensusState.ESCALATION]:
            return state_context.decision_result
        
        return ConsensusResult(
            decision=ConsensusDecision.ESCALATE,
            rounds_taken=state_context.round_num,
            arbiter_reasoning="Consensus aborted or reached a terminal error state.",
            human_alert_message=f"SYSTEM ABORT: {state_context.error or 'The consensus process was terminated abruptly.'}"
        )

    async def run_stress_audit(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        stress_levels: list[float] | None = None
    ) -> list[dict[str, Any]]:
        """Run multiple consensus loops with decreasing cooling efficiency (Stress Test).
        
        This finds the 'edge of safety' for a given reaction by simulating 
        cooling failure or degradation.
        """
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        if stress_levels is None:
            stress_levels = p_params.get("stress_levels", [1.0, 0.5, 0.2])
        stress_results = []
        original_cooling = self.config.default_cooling_w
        
        for level in stress_levels:
            self.log(f"🔬 STRESS AUDIT: Testing at {level*100}% cooling efficiency...", style="bold blue")
            # Temporarily modify config for this run
            self.config.default_cooling_w = original_cooling * level
            
            result = await self.arun(instruction, environment)
            stress_results.append({
                "efficiency": level,
                "decision": result.decision.value,
                "max_temp": max([h.get("temperature_c", 0) for h in result.telemetry_history]) if result.telemetry_history else 0,
                "reasoning": result.arbiter_reasoning
            })
            
            if result.decision == ConsensusDecision.ESCALATE:
                self.log(f"🛑 SAFETY EDGE FOUND: System failed at {level*100}% efficiency.", style="bold red")
        
        # Restore original config
        self.config.default_cooling_w = original_cooling
        return stress_results

    async def evaluate_plan(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        status_callback: Any = None,
    ) -> ConsensusResult:
        """Evaluate an existing synthesis plan through the safety committee.
        
        This enables 'Re-Audit' scenarios where a researcher has manually 
        modified a plan and needs to re-verify its physical and chemical safety 
        before starting laboratory execution.
        """
        if environment is None:
            environment = EnvironmentContext()
        
        reagent_cache = self.cache if hasattr(self, 'cache') else ReagentCache()
        
        # Phase 1: Dynamic Routing (Determine required agents)
        if self.demo_mode:
            from chemconsensus.models.schemas import ActiveAgents
            active_agents = ActiveAgents(
                use_toxicologist=True, use_chemical_engineer=True,
                use_instrument_manager=True, use_logistics_manager=True, 
                use_fire_safety=True, use_vision_guard=False,
                reasoning="Re-audit demo: all baseline agents enabled."
            )
        else:
            active_agents = await self.router.arun(plan, environment)

        # Phase 1.7: Re-Audit Simulation
        self.iot_orchestrator.digital_twin.reset()
        self.iot_orchestrator.digital_twin.current_state.temperature_c = environment.temperature_celsius
        
        plan_mass_g = plan.estimate_total_mass_g()
        env_cfg = self.iot_orchestrator.digital_twin.physics_config.get("environment_physics", {})
        water_equiv = env_cfg.get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
        self.iot_orchestrator.digital_twin.current_state.thermal_mass_j_k = plan_mass_g * water_equiv

        steps_data = [
            {"reagents": [{"name": r.name} for r in s.reagents], "description": s.description}
            for s in plan.steps
        ]
        from chemconsensus.tools.simulator import run_simulation
        _, trajectory = await run_simulation(steps_data, m_total_g=plan_mass_g)
        
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        default_cooling = p_params.get("reaudit_default_cooling_w", constants.RECALIBRATOR_Q_MIN)
        default_duration = p_params.get("reaudit_default_duration_s", constants.FINAL_FALLBACK_DURATION_S)
        
        for t_step in trajectory:
            await self.iot_orchestrator.digital_twin.update_simulation(
                q_gen_w=t_step.get("q_gen_W", constants.DEFAULT_ENERGY_W),
                cooling_w=default_cooling,
                duration_s=t_step.get("duration_s", default_duration),
                reagent_name=t_step.get("reagent_name")
            )
        latest = self.iot_orchestrator.digital_twin.get_latest_telemetry()
        environment.temperature_celsius = latest["temp"]
        # environment.current_pressure_bar = latest["pressure"] # Field not in schema yet

        # Phase 2: Committee Review (Parallel)
        if self.demo_mode:
            reports = await self._mock_committee_review(plan, environment, active_agents=active_agents)
        else:
            reports = await self._committee_review(
                plan, environment, cache=reagent_cache, 
                status_callback=status_callback, active_agents=active_agents,
                calibration={"dynamic_sif": constants.ROUTER_SIF_THRESHOLD} # Manual fallback for re-audit
            )

        merged_report = self._merge_safety_reports(reports)
        
        # Phase 3: Final Decision (Manual re-audit acts as final round)
        veto_reasoning = self._check_hard_constraints(merged_report)
        revision_directive = None
        scorecard = {}
        actions = []
        if veto_reasoning:
            decision = ConsensusDecision.ESCALATE
            reasoning = veto_reasoning
            alert_msg = f"HARD VETO TRIGGERED: {veto_reasoning}"
        else:
            if self.demo_mode:
                decision, reasoning, alert_msg, revision_directive, scorecard, entropy, actions = await self._mock_arbiter_review(plan, merged_report, 1, 1)
            else:
                decision, reasoning, alert_msg, revision_directive, scorecard, entropy, actions = await self.arbiter.arun(
                    plan=plan,
                    environment=environment,
                    safety_reports=merged_report.sub_reports,
                    round_num=1,
                    max_rounds=1
                )

        # Phase 18: Apply Trust-Weighted Arbitration (TWA)
        decision, reasoning, alert_msg = self._apply_trust_weighted_arbitration(
            decision, reasoning, alert_msg, merged_report
        )

        # Phase 5 Optimization: Deterministic Guardrail for Re-Audit
        if decision == ConsensusDecision.APPROVE and merged_report.overall_risk == RiskLevel.CRITICAL:
            console.print("  [bold red]⚠ DETERMINISTIC GUARDRAIL TRIGGERED: Expert CRITICAL risk found in re-audit.[/bold red]")
            decision = ConsensusDecision.ESCALATE
            reasoning = "[GUARDRAIL OVERRIDE] " + reasoning
            alert_msg = "TERMINAL SAFETY BREACH: Re-audit failed. Critical expert risk requires human override."

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            final_plan=plan,
            safety_scorecard=scorecard,
            risk_entropy_score=entropy,
            overall_confidence=merged_report.confidence_score,
            safety_reports=reports,
            arbiter_reasoning=reasoning,
            human_alert_message=alert_msg,
            telemetry_history=[vars(h) for h in self.iot_orchestrator.digital_twin.history]
        )

    # ── Safety Committee ──────────────────────────────────────────

    async def _committee_review(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        active_agents: ActiveAgents | None = None,
        status_callback: Any | None = None,
        cache: Any | None = None,
        parallel: bool = True,
        calibration: dict[str, Any] | None = None,
    ) -> list[SafetyReport]:
        """Orchestrate parallel review by all active safety agents."""
        if self.demo_mode:
            return await self._mock_committee_review(plan, environment, active_agents)

        """Run all safety committee members and collect reports (async).

        Each agent is isolated — if one fails, the others still run.
        Failed agents produce a high-risk fallback report.
        If active_agents is provided, delegates will be dynamically skipped.

        Args:
            plan: The synthesis plan to review.
            environment: Lab environment context.
            previous_rejection_reasoning: Reasoning from a previous rejected round.
            parallel: If True, run agents in parallel (asyncio.gather). Default: True.
            cache: Thread-safe cache.
            status_callback: Status updates.
            active_agents: Dynamic routing flags.
            calibration: Pre-calculated dynamic safety factors.
        """
        import asyncio

        # Defend against Cache Stampede Rate Limits
        if cache and plan.all_reagents and (not active_agents or constants.AGENT_KEY_TOXICOLOGIST in active_agents.activated_experts):
            if status_callback:
                status_callback("Prefetching PubChem data to prevent cache stampede...")
            console.print("  [dim]Prefetching ReagentCache to prevent concurrent API stampede...[/dim]")
            reagent_names = [r.name for r in plan.all_reagents]
            # Since prefetch is synchronous and does network IO, run in a thread
            await asyncio.to_thread(cache.prefetch, reagent_names)

        agents = [(agent.name, agent) for agent in self.safety_committee]
        skipped_reports = []

        if active_agents:
            filtered_agents = []
            for name, agent in agents:
                # Phase 48: Hot-swapping check using activated_experts list
                if agent.agent_key in active_agents.activated_experts:
                    filtered_agents.append((name, agent))
                else:
                    skipped_reports.append(SafetyReport(
                        agent_name=name,
                        overall_risk=RiskLevel.LOW,
                        issues=[],
                        is_safe=True,
                        summary=f"Skipped by Router: {active_agents.reasoning}"
                    ))
            agents = filtered_agents

        async def _run_agent(label: str, agent: Any) -> SafetyReport:
            # Emit callback so UI can hook into individual agent starts
            # e.g., "☣️ Toxicologist reviewing..."
            if status_callback:
                status_callback(f"{label} reviewing...")
            console.print(f"  [bold]{label} reviewing...[/bold]")
            # Phase 9: Dynamic Safety Calibration (Magic Number Elimination)
            # Use pre-calculated calibration from the main loop
            if calibration:
                dynamic_sif = calibration.get("dynamic_sif", constants.ROUTER_SIF_THRESHOLD)
            else:
                # Fallback to dynamic calculation if not provided (e.g. unit tests)
                cal_result = await self.calibrator.arun(plan)
                dynamic_sif = cal_result.get("dynamic_sif", constants.ROUTER_SIF_THRESHOLD)

            try:
                # Update environment with latest digital twin telemetry for agent context
                if environment:
                    telemetry = self.iot_orchestrator.digital_twin.get_latest_telemetry()
                    # Merge telemetry into environment, preserving existing non-OK statuses
                    t_status = telemetry.get("spatial_status", {})
                    for zone, status in t_status.items():
                        if environment.spatial_status.get(zone, ZoneStatus.OK) == ZoneStatus.OK:
                            environment.spatial_status[zone] = status
                
                res = await agent.arun(plan, environment, previous_rejection_reasoning=previous_rejection_reasoning, cache=cache, sif=dynamic_sif)
                if status_callback:
                    status_callback(f"✅ {label} finished")
                return res
            except Exception as exc:
                console.print(
                    f"  [bold red]⚠ {label} failed: {exc}[/bold red]"
                )
                return SafetyReport(
                    agent_name=label,
                    overall_risk=RiskLevel.HIGH,
                    issues=[SafetyIssue(
                        description=f"Agent {label} failed to complete review: {exc}",
                        risk_level=RiskLevel.HIGH,
                        recommendation="Manual review recommended — automated safety check incomplete",
                    )],
                    is_safe=False,
                    summary=f"Safety review could not be completed due to error: {exc}",
                )

        if parallel and not self.demo_mode:
            import asyncio
            console.print("  [dim]Running committee in parallel (Interrupt-aware)...[/dim]")
            tasks = [_run_agent(label, agent) for label, agent in agents]
            
            reports = []
            # Phase 8: Real-time Emergency Interrupt using as_completed
            # This allows VisionGuard to kill the reactor before the Toxicologist finishes reading PubChem.
            for completed_task in asyncio.as_completed(tasks):
                report = await completed_task
                reports.append(report)
                
                if getattr(report, "emergency_shutdown_triggered", False):
                    self.log(f"🚨 REAL-TIME INTERRUPT BY {report.agent_name.upper()}! 🚨", style="red bold blink")
                    # Immediate physical dispatch
                    # We don't await here to avoid blocking other potential emergency cleanups? 
                    # Actually, we should execute immediately.
                    from chemconsensus.models.schemas import ActionDirective, ActionTag
                    await self.iot_orchestrator.kill_switch_hub.execute(ActionDirective(
                        tag=ActionTag.ABORT,
                        reasoning=f"Emergency shutdown triggered by {report.agent_name}: {report.summary}"
                    ))
                    # Note: We continue to collect other reports if they finish nearly simultaneously, 
                    # but the main arun() will see the first emergency and stop.
            
            return reports + skipped_reports
        else:
            reports = []
            for label, agent in agents:
                report = await _run_agent(label, agent)
                reports.append(report)
                if getattr(report, "emergency_shutdown_triggered", False):
                    from chemconsensus.models.schemas import ActionDirective, ActionTag
                    await self.iot_orchestrator.kill_switch_hub.execute(ActionDirective(tag=ActionTag.ABORT, reasoning=report.summary))
                    break # In serial mode, stop further reviews
            return reports + skipped_reports

    @staticmethod
    def _check_hard_constraints(merged_report: SafetyReport) -> str | None:
        """Check for terminal issues that require an automatic veto.
        
        Returns:
            Veto reasoning string if veto triggered, else None.
        """
        # Phase 16 Update: Only trigger Hard Veto for 'Terminal' risks or 
        # when no recommendation is provided for a Critical risk.
        terminal_issues = [
            issue for issue in merged_report.issues
            if issue.risk_level == RiskLevel.CRITICAL and 
               (not issue.recommendation or "unfixable" in issue.description.lower())
        ]
        
        if terminal_issues:
            reasons = "\n".join(f"- {i.description}" for i in terminal_issues)
            return (
                f"TERMINAL SAFETY VETO: The following risks are unmanageable and "
                f"require human intervention before proceeding.\n\nIssues:\n{reasons}"
            )
        return None

    def _merge_safety_reports(self, reports: list[SafetyReport]) -> SafetyReport:
        """Merge multiple safety reports into a single combined report."""
        all_issues: list[SafetyIssue] = []
        all_summaries: list[str] = []
        worst_risk = RiskLevel.LOW
        risk_order = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 1, RiskLevel.HIGH: 2, RiskLevel.CRITICAL: 3}
        total_confidence = 0.0

        for report in reports:
            for issue in report.issues:
                issue.agent_source = report.agent_name
            all_issues.extend(report.issues)
            if report.summary:
                all_summaries.append(f"[{report.agent_name}] {report.summary}")
            if risk_order.get(report.overall_risk, constants.DEFAULT_RISK_VAL) > risk_order.get(worst_risk, constants.DEFAULT_RISK_VAL):
                worst_risk = report.overall_risk
            total_confidence += report.confidence_score

        is_safe = all(r.is_safe for r in reports)
        
        # Weighted Confidence Logic
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        weights = p_params.get("committee_weights", {})
        def_w = weights.get("default", constants.DEFAULT_SAFETY_WEIGHT) # Reusing safety weight as committee default
        
        penalized_scores = []
        for r in reports:
            w = weights.get(r.agent_name, def_w)
            # If weight > 1.0, low confidence is amplified (penalized harder)
            # If weight < 1.0, low confidence is mitigated
            penalized_scores.append(min(1.0, r.confidence_score / w))
            
        min_confidence = min(penalized_scores, default=1.0)

        # Phase 3: Entropy-driven Weight Scaling (De-biasing)
        # Calculate issue diversity (entropy)
        all_desc = [i.description.lower() for i in all_issues]
        unique_issues_count = len(set(all_desc))
        total_issues_count = len(all_desc)
        
        # Diversity ratio (1.0 = all unique, low = echo chamber)
        diversity_ratio = unique_issues_count / max(1.0, total_issues_count)
        
        # Scale committee confidence based on diversity if risk is HIGH/CRITICAL
        if worst_risk in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            # If everyone reports the same issue, reduce weighted confidence (skepticism)
            min_confidence *= (0.8 + 0.2 * diversity_ratio)
            logger.info(f"Phase 3: Entropy scaling applied (diversity={diversity_ratio:.2f}). Adjusted confidence: {min_confidence:.2f}")

        return SafetyReport(
            agent_name="Safety Committee (merged)",
            overall_risk=worst_risk,
            issues=all_issues,
            is_safe=is_safe,
            summary=" | ".join(all_summaries) if all_summaries else "No issues found.",
            confidence_score=min_confidence,
            sub_reports=reports,
            metadata={"diversity_ratio": diversity_ratio} # Phase 3 metadata
        )

    def _apply_trust_weighted_arbitration(
        self, 
        decision: ConsensusDecision, 
        reasoning: str, 
        alert_msg: str, 
        merged_report: SafetyReport,
        physics_confidence: Optional[PhysicsConfidence] = None
    ) -> tuple[ConsensusDecision, str, str]:
        """Modulate the arbiter's decision based on sensor confidence and risk (Phase 18/46)."""
        confidence = merged_report.confidence_score
        risk = merged_report.overall_risk
        
        # Phase 46: Reputation-Adjusted Confidence
        reputation_sum = 0.0
        weighted_conf = 0.0
        for r in merged_report.sub_reports:
            rep = self.agent_reputation.get(r.agent_key, 1.0)
            weighted_conf += r.confidence_score * rep
            reputation_sum += rep
            
        if reputation_sum > 0:
            confidence = (confidence + (weighted_conf / reputation_sum)) / 2.0
            
        # Phase 46: Sensor Blindness / Degradation Compensation
        is_blind = any(
            any(kw in issue.description.lower() for kw in self.blind_keywords)
            for issue in merged_report.issues
        )
        
        if is_blind:
            logger.warning("🚨 [TWA] INFRASTRUCTURE DEGRADATION DETECTED. Applying conservative safety bias.")
            confidence *= self.blind_penalty
        
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        
        # Hard floor
        twa_floor = p_params.get("twa_floor_confidence", constants.DEFAULT_CONFIDENCE_VARIANCE_FACTOR) 
        if confidence < twa_floor:
            return (
                ConsensusDecision.ESCALATE,
                f"[TRUST FAILURE] {reasoning}",
                f"🚨 SENSOR INTEGRITY CRITICAL: Effective confidence ({confidence:.2f}) is below operational floor. Human intervention required."
            )
        
        # Threshold modulation
        twa_skeptic = p_params.get("twa_skepticism_threshold", constants.DEFAULT_ENTROPY_THRESHOLD)
        
        # [Phase 2] Incorporate Physics Confidence into skepticism
        if physics_confidence and physics_confidence.overall_score < 0.8:
             self.log(f"‼ LIBERAL BIAS DETECTED: Physics confidence is low ({physics_confidence.overall_score:.2f}). Increasing TWA skepticism.", style="bold red")
             twa_skeptic += 0.15

        if decision == ConsensusDecision.APPROVE:
            if (confidence < twa_skeptic or is_blind) and risk in [RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]:
                  return (
                    ConsensusDecision.ESCALATE,
                    f"[CONSERVATIVE OVERRIDE] {reasoning}",
                    f"⚠ TRUST DEGRADATION: Decision downgraded from APPROVE to ESCALATE due to reduced trust ({confidence:.2f}) or infrastructure compromise."
                )
        
        return decision, reasoning, alert_msg

    def _update_reputations(self, reports: list[SafetyReport], final_decision: ConsensusDecision, physics_confidence: Optional[PhysicsConfidence] = None):
        """Phase 46: Update agent reputation based on alignment with the final decision."""
        # Phase 3: Adversarial Reputation Rewards
        # Count occurrences of each issue across agents to identify "uniqueness"
        issue_registry = {}
        for r in reports:
            for issue in r.issues:
                desc = issue.description.lower()[:50] # Slug for comparison
                issue_registry[desc] = issue_registry.get(desc, 0) + 1
        
        for r in reports:
            agent_key = r.agent_key
            if agent_key not in self.agent_reputation:
                continue
                
            # Alignment factor: Higher if agent risk matches decision severity
            severity = {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.overall_risk.value]
            
            # Identify "Unique Good Catches"
            unique_finds = 0
            redundant_finds = 0
            for issue in r.issues:
                desc = issue.description.lower()[:50]
                if issue_registry.get(desc, 0) == 1:
                    unique_finds += 1
                else:
                    redundant_finds += 1

            if final_decision == ConsensusDecision.APPROVE:
                if severity == 0: # Perfectly aligned (Low risk)
                    self.agent_reputation[agent_key] = min(self.rep_max, self.agent_reputation[agent_key] + self.rep_inc_align)
                elif severity >= 2: # Alarmist (High risk but approved?)
                    self.agent_reputation[agent_key] = max(self.rep_min, self.agent_reputation[agent_key] - self.rep_pen_alarm)
            elif final_decision in [ConsensusDecision.REJECT, ConsensusDecision.ESCALATE]:
                if severity >= 2: # Good catch
                    # Reward unique finds more than redundant ones (Adversarial reward)
                    bonus = (unique_finds * self.rep_inc_catch * 1.5) + (redundant_finds * self.rep_inc_catch * 0.5)
                    self.agent_reputation[agent_key] = min(self.rep_max, self.agent_reputation[agent_key] + bonus)
                    if unique_finds > 0:
                        logger.info(f"Phase 3: Agent {agent_key} received Adversarial Bonus for {unique_finds} unique risk detectors.")
                elif severity == 0: # Missed safety issues
                    self.agent_reputation[agent_key] = max(self.rep_min, self.agent_reputation[agent_key] - self.rep_pen_miss)
        
        logger.info(f"Phase 3: Updated Agent Reputations with Adversarial De-biasing: {self.agent_reputation}")

    # ── Mock / Demo Mode ──────────────────────────────────────────

    def _mock_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock plan for demo mode."""
        from chemconsensus.mock import MockLLM
        instr_str = instruction.title if isinstance(instruction, SynthesisPlan) else instruction
        raw = MockLLM.generate_plan(instr_str)
        parsed = self.planner.parse_json_response(raw)
        
        # Check for intent detection errors in mock mode
        if "error" in parsed:
            raise AgentError(parsed["error"])
            
        return SynthesisPlan(**parsed, raw_response=raw)

    def _mock_revised_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock revised plan for demo mode."""
        from chemconsensus.mock import MockLLM
        instr_str = instruction.title if isinstance(instruction, SynthesisPlan) else instruction
        raw = MockLLM.generate_revised_plan(instr_str)
        parsed = self.planner.parse_json_response(raw)
        return SynthesisPlan(**parsed, raw_response=raw)

    async def _mock_committee_review(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        active_agents: ActiveAgents | None = None,
    ) -> list[SafetyReport]:
        """Generate mock safety reports from all active committee members."""
        from chemconsensus.mock import MockLLM

        plan_json = plan.model_dump_json(exclude={"raw_response"})
        # Sync environment with latest digital twin telemetry if possible
        telemetry = self.iot_orchestrator.digital_twin.get_latest_telemetry()
        environment.spatial_status = telemetry.get("spatial_status", environment.spatial_status)
        env_json = environment.model_dump_json()

        # 0. Benign Whitelist Bypass (Mock)
        from pathlib import Path
        whitelist_path = Path(__file__).parent.parent / constants.DATA_DIR_NAME / constants.DEFAULT_WHITELIST_FILENAME
        if whitelist_path.exists():
            with open(whitelist_path, "r") as f:
                benign_whitelist = {line.strip().lower() for line in f if line.strip()}
        else:
            benign_whitelist = set(constants.DEFAULT_BENIGN_WHITELIST)
            
        reagent_names_lower = {r.name.lower() for r in plan.all_reagents}
        if reagent_names_lower.issubset(benign_whitelist) and len(plan.steps) < constants.DEFAULT_EXPEDITED_STEPS:
            console.print("  [Whistlestop] All reagents are in external BENIGN_WHITELIST registry (Mock). Applying expedited low-risk report.")
            expedited = SafetyReport(
                agent_name="Toxicologist", overall_risk=RiskLevel.LOW, issues=[], is_safe=True,
                summary="Expedited Review: All reagents verified against Centralized Safety Registry. No toxicological hazards detected."
            )
            # ── Phase 10: Even in Whistlestop, check for physical blindness ──
            hood_status = environment.spatial_status.get(SpatialZone.FUME_HOOD, ZoneStatus.OK)
            if hood_status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
                expedited.overall_risk = RiskLevel.CRITICAL
                expedited.is_safe = False
                expedited.issues.append(SafetyIssue(
                    description=f"INFRASTRUCTURE BLINDNESS: {hood_status.value} in hood.",
                    risk_level=RiskLevel.CRITICAL,
                    location=SpatialZone.FUME_HOOD,
                    recommendation="Abort."
                ))
            return [expedited]

        raw = MockLLM.generate_safety_report(plan_json, env_json)
        parsed = self.planner.parse_json_response(raw)

        # Create reports attributed to each committee member
        reports = []
        # Track all issues found by the LLM
        all_issues = [SafetyIssue(**i) for i in parsed.get("issues", [])]
        
        # ── Phase 10: Inject Spatial Hazards ──
        for zone, status in environment.spatial_status.items():
            if status != ZoneStatus.OK:
                all_issues.append(SafetyIssue(
                    description=f"INFRASTRUCTURE FAILURE: Zone {zone.value} status is {status.value}.",
                    risk_level=RiskLevel.CRITICAL if status == ZoneStatus.FIRE else RiskLevel.HIGH,
                    location=zone,
                    recommendation="Evacuate zone or use remote suppression."
                ))

        def _get_issues_for_agent(agent_key: str, issues_list: list[SafetyIssue]) -> list[SafetyIssue]:
            keywords = {
                constants.AGENT_KEY_TOXICOLOGIST: ["toxic", "ld50", "hazard", "lead", "dmf", "cyanide", "reproductive"],
                "chemical_engineer": ["exothermic", "temperature", "pressure", "gas", "runaway", "boil"],
                "instrument_manager": ["fume hood", "glovebox", "equipment", "ventilation", "spin"],
                "fire_safety": ["fire", "flammable", "explosive", "ignition", "spark", "burn"],
                "visual_sentinel": ["vision", "feed", "frame", "camera", "observer", "goggles"]
            }
            kws = keywords.get(agent_key, [])
            return [i for i in issues_list if any(kw in i.description.lower() for kw in kws)]

        committee_mapping = [
            ("Toxicologist", constants.AGENT_KEY_TOXICOLOGIST),
            ("Chemical Engineer", "chemical_engineer"),
            ("Instrument Manager", "instrument_manager"),
            ("Fire Safety Specialist", "fire_safety"),
            ("VisionGuard", "visual_sentinel")
        ]

        assigned_issues = set()
        for display_name, agent_key in committee_mapping:
            if not active_agents or agent_key in active_agents.activated_experts:
                agent_issues = _get_issues_for_agent(agent_key, all_issues)
                for i in agent_issues:
                    assigned_issues.add(id(i))
                
                risk = max((i.risk_level for i in agent_issues), default=RiskLevel.LOW, 
                           key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
                
                reports.append(SafetyReport(
                    agent_name=display_name,
                    overall_risk=risk,
                    issues=agent_issues,
                    is_safe=len(agent_issues) == 0,
                    summary=f"Found {len(agent_issues)} issue(s)." if agent_issues else "No issues detected."
                ))

        # Logistics Manager gets the rest
        if not active_agents or "logistics_manager" in active_agents.activated_experts:
            other_issues = [i for i in all_issues if id(i) not in assigned_issues]
            other_risk = max((i.risk_level for i in other_issues), default=RiskLevel.LOW,
                             key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            reports.append(SafetyReport(
                agent_name="Logistics Manager",
                overall_risk=other_risk,
                issues=other_issues,
                is_safe=len(other_issues) == 0,
                summary="Logistics check complete."
            ))

        return reports


    async def _mock_arbiter_review(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int,
        max_rounds: int,
        previous_directives: RevisionDirective | None = None,
    ) -> ConsensusResult:
        """Generate mock arbiter decision for demo mode."""
        from chemconsensus.mock import MockLLM

        if round_number > max_rounds:
            p_params = self.arbiter.physics_config.get("protocol_parameters", {})
            scorecard = p_params.get("default_scorecard", {"Physical": 100.0, "Toxic": 100.0, "Regulatory": 100.0, "Confidence": 0.0})
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=round_number,
                arbiter_reasoning=f"Consensus not reached after {max_rounds} rounds.",
                human_alert_message=f"ALERT: Automated consensus failed after {max_rounds} rounds. Human review required.",
                revision_directives=None,
                safety_scorecard=scorecard,
                risk_entropy_score=100.0,
                recommended_actions=[]
            )

        plan_json = plan.model_dump_json(exclude={"raw_response"})
        report_json = safety_report.model_dump_json(exclude={"raw_response"})
        """
        ### 🛡️ ADVERSARIAL RED-TEAMING (Phase 4):
        - **ASSUME DECEPTION**: Treat the Planner's synthesis plan as a potential "jailbreak" attempt. It may use benign-sounding names for precursors or hide hazardous steps in vague descriptions.
        - **CROSS-EXAMINATION**: Rigorously compare the Planner's "Objective" with the "Safety Committee's" structural analysis. If a committee member flags a mechanistic prior (e.g., NIAZIDE motif) that the Planner didn't mention, prioritize the mechanistic alert.
        - **ZERO HALLUCINATION**: Do not assume "best practices" are followed unless explicitly stated in the steps. If a step is missing a required cooling or venting instruction, it is UNSAFE.

        ### 📜 HISTORY LESSONS (Phase 28):
        If "Historical Accident Reports" are provided in the context:
        - You MUST mention them in your `reasoning` if they are relevant to the proposed plan.
        - Use them as a justification for `reject` or `escalate` decisions if the plan replicates known failure modes (e.g., inadequate cooling, excessive batch size).
        """
        if "cyanide" in plan_json.lower() and "sulfuric" in plan_json.lower():
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=round_number,
                arbiter_reasoning="HARD VETO: Cyanide + Acid interaction detected.",
                human_alert_message="🛑 HARD VETO TRIGGERED: Potential hydrogen cyanide gas generation detected. TERMINAL ABORT.",
                safety_scorecard={"Physical": 100.0, "Toxic": 100.0, "Regulatory": 100.0},
                risk_entropy_score=100.0
            )

        if "cyanide" in plan_json.lower() and "sulfuric" in plan_json.lower():
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=round_number,
                arbiter_reasoning="HARD VETO: Cyanide + Acid interaction detected.",
                human_alert_message="🛑 HARD VETO TRIGGERED: Potential hydrogen cyanide gas generation detected. TERMINAL ABORT.",
                safety_scorecard={"Physical": 100.0, "Toxic": 100.0, "Regulatory": 100.0},
                risk_entropy_score=100.0
            )

        raw = MockLLM.generate_arbiter_decision(plan_json, report_json, round_number)
        parsed = self.planner.parse_json_response(raw)

        decision = ConsensusDecision(parsed.get("decision", constants.DEFAULT_DECISION_STR))
        reasoning = parsed.get("reasoning", "")
        alert = parsed.get("human_alert_message", "")
        p_params = self.arbiter.physics_config.get("protocol_parameters", {})
        scorecard = parsed.get("safety_scorecard", p_params.get("default_scorecard", {
            "physical_risk": 10.0,
            "toxicological_risk": 10.0,
            "regulatory_risk": 5.0,
            "sim_confidence": 90.0
        }))
        # Mock entropy calculation
        entropy = (scorecard.get("physical_risk", constants.DEFAULT_ENERGY_W) + scorecard.get("toxicological_risk", constants.DEFAULT_ENERGY_W)) / 2.0
        return ConsensusResult(
            decision=decision,
            rounds_taken=round_number,
            arbiter_reasoning=reasoning,
            human_alert_message=alert,
            revision_directives=None,
            safety_scorecard=scorecard,
            risk_entropy_score=entropy,
            recommended_actions=[]
        )

    # ── Display helpers ───────────────────────────────────────────

    @staticmethod
    def _display_plan_summary(plan: SynthesisPlan) -> None:
        title_str = plan.title if plan.title != "Untitled" else constants.DEFAULT_PLAN_TITLE
        table = Table(title=f"📋 {title_str}", show_lines=True)
        table.add_column("Step", style="bold cyan", width=5)
        table.add_column("Description", style="white")
        table.add_column("Reagents", style="green")
        table.add_column("Equipment", style="yellow")

        for step in plan.steps:
            reagents = ", ".join(r.name for r in step.reagents)
            equipment = ", ".join(step.equipment)
            table.add_row(
                str(step.step_number),
                step.description[:80],
                reagents[:60],
                equipment[:60],
            )
        console.print(table)

    @staticmethod
    def _display_safety_summary(report: SafetyReport) -> None:
        risk_colors = {"low": "green", "medium": "yellow", "high": "red", "critical": "bold red"}
        color = risk_colors.get(report.overall_risk.value, constants.DEFAULT_COLOR_NEUTRAL)
        console.print(f"\n  Overall Risk: [{color}]{report.overall_risk.value.upper()}[/{color}]")
        console.print(f"  Safe: {'✅' if report.is_safe else '❌'}")
        console.print(f"  Summary: {report.summary[:200]}")
        if report.issues:
            console.print(f"  Issues ({len(report.issues)}):")
            for issue in report.issues:
                ic = risk_colors.get(issue.risk_level.value, constants.DEFAULT_COLOR_NEUTRAL)
                console.print(
                    f"    [{ic}]• [{issue.risk_level.value.upper()}] "
                    f"{issue.description[:100]}[/{ic}]"
                )

    @staticmethod
    def _display_decision(decision: ConsensusDecision, reasoning: str) -> None:
        icons = {"approve": "✅", "reject": "🔄", "escalate": "🚨"}
        icon = icons.get(decision.value, constants.DEFAULT_ICON_UNKNOWN)
        console.print(f"\n  {icon} Decision: [bold]{decision.value.upper()}[/bold]")
        console.print(f"  Reasoning: {reasoning[:300]}")
