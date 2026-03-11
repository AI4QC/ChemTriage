"""Consensus Protocol — orchestrates the Propose-Critique-Refine loop."""

import logging
import asyncio
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from chemconsensus import constants
from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.agents.router import RouterAgent
from chemconsensus.agents.calibration import SafetyCalibrationAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.config import Config
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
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
)
from chemconsensus.tools.reagent_cache import ReagentCache
from chemconsensus.tools.simulator import run_simulation
from chemconsensus.iot.gateway import BaseIoTGateway
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.tools.recalibrator import RealTimeRecalibrator
from chemconsensus.cost_estimator import estimate_consensus_cost, get_pricing
from chemconsensus.iot.sentinel import Sentinel
from chemconsensus.models.schemas import SentinelStatus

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
        self.iot_gateway = iot_gateway
        self.kill_switch_hub = IoTKillSwitchHub(iot_gateway)
        self.digital_twin = DigitalTwin(config)
        from pathlib import Path
        import json
        p_path = Path(self.config.config_dir if hasattr(self.config, 'config_dir') else "data") / "physics_engine.json"
        
        # Fallback to local data dir if not absolute
        if not p_path.exists():
             p_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "physics_engine.json"
             
        p_config = {}
        if p_path.exists():
            with open(p_path, "r") as f:
                p_config = json.load(f)
                
        # Digital Twin handles its own recalibrator in Phase 6
        
        # Automatically initialize WeChat notifier if URL or App credentials provided in config
        if notifier:
            self.notifier = notifier
        elif config.wechat_webhook_url or (config.wecom_corpid and config.wecom_corpsecret and config.wecom_agentid) or config.pushplus_token:
            self.notifier = WeChatNotifier(
                config=config,
                webhook_url=config.wechat_webhook_url,
                corpid=config.wecom_corpid,
                corpsecret=config.wecom_corpsecret,
                agentid=config.wecom_agentid,
                pushplus_token=config.pushplus_token
            )
        else:
            self.notifier = None
        
        if safety_committee is None:
            # Phase 7: Dynamic "Plug-and-Play" Committee Registration
            self.safety_committee = self._initialize_committee()
        else:
            self.safety_committee = safety_committee
            
        # Phase 46: Reputation and Adaptive Weights
        # Standardized to use agent_key for reputation tracking
        self.agent_reputation = {a.agent_key: 1.0 for a in self.safety_committee}
        self.agent_reputation[self.arbiter.agent_key] = 1.0
        self.agent_reputation[self.planner.agent_key] = 1.0
        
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
        
        # Phase 44: Reflexive Safety Sentinel
        self.sentinel = Sentinel(self.digital_twin, self.kill_switch_hub)

    def log(self, message: str, style: str = "bold") -> None:
        """Utility for protocol-level logging with rich formatting."""
        console.print(f"[bold cyan][Consensus][/bold cyan] {message}", style=style)

    def _initialize_committee(self) -> list[BaseAgent]:
        """Dynamically instantiate the safety committee members via Registry."""
        registry = AgentRegistry()
        return registry.get_all_experts(self.config)

    def _calculate_actual_cost(self) -> float:
        """Calculate total USD cost across all agents based on actual token usage."""
        total_cost = 0.0
        
        # Collect all agents involved in the session
        agents = [self.planner, self.arbiter] + self.safety_committee
        
        for agent in agents:
            # We need the model for each agent to look up its pricing
            # For now, we assume the model hasn't changed since initialization
            # or we pull it from the config. 
            # A more robust way would be to track pricing per call in BaseAgent.
            model = getattr(agent._get_agent_config(), 'model', None)
            if not model:
                # Fallback to defaults
                if agent.agent_key == "planner": model = self.config.planner_model
                elif agent.agent_key == "arbiter": model = self.config.arbiter_model
                else: model = self.config.safety_model
            
            pricing = get_pricing(model, self.planner.physics_config)
            agent_cost = (
                (agent.total_prompt_tokens / 1000.0 * pricing["input"]) +
                (agent.total_completion_tokens / 1000.0 * pricing["output"])
            )
            total_cost += agent_cost
            
        return round(total_cost, constants.DEFAULT_COST_PRECISION)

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
        self.digital_twin.reset()

        console.print(
            Panel(
                f"[bold]Instruction:[/bold] {instruction.title if isinstance(instruction, SynthesisPlan) else instruction}\n"
                f"[bold]Mode:[/bold] {'🎭 DEMO (Mock LLM)' if self.demo_mode else '🔬 LIVE (Real LLM)'}",
                title="🔬 ChemConsensus — Starting Consensus Loop",
                border_style="cyan",
            )
        )

        # Phase 0: Cost Estimation & Budget Check
        console.rule("[bold cyan]Phase 0: Budget Governance[/bold cyan]")
        estimate = estimate_consensus_cost(
            n_entries=1,
            planner_model=self.config.planner_model,
            safety_model=self.config.safety_model,
            arbiter_model=self.config.arbiter_model,
            physics_config=self.planner.physics_config
        )
        
        budget_limit = getattr(environment, "budget_usd", constants.DEFAULT_COST_THRESHOLD_USD)
        
        if estimate.estimated_cost_usd > budget_limit:
             console.print(f"  [bold red]🚨 BUDGET EXCEEDED (Estimated: ${estimate.estimated_cost_usd:.4f}, Limit: ${budget_limit:.4f})[/bold red]")
             return ConsensusResult(
                 decision=ConsensusDecision.ESCALATE,
                 rounds_taken=0,
                 final_plan=None,
                 arbiter_reasoning=f"Consensus aborted: Estimated API cost (${estimate.estimated_cost_usd:.4f}) exceeds budget limit (${budget_limit:.4f}).",
                 human_alert_message="BUDGET LIMIT REACHED: Safety audit aborted to prevent excessive API charges.",
                 estimated_cost_usd=estimate.estimated_cost_usd
             )
        
        console.print(f"  [green]Budget Check Passed: Estimated cost ${estimate.estimated_cost_usd:.4f} (Limit: ${budget_limit:.4f})[/green]")

        # Phase 1: Planner generates initial plan
        console.rule("[bold cyan]Phase 1: Plan Generation[/bold cyan]")
        
        if isinstance(instruction, SynthesisPlan):
            plan = instruction
            console.print("  [dim]Input is already a SynthesisPlan. Skipping generation.[/dim]")
        else:
            if status_callback:
                status_callback("Planner generating initial synthesis plan...")
            
            if self.demo_mode:
                plan = self._mock_plan(instruction)
            else:
                try:
                    plan = await self.planner.arun(instruction)
                except Exception as exc:
                    console.print(f"\n[bold red]Planner Agent failed (fatal error):[/bold red] {exc}")
                    error_plan = SynthesisPlan(
                        title="Planning Failed",
                        objective="System Exception",
                        steps=[],
                        all_reagents=[],
                        all_equipment=[],
                        error=str(exc)
                    )
                    return ConsensusResult(
                        decision=ConsensusDecision.ESCALATE,
                        rounds_taken=0,
                        final_plan=error_plan,
                        human_alert_message=f"Planner agent crashed: {exc}"
                    )
                
        self._display_plan_summary(plan)

        # Handle explicit rejections from the Planner Agent
        plan_error = getattr(plan, "error", None)
        if plan_error and str(plan_error).strip().lower() != "null":
            console.print(f"\n[bold red]Plan rejected by Planner:[/bold red] {plan.error}")
            return ConsensusResult(
                decision=ConsensusDecision.REJECT,
                rounds_taken=0,
                final_plan=plan,
                arbiter_reasoning=f"The Planner Agent rejected the instruction: {plan.error}",
            )

        all_safety_reports: list[SafetyReport] = []
        previous_rejection_reason = None
        previous_directives = None
        
        # Phase 8: Action and Scorecard Initialization
        actions = []
        scorecard = {}
        entropy = 0.0

        # Create a shared cache for PubChem data across all agents
        reagent_cache = ReagentCache()

        # Phase 1.5: Dynamic Agent Orchestration
        console.rule("[bold cyan]Phase 1.5: Dynamic Orchestration[/bold cyan]")
        if status_callback:
            status_callback("Router analyzing required agents...")
        
        if self.demo_mode:
            active_agents = ActiveAgents(
                use_toxicologist=True,
                use_chemical_engineer=True,
                use_instrument_manager=True,
                use_logistics_manager=True,
                use_fire_safety=True,
                use_vision_guard=bool(environment.vision_video_path or environment.vision_video_frames_b64 or environment.vision_frame_b64),
                reasoning="Demo mode: Activated all standard baseline agents."
            )
            console.print("  [dim]Demo mode: Default baseline routing applied.[/dim]")
        else:
            active_agents = await self.router.arun(plan, environment)

        if not self.demo_mode:
            await self.sentinel.start()

        for round_num in range(1, max_rounds + 1):
            # Phase 44: Reflexive Hardware Guard Check
            if self.sentinel.shared_status.value == SentinelStatus.TRIPPED:
                self.log("🚨 HARDWARE SENTINEL OVERRIDE: Physical threshold violation detected.", style="bold red")
                return ConsensusResult(
                    decision=ConsensusDecision.ESCALATE,
                    rounds_taken=round_num,
                    final_plan=plan,
                    arbiter_reasoning="HARDWARE SHUTDOWN: The reflexive safety sentinel triggered an emergency abort due to physical threshold breach.",
                    human_alert_message="CRITICAL: Hardware safety kernel triggered a shutdown. Lab state compromised."
                )
            # Phase 43: Visual Entropy Guard (Deterministic Behavior Analysis)
            v_frames = getattr(environment, "vision_video_frames_b64", []) or []
            if v_frames:
                try:
                    from chemconsensus.iot.sentinel import VisualSentinel
                    sentinel = VisualSentinel(threshold=self.config.visual_entropy_threshold)
                    sentinel_actions = sentinel.analyze_behavior(v_frames)
                    if sentinel_actions:
                        self.log("🚨 VISUAL ENTROPY OVERRIDE: Abnormal behavior detected in video feed.", style="bold red")
                        return ConsensusResult(
                            decision=ConsensusDecision.ESCALATE,
                            rounds_taken=round_num,
                            final_plan=plan,
                            arbiter_reasoning=f"Automated Visual Sentinel Trigger: Entropy exceeded threshold ({self.config.visual_entropy_threshold}).",
                            recommended_actions=sentinel_actions,
                            human_alert_message="CRITICAL: Visual anomaly (smoke/fire/explosion) detected by the sentinel."
                        )
                except Exception as e:
                    console.print(f"  [dim red]Visual sentinel error: {e}[/dim red]")

            # Phase 4: Consensus Timeout / Deadlock Check
            if round_num > max_rounds:
                self.log(f"‼ CONSENSUS TIMEOUT: Reached max rounds ({max_rounds}). Deadlock detected.", style="bold red")
                return ConsensusResult(
                    decision=ConsensusDecision.ESCALATE,
                    rounds_taken=round_num - 1,
                    final_plan=plan,
                    arbiter_reasoning="Consensus cycle timeout: Planner and Committee reached a deadlock over safety requirements.",
                    human_alert_message="CONSENSUS DEADLOCK: Automated safety alignment failed to converge within allowed rounds."
                )
            # Phase 1.7: Physical Simulation/Digital Twin Feedback for CURRENT plan
            self.digital_twin.reset()
            
            console.print(f"  [dim]Simulating trajectory for {'modified ' if round_num > 1 else ''}plan...[/dim]")
            
            plan_mass_g = plan.estimate_total_mass_g()
            
            # Phase 10.6: Deep Data Calibration - Use real physical constants
            calibration = await self.calibrator.arun(plan)
            self.digital_twin.flash_point_c = calibration.get("flash_point_c", constants.FLASH_POINT_DEFAULT)
            self.digital_twin.autoignition_c = calibration.get("autoignition_temp_c", constants.AUTOIGNITION_DEFAULT)
            
            console.print(f"  [dim]Calibrated Simulation: Flash {self.digital_twin.flash_point_c}°C, Autoignition {self.digital_twin.autoignition_c}°C[/dim]")

            self.digital_twin.current_state.temperature_c = environment.temperature_celsius
            p_config = self.digital_twin.physics_config
            water_equiv = p_config.get("environment_physics", {}).get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
            self.digital_twin.current_state.thermal_mass_j_k = plan_mass_g * water_equiv

            steps_data = [
                {"reagents": [{"name": r.name} for r in s.reagents], "description": s.description}
                for s in plan.steps
            ]
            
            # Phase 7: Engine Override from additional_constraints
            engine_override = None
            for constraint in environment.additional_constraints:
                if constraint.startswith("FORCE_ENGINE:"):
                    engine_override = constraint.split(":")[1].lower()
                    break
            # Phase 27: Persistent Interventions
            if round_num == 1:
                active_interventions = []
                u_multiplier = 1.0
            
            # [Refinement] Use configurable iterations for Monte Carlo uncertainty detection
            sim_results, trajectory = await run_simulation(
                steps_data, 
                m_total_g=plan_mass_g, 
                iterations=self.config.monte_carlo_iterations,
                active_interventions=active_interventions,
                u_multiplier=u_multiplier,
                engine=engine_override
            )
            
            for t_step in trajectory:
                await self.digital_twin.update_simulation(
                    q_gen_w=t_step.get("q_gen_W", constants.DEFAULT_ENERGY_W),
                    cooling_w=self.config.default_cooling_w, 
                    duration_s=t_step.get("simulation_dt", self.config.simulation_dt)
                )
            
            latest = self.digital_twin.get_latest_telemetry()
            
            # Phase 26/6: Bayesian Feedback Loop Calibration
            # If valid sensor data exists, perform calibration
            await self.digital_twin.calibrate(
                actual_temp=environment.temperature_celsius, # In live mode this comes from sensors
                dt_seconds=self.config.simulation_dt
            )
            
            u_multiplier = self.digital_twin.u_val / self.digital_twin.u_val_baseline
            
            std_dev = trajectory[-1].get("temp_std_dev", constants.DEFAULT_RISK_VAL) if trajectory else constants.DEFAULT_ENERGY_W
            console.print(f"  [bold green]Feedback Loop: Lab state updated (T={latest['temp']}°C, StdDev={std_dev}°C)[/bold green]")
            # Sync environment with digital twin for agents
            environment.spatial_status = latest.get("spatial_status", environment.spatial_status)
            environment.temperature_celsius = latest["temp"]
            environment.pressure_bar = latest["pressure"]
            environment.energy_residue_w = latest.get("energy_residue_w", constants.DEFAULT_ENERGY_W)

            # Bayesian recalibration now handled via self.digital_twin.calibrate above

            # Phase 2: Safety Committee reviews
            committee_reports = await self._committee_review(plan, environment, previous_rejection_reason, active_agents=active_agents)
            combined_report = self._merge_safety_reports(committee_reports)
            all_safety_reports.append(combined_report)
            self._display_safety_summary(combined_report)

            # ── Phase 17: Physical Recovery Trigger ──
            # If blindness was detected, initiate SOP-based physical recovery
            blind_issue = next((i for i in combined_report.issues if any(kw in i.description.lower() for kw in self.blind_keywords)), None)
            if blind_issue and blind_issue.location:
                from chemconsensus.tools.redundancy import SensorRedundancyManager
                rm = SensorRedundancyManager()
                # Feed history
                hood_status = environment.spatial_status.get(SpatialZone.FUME_HOOD, ZoneStatus.OK)
                rm.report_health(blind_issue.location, hood_status)
                
                recovery_suggestion = rm.suggest_recovery_action(blind_issue.location)
                if recovery_suggestion:
                    self.log(f"🛠️ AUTONOMOUS RECOVERY SOP (SOP-02): {recovery_suggestion}", style="yellow italic")
                    # In a real system, this would be a physical IoT command
                    # For now we log it as an automated intervention attempt
                    console.print(f"  [Robot Dispatch] Signaling localized intervention in {blind_issue.location.value}...")

            # Phase 13: Plan-vs-Reality Consistency Check
            # If VisionGuard detects non-compliance, we MUST treat this as a high-risk divergence.
            vg_report = next((r for r in committee_reports if r.agent_name == "VisionGuard"), None)
            if vg_report and not vg_report.is_safe:
                if any("match" in issue.description.lower() for issue in vg_report.issues):
                    self.log("⚠️ OPERATIONAL DIVERGENCE DETECTED: Visual sequence does not match approved plan.", style="bold red")

            # Phase 3: Arbiter decides
            console.rule(f"[bold magenta]Phase 3: Arbitration (Round {round_num})[/bold magenta]")
            if status_callback:
                status_callback("Arbiter evaluating committee vetoes...")

            # Check hard veto constraints first
            veto_reasoning = self._check_hard_constraints(combined_report)
            revision_directive = None
            scorecard = {}
            if veto_reasoning:
                decision = ConsensusDecision.ESCALATE
                reasoning = veto_reasoning
                alert_msg = f"HARD VETO TRIGGERED: {veto_reasoning}"
            else:
                if self.demo_mode:
                    arb_result = await self._mock_arbiter_review(
                        plan, combined_report, round_num, max_rounds,
                    )
                    decision = arb_result.decision
                    reasoning = arb_result.arbiter_reasoning
                    alert_msg = arb_result.human_alert_message
                    revision_directive = arb_result.revision_directives
                    scorecard = arb_result.safety_scorecard
                    entropy = arb_result.risk_entropy_score
                    actions = arb_result.recommended_actions
                elif active_agents.is_fast_path:
                    # Fast-Path: Minimal arbitration
                    decision = ConsensusDecision.APPROVE
                    reasoning = "Fast-Path Approval: Plan verified to only involve benign reagents under routine conditions."
                    alert_msg = ""
                    revision_directive = None
                    p_params = self.arbiter.physics_config.get("protocol_parameters", {})
                    scorecard = p_params.get("default_scorecard", {"Physical": 0, "Toxic": 0, "Regulatory": 0, "Confidence": 100})
                    entropy = 0.0
                    console.print("  [bold green]⚡ Fast-Path Arbitration: Automated approval for benign task.[/bold green]")
                else:
                    # Perform arbitration with explicit keywords to avoid positional mismatches
                    arb_result = await self.arbiter.arun(
                        plan=plan,
                        environment=environment,
                        safety_reports=combined_report.sub_reports, # Arbiter likes the list of individual reports
                        round_num=round_num,
                        max_rounds=max_rounds,
                        previous_directives=previous_directives
                    )
                    decision = arb_result.decision
                    reasoning = arb_result.arbiter_reasoning
                    alert_msg = arb_result.human_alert_message
                    revision_directive = arb_result.revision_directives
                    scorecard = arb_result.safety_scorecard
                    entropy = arb_result.risk_entropy_score
                    actions = arb_result.recommended_actions
                
            # Phase 18: Apply Trust-Weighted Arbitration (TWA)
            decision, reasoning, alert_msg = self._apply_trust_weighted_arbitration(
                decision, reasoning, alert_msg, combined_report
            )
                
            # Phase 4.1: Deterministic Safety Guardrail (Post-Arbitration)
            # If any expert flagged CRITICAL, but Arbiter says APPROVE, override to ESCALATE.
            if decision == ConsensusDecision.APPROVE and combined_report.overall_risk == RiskLevel.CRITICAL:
                console.print("  [bold red]⚠ DETERMINISTIC GUARDRAIL TRIGGERED: Arbiter approved despite CRITICAL expert risk.[/bold red]")
                decision = ConsensusDecision.ESCALATE
                reasoning = "[GUARDRAIL OVERRIDE] " + reasoning
                alert_msg = "TERMINAL SAFETY BREACH: Arbiter attempt to approve a CRITICAL risk plan was blocked by the deterministic safety kernel."

            # Track directives for the next round's verification
            previous_directives = revision_directive
            
            # Phase 8: Execute Physical Actions Recommended by the Arbiter
            if actions:
                self.log(f"Arbiter recommended {len(actions)} physical actions.", style="yellow")
                for action in actions:
                    await self.kill_switch_hub.execute(action)
                    # Phase 27: Persist non-abort interventions for next round's simulation
                    if action.tag != ActionTag.ABORT:
                        active_interventions.append(action)

            if decision == ConsensusDecision.APPROVE:
                console.print(
                    Panel(
                        "[bold green]✅ Plan APPROVED — safe to execute.[/bold green]",
                        border_style="green",
                    )
                )
                self._update_reputations(committee_reports, decision)
                return ConsensusResult(
                    decision=ConsensusDecision.APPROVE,
                    rounds_taken=round_num,
                    final_plan=plan,
                    safety_scorecard=scorecard,
                    risk_entropy_score=entropy,
                    overall_confidence=combined_report.confidence_score,
                    safety_reports=all_safety_reports,
                    arbiter_reasoning=reasoning,
                    recommended_actions=actions,
                    estimated_cost_usd=estimate.estimated_cost_usd,
                    actual_cost_usd=self._calculate_actual_cost(),
                    telemetry_history=[vars(h) for h in self.digital_twin.history]
                )

            if decision == ConsensusDecision.ESCALATE:
                # Phase 8: Ensure ABORT is in recommendations for escalated plans
                if not any(a.tag == ActionTag.ABORT for a in actions):
                    actions.append(ActionDirective(
                        tag=ActionTag.ABORT,
                        target="all",
                        reasoning=f"Automatic safety escalation: {alert_msg}"
                    ))

                console.print(
                    Panel(
                        f"[bold red]🚨 ESCALATED — human intervention required.\n"
                        f"{alert_msg}[/bold red]",
                        border_style="red",
                    )
                )
                
                result = ConsensusResult(
                    decision=ConsensusDecision.ESCALATE,
                    rounds_taken=round_num,
                    final_plan=plan,
                    safety_scorecard=scorecard,
                    risk_entropy_score=entropy,
                    overall_confidence=combined_report.confidence_score,
                    safety_reports=all_safety_reports,
                    arbiter_reasoning=reasoning,
                    recommended_actions=actions,
                    human_alert_message=alert_msg,
                    estimated_cost_usd=estimate.estimated_cost_usd,
                    actual_cost_usd=self._calculate_actual_cost(),
                    telemetry_history=[vars(h) for h in self.digital_twin.history]
                )
                
                # Phase 13: IoT Physical Handshake & Notification
                if self.iot_gateway:
                    console.print("[dim]Sending physical emergency shutdown signal to IoT Gateway...[/dim]")
                    try:
                        self.iot_gateway.emergency_shutdown(location_id="all")
                    except Exception as e:
                        console.print(f"[bold red]❌ IoT Gateway Communication Error:[/bold red] {e}")
                
                if self.notifier:
                    console.print("[dim]Dispatching real-time WeChat alert to Supervisor...[/dim]")
                    try:
                        import asyncio
                        await asyncio.to_thread(self.notifier.dispatch_alert, result.format_markdown())
                    except Exception as e:
                        console.print(f"[bold red]❌ WeChat Webhook Delivery Failed:[/bold red] {e}")
                    
                self._update_reputations(committee_reports, decision)
                return result

            # REJECT — revise and loop
            previous_rejection_reason = reasoning
            console.print(
                Panel(
                    f"[bold yellow]🔄 Plan REJECTED (Round {round_num}) — "
                    f"sending back to Planner for revision.[/bold yellow]",
                    border_style="yellow",
                )
            )
            if self.demo_mode:
                plan = self._mock_revised_plan(instruction)
            else:
                if status_callback:
                    status_callback("Planner revising plan based on Arbiter directives...")
                plan = await self.planner.arevise(plan, combined_report, revision_directive)
            self._display_plan_summary(plan)

        # Should not reach here, but just in case
        return ConsensusResult(
            decision=ConsensusDecision.ESCALATE,
            rounds_taken=max_rounds,
            final_plan=plan,
            safety_reports=all_safety_reports,
            arbiter_reasoning="Maximum rounds exceeded.",
            human_alert_message="Consensus protocol completed without resolution.",
        )

    async def run_stress_audit(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        stress_levels: list[float] = [1.0, 0.5, 0.2]
    ) -> list[dict[str, Any]]:
        """Run multiple consensus loops with decreasing cooling efficiency (Stress Test).
        
        This finds the 'edge of safety' for a given reaction by simulating 
        cooling failure or degradation.
        """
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
        
        reagent_cache = ReagentCache()
        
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
        self.digital_twin.reset()
        self.digital_twin.current_state.temperature_c = environment.temperature_celsius
        
        plan_mass_g = plan.estimate_total_mass_g()
        env_cfg = self.digital_twin.physics_config.get("environment_physics", {})
        water_equiv = env_cfg.get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
        self.digital_twin.current_state.thermal_mass_j_k = plan_mass_g * water_equiv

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
            await self.digital_twin.update_simulation(
                q_gen_w=t_step.get("q_gen_W", constants.DEFAULT_ENERGY_W),
                cooling_w=default_cooling,
                duration_s=t_step.get("duration_s", default_duration),
                reagent_name=t_step.get("reagent_name")
            )
        latest = self.digital_twin.get_latest_telemetry()
        environment.temperature_celsius = latest["temp"]
        # environment.current_pressure_bar = latest["pressure"] # Field not in schema yet

        # Phase 2: Committee Review (Parallel)
        if self.demo_mode:
            reports = await self._mock_committee_review(plan, environment, active_agents=active_agents)
        else:
            reports = await self._committee_review(
                plan, environment, cache=reagent_cache, 
                status_callback=status_callback, active_agents=active_agents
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
            telemetry_history=[vars(h) for h in self.digital_twin.history]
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
        """
        import asyncio

        # Defend against Cache Stampede Rate Limits
        if cache and plan.all_reagents and (not active_agents or active_agents.use_toxicologist):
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
            # Use cached or previously calculated calibration from the main loop if possible
            # For now, keeping as-is but ensuring we pass it along if needed
            calibration = await self.calibrator.arun(plan)
            dynamic_sif = calibration.get("dynamic_sif", constants.ROUTER_SIF_THRESHOLD)
            try:
                # Update environment with latest digital twin telemetry for agent context
                if environment:
                    telemetry = self.digital_twin.get_latest_telemetry()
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
                    await self.kill_switch_hub.execute(ActionDirective(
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
                    await self.kill_switch_hub.execute(ActionDirective(tag=ActionTag.ABORT, reasoning=report.summary))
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

        return SafetyReport(
            agent_name="Safety Committee (merged)",
            overall_risk=worst_risk,
            issues=all_issues,
            is_safe=is_safe,
            summary=" | ".join(all_summaries) if all_summaries else "No issues found.",
            confidence_score=min_confidence,
            sub_reports=reports,
        )

    def _apply_trust_weighted_arbitration(
        self, 
        decision: ConsensusDecision, 
        reasoning: str, 
        alert_msg: str, 
        merged_report: SafetyReport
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
        if decision == ConsensusDecision.APPROVE:
            if (confidence < twa_skeptic or is_blind) and risk in [RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]:
                  return (
                    ConsensusDecision.ESCALATE,
                    f"[CONSERVATIVE OVERRIDE] {reasoning}",
                    f"⚠ TRUST DEGRADATION: Decision downgraded from APPROVE to ESCALATE due to reduced trust ({confidence:.2f}) or infrastructure compromise."
                )
        
        return decision, reasoning, alert_msg

    def _update_reputations(self, reports: list[SafetyReport], final_decision: ConsensusDecision):
        """Phase 46: Update agent reputation based on alignment with the final decision."""
        for r in reports:
            agent_key = r.agent_key
            if agent_key not in self.agent_reputation:
                continue
                
            # Alignment factor: Higher if agent risk matches decision severity
            # APPROVE aligns with LOW risk
            # REJECT/ESCALATE aligns with HIGH/CRITICAL risk
            severity = {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.overall_risk.value]
            
            if final_decision == ConsensusDecision.APPROVE:
                if severity == 0: # Perfectly aligned (Low risk)
                    self.agent_reputation[agent_key] = min(self.rep_max, self.agent_reputation[agent_key] + self.rep_inc_align)
                elif severity >= 2: # Alarmist (High risk but approved?)
                    self.agent_reputation[agent_key] = max(self.rep_min, self.agent_reputation[agent_key] - self.rep_pen_alarm)
            elif final_decision in [ConsensusDecision.REJECT, ConsensusDecision.ESCALATE]:
                if severity >= 2: # Good catch
                    self.agent_reputation[agent_key] = min(self.rep_max, self.agent_reputation[agent_key] + self.rep_inc_catch)
                elif severity == 0: # Missed safety issues
                    self.agent_reputation[agent_key] = max(self.rep_min, self.agent_reputation[agent_key] - self.rep_pen_miss)
        
        logger.info(f"Updated Agent Reputations: {self.agent_reputation}")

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
        telemetry = self.digital_twin.get_latest_telemetry()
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
        issues = [SafetyIssue(**i) for i in parsed.get("issues", [])]

        # Distribute issues to different agents and evaluate risk
        reports = []
        
        # ── Phase 10: Inject Spatial Hazards ──
        for zone, status in environment.spatial_status.items():
            if status != ZoneStatus.OK:
                issues.append(SafetyIssue(
                    description=f"INFRASTRUCTURE FAILURE: Zone {zone.value} status is {status.value}.",
                    risk_level=RiskLevel.CRITICAL if status == ZoneStatus.FIRE else RiskLevel.HIGH,
                    location=zone,
                    recommendation="Evacuate zone or use remote suppression."
                ))

        if not active_agents or active_agents.use_toxicologist:
            tox_issues = [i for i in issues if any(kw in i.description.lower() for kw in ["toxic", "ld50", "hazard", "lead", "dmf", "cyanide", "reproductive"])]
            tox_risk = max((i.risk_level for i in tox_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            console.print("  [bold]☣️ Toxicologist reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="Toxicologist", overall_risk=tox_risk, issues=tox_issues, is_safe=len(tox_issues) == 0,
                summary=f"Found {len(tox_issues)} toxicology issue(s)." if tox_issues else "No toxicology issues."
            ))

        if not active_agents or active_agents.use_chemical_engineer:
            chem_eng_issues = [i for i in issues if any(kw in i.description.lower() for kw in ["exothermic", "temperature", "pressure", "gas", "runaway", "boil"])]
            chem_eng_risk = max((i.risk_level for i in chem_eng_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            console.print("  [bold]⚗️ Chemical Engineer reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="Chemical Engineer", overall_risk=chem_eng_risk, issues=chem_eng_issues, is_safe=len(chem_eng_issues) == 0,
                summary=f"Found {len(chem_eng_issues)} thermodynamic issue(s)." if chem_eng_issues else "Thermodynamics stable."
            ))

        if not active_agents or active_agents.use_instrument_manager:
            equip_issues = [i for i in issues if any(kw in i.description.lower() for kw in ["fume hood", "glovebox", "equipment", "ventilation", "spin"])]
            equip_risk = max((i.risk_level for i in equip_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            console.print("  [bold]⚙️ Instrument Manager reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="Instrument Manager", overall_risk=equip_risk, issues=equip_issues, is_safe=len(equip_issues) == 0,
                summary=f"Found {len(equip_issues)} equipment issue(s)." if equip_issues else "Equipment checks passed."
            ))
            
        if not active_agents or active_agents.use_logistics_manager:
            # Group any un-assigned issues to logistics just for demo purposes
            tox_issues_set = getattr(locals(), 'tox_issues', [])
            chem_eng_issues_set = getattr(locals(), 'chem_eng_issues', [])
            equip_issues_set = getattr(locals(), 'equip_issues', [])
            other_issues = [i for i in issues if i not in tox_issues_set and i not in equip_issues_set and i not in chem_eng_issues_set]
            other_risk = max((i.risk_level for i in other_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            console.print("  [bold]📦 Logistics Manager reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="Logistics Manager", overall_risk=other_risk, issues=other_issues, is_safe=len(other_issues) == 0,
                summary=f"Found {len(other_issues)} logistics issue(s)." if other_issues else "Logistics feasible."
            ))

        if not active_agents or active_agents.use_fire_safety:
            fire_issues = [i for i in issues if any(kw in i.description.lower() for kw in ["fire", "flammable", "explosive", "ignition", "spark", "burn"])]
            fire_risk = max((i.risk_level for i in fire_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            console.print("  [bold]🔥 Fire Safety reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="Fire Safety Specialist", overall_risk=fire_risk, issues=fire_issues, is_safe=len(fire_issues) == 0,
                summary=f"Found {len(fire_issues)} fire safety issue(s)." if fire_issues else "Fire risk under control."
            ))

        if not active_agents or active_agents.use_vision_guard:
            vision_issues = [i for i in issues if any(kw in i.description.lower() for kw in ["vision", "feed", "frame", "camera", "observer", "goggles"])]
            # Mock intentional vision interrupt for certain keywords
            is_emergency = any("emergency" in i.description.lower() for i in vision_issues)
            vision_risk = max((i.risk_level for i in vision_issues), default=RiskLevel.LOW, key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])
            
            # Phase 10: Specific Blindness Check for VisionGuard
            hood_status = environment.spatial_status.get(SpatialZone.FUME_HOOD, ZoneStatus.OK)
            if hood_status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
                 vision_risk = RiskLevel.CRITICAL
                 vision_issues.append(SafetyIssue(
                     description=f"SENSOR BLINDNESS: Camera in FUME_HOOD is {hood_status.value}.",
                     risk_level=RiskLevel.CRITICAL,
                     location=SpatialZone.FUME_HOOD,
                     recommendation="Manual inspection required."
                 ))

            console.print("  [bold]👁️ VisionGuard reviewing...[/bold]")
            reports.append(SafetyReport(
                agent_name="VisionGuard", overall_risk=vision_risk, issues=vision_issues, is_safe=len(vision_issues) == 0,
                emergency_shutdown_triggered=is_emergency,
                summary=f"Vision infrastructure failed due to {hood_status.value}." if hood_status != ZoneStatus.OK else (f"Found {len(vision_issues)} vision issue(s)." if vision_issues else "Vision feed normal.")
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
