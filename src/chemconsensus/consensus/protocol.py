"""Consensus Protocol 鈥?orchestrates the Propose-Critique-Refine loop."""

# NOTE: Committee review and mock/demo logic have been extracted into
# consensus.committee.CommitteeOrchestrator and consensus.demo.DemoProtocol.
# This file retains backward-compatible delegation wrappers.

import asyncio
import logging
import inspect
from typing import Any, Optional

from rich.console import Console
from rich.panel import Panel

from chemconsensus.consensus.finance import FinanceManager
from chemconsensus.consensus.orchestrator import IoTOrchestrator
from chemconsensus.consensus.comms import CommsManager
from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.agents.router import RouterAgent
from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.calibration import SafetyCalibrationAgent
from chemconsensus.agents.corrector import SelfCorrectionAgent
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.consensus.committee import CommitteeOrchestrator
from chemconsensus.consensus.demo import DemoProtocol
from chemconsensus.consensus.engine import ConsensusEngine, StateContext, ConsensusState
from chemconsensus.consensus.reputation import ReputationManager
from chemconsensus.consensus.decision import DecisionEngine
from chemconsensus.config import Config, LLMProvider
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    RevisionDirective,
    SafetyReport,
    SynthesisPlan,
    PhysicsConfidence,
    ActiveAgents,
)
from chemconsensus.tools.reagent_cache import ReagentCache
from chemconsensus.tools.simulator import ChemicalSimulator
from chemconsensus.iot.gateway import BaseIoTGateway
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.tools.recalibrator import RealTimeRecalibrator
from chemconsensus.tools.experience_extractor import ExperienceExtractor
from chemconsensus.consensus.decision_memory import (
    DecisionMemoryCache,
    cache_namespace_from_config,
)

console = Console(highlight=False, emoji_variant="text")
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
        diversity_policy: str | None = "ensemble", # Default to ensemble for safety
    ):
        self.config = config
        if getattr(self.config, "fixed_consensus_rounds", None) is not None:
            self.config.max_consensus_rounds = int(self.config.fixed_consensus_rounds)
        self.demo_mode = demo_mode
        self.diversity_policy = diversity_policy
        
        # Initialize sentinel as early as possible
        from chemconsensus.tools.system_sentinel import SystemSentinel
        self.sentinel = SystemSentinel(config)

        self.planner = PlannerAgent(config)
        self.arbiter = ArbiterAgent(config)
        self.router = RouterAgent(config)
        self.calibrator = SafetyCalibrationAgent(config)
        self.recalibrator = RealTimeRecalibrator(getattr(config, 'physics_engine', {}))
        self.extractor = ExperienceExtractor("data/knowledge_base/thermo/text/experience")
        
        # Orchestrator Decomposition 鈥?Delegated Services
        self.finance_manager = FinanceManager(config, self.planner.physics_config)
        self.comms_manager = CommsManager(config, notifier)
        self.engine = ConsensusEngine(self)
        
        self.iot_orchestrator = IoTOrchestrator(config, iot_gateway=iot_gateway)
        
        # Autonomous Learning Loop Components
        self.corrector = SelfCorrectionAgent(config)
        
        if safety_committee is None:
            self.safety_committee = self._initialize_committee(diversity_policy=self.diversity_policy)
        else:
            self.safety_committee = safety_committee
            
        # Modular Management
        self.reputation_manager = ReputationManager(self.planner.physics_config)
        self.decision_engine = DecisionEngine(self.planner.physics_config)
        # Apply ablation / FPR-sweep threshold overrides from Config
        if getattr(config, "twa_floor_confidence_override", None) is not None:
            self.decision_engine.twa_floor = float(config.twa_floor_confidence_override)
        if getattr(config, "twa_skepticism_override", None) is not None:
            self.decision_engine.twa_skeptic = float(config.twa_skepticism_override)

        agent_keys = [a.agent_key for a in self.safety_committee] + [self.arbiter.agent_key, self.planner.agent_key]
        self.reputation_manager.initialize_agents(agent_keys)
        
        # Resource Management
        self.reagent_cache: ReagentCache = ReagentCache()
        self.simulator = ChemicalSimulator(config)
        self.evaluation_engine = EvaluationEngine(self)

        # Decision Memory Cache 鈥?persists committee conclusions for fast replay
        self.decision_memory = DecisionMemoryCache(
            memory_dir=config.decision_memory_dir,
            enabled=config.decision_memory_enabled,
            ttl_days=config.decision_memory_ttl_days,
            namespace=cache_namespace_from_config(config),
        )
        
        # Extracted orchestrators (Phase 4 decomposition)
        self.committee_orchestrator = CommitteeOrchestrator(
            config=config,
            safety_committee=self.safety_committee,
            arbiter_physics_config=self.arbiter.physics_config,
            iot_orchestrator=self.iot_orchestrator,
            select_optimal_tier=self._select_optimal_tier,
            emit_event=self._emit_event,
            log_fn=self.log,
        )
        self.demo_protocol = DemoProtocol(
            planner=self.planner,
            arbiter_physics_config=self.arbiter.physics_config,
            iot_orchestrator=self.iot_orchestrator,
        )

    async def log(self, message: str, style: str = "bold", event_type: str | None = None, payload: dict[str, Any] | None = None) -> None:
        """Utility for protocol-level logging with rich formatting and event emission."""
        from rich.text import Text

        def _safe_console_print(text: Text) -> None:
            import sys

            encoding = (sys.stdout.encoding or "utf-8").lower()
            if encoding.startswith("gbk"):
                print(text.plain.encode("ascii", errors="replace").decode("ascii"))
                return
            try:
                console.print(text)
            except UnicodeEncodeError:
                print(text.plain.encode("ascii", errors="replace").decode("ascii"))

        log_text = Text()
        log_text.append("  [Consensus] ", style=style)
        log_text.append(message)
        _safe_console_print(log_text)
        if event_type:
            # Always ensure payload has at least the message
            p = (payload or {}).copy()
            if "message" not in p:
                p["message"] = message
            
            # Use callback if available
            callback = getattr(self, '_current_status_callback', None)
            if callback:
                await self._emit_event(event_type, message, payload=p, callback=callback)

    async def _emit_event(self, event_type: str, message: str, payload: dict[str, Any] | None = None, callback: Any = None) -> None:
        """Standardized event emission for UI/Dashboard hooks."""
        if not callback:
            return
        event = {
            "type": event_type,
            "message": message,
            "agent": "ConsensusProtocol",
            "payload": payload or {}
        }
        try:
            res = callback(event)
            if inspect.isawaitable(res):
                await res
        except TypeError:
            # Fallback for old-style string callbacks
            res = callback(message)
            if inspect.isawaitable(res):
                await res

    def _refresh_decision_memory_context(self) -> None:
        """Apply mutable run configuration before each cache lookup."""
        self.decision_memory.enabled = bool(
            getattr(self.config, "decision_memory_enabled", False)
        )
        self.decision_memory.ttl_days = int(
            getattr(self.config, "decision_memory_ttl_days", 30)
        )
        self.decision_memory.namespace = cache_namespace_from_config(self.config)

    def _initialize_committee(self, diversity_policy: str | None = None) -> list[BaseAgent]:
        """Dynamically instantiate the safety committee members via Registry."""
        registry = AgentRegistry()
        return registry.get_all_experts(self.config, diversity_policy=diversity_policy)



    def _select_optimal_tier(self, environment: EnvironmentContext) -> tuple[str | None, LLMProvider | None]:
        """Determine the LLM model and provider for the current context (Hybrid Routing)."""
        from chemconsensus.models.schemas import SafetyTier
        
        # 1. Global Override: If lite_mode is globally forced, use Lite model cross-tier
        if getattr(self.config, "lite_mode", False):
             return self.config.lite_model, self.config.lite_model_provider
             
        # 2. Tier-based Routing
        # If it's an Academic/Educational context, use the Lite model
        if environment.safety_tier == SafetyTier.ACADEMIC:
             return self.config.lite_model, self.config.lite_model_provider
             
        # if it's high-priority research/industrial environment, stay with the Expert model
        if environment.safety_tier in [SafetyTier.RESEARCH, SafetyTier.INDUSTRIAL]:
             return None, None # Use defaults from individual agent configs
             
        # Default to standard expert models defined in agent configs
        return None, None

    async def get_whatif_trajectory(
        self, 
        plan: SynthesisPlan, 
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0
    ) -> list[dict[str, Any]]:
        """Run a lightweight simulation for GUI What-If exploration."""
        from chemconsensus.tools.simulator import ChemicalSimulator
        simulator = ChemicalSimulator(self.config, status_callback=getattr(self, '_current_status_callback', None))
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
        """Execute the full consensus loop (async) from a natural language instruction."""
        self._current_status_callback = status_callback
        
        # 0. Startup Health Check
        await self.sentinel.run_startup_checks()
        if self.sentinel.is_degraded():
            await self.log("鈿狅笍 System is running in DEGRADED mode.", style="bold yellow")
            await self.log(self.sentinel.get_health_report())
        else:
            await self.log("鉁?System Health Check Passed.", style="bold green")

        if environment is None:
            environment = EnvironmentContext(
                humidity_percent=self.config.lab_humidity,
                temperature_celsius=self.config.lab_temperature,
                budget_usd=self.config.lab_budget
            )
        else:
            # Late injection for Absolute Zero compliance
            if environment.humidity_percent is None:
                environment.humidity_percent = self.config.lab_humidity
            if environment.temperature_celsius is None:
                environment.temperature_celsius = self.config.lab_temperature
            if environment.budget_usd is None:
                environment.budget_usd = self.config.lab_budget

        # Config is mutable in supported stress-audit/evaluation workflows.
        self._refresh_decision_memory_context()
        
        await self._emit_event("INIT_PROTOCOL", "Consensus Protocol Initialized", payload={"instruction": instruction}, callback=status_callback)

        console.print(
            Panel(
                f"[bold]Instruction:[/bold] {instruction.title if isinstance(instruction, SynthesisPlan) else instruction}\n"
                f"[bold]Mode:[/bold] {'DEMO (Mock LLM)' if self.demo_mode else 'LIVE (Real LLM)'}",
                title="ChemConsensus Protocols",
                border_style="cyan",
            )
        )

        budget_msg = self.finance_manager.get_summary()
        console.print(f"  [green]{budget_msg}[/green]")

        # 1. Decision Memory Cache 鈥?two-level fast-path lookup.
        #    Level A: instruction-level key (string instructions 鈥?90% case)
        #    Level B: plan-level key (SynthesisPlan instructions 鈥?evaluate_plan path)
        _instruction_text: str | None = None
        if not self.demo_mode:
            if isinstance(instruction, str):
                _instruction_text = instruction
                cached = await self.decision_memory.lookup_by_instruction(
                    instruction, environment,
                )
            elif isinstance(instruction, SynthesisPlan):
                cached = await self.decision_memory.lookup(
                    instruction, environment,
                )
            else:
                cached = None

            if cached is not None:
                await self._emit_event(
                    "CACHE_HIT",
                    "Decision Memory Cache hit 鈥?skipping full committee analysis.",
                    payload={"decision": cached.decision.value, "from_cache": True},
                    callback=status_callback,
                )
                await self.log(
                    "鈿?[DecisionCache] Cache HIT 鈥?returning stored decision.",
                    style="bold cyan",
                )
                return cached

        # 2. Hybrid Routing - Initialize tier for the session
        tier_model, tier_provider = self._select_optimal_tier(environment)
        
        # 3. State Machine Execution
        state_context = StateContext(instruction, environment, tier_model=tier_model, tier_provider=tier_provider)
        final_state = await self.engine.run(state_context)
        
        if final_state in [ConsensusState.SUCCESS, ConsensusState.ESCALATION, ConsensusState.ABORTED]:
            result = state_context.decision_result

            # 4. Finish persistence before returning.  arun() is commonly
            #    called through asyncio.run(), whose loop closes immediately.
            plan_for_cache = result.final_plan if result else None
            if (
                not self.demo_mode
                and result is not None
                and plan_for_cache is not None
            ):
                await self.decision_memory.extract_and_save(
                    plan_for_cache, environment, result,
                    instruction_text=_instruction_text,
                )

            return result
        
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
            await self.log(f"  [Stress Audit] Iteration: {level * 100.0}% cooling efficiency...", style="bold blue")
            # Temporarily modify config for this run
            self.config.default_cooling_w = original_cooling * level
            
            result = await self.arun(instruction, environment)
            stress_results.append({
                "efficiency": level,
                "decision": result.decision.value,
                "max_temp": max([h.get("temperature_c", 0.0) for h in result.telemetry_history]) if result.telemetry_history else 0.0,
                "reasoning": result.arbiter_reasoning
            })
            
            if result.decision == ConsensusDecision.ESCALATE:
                await self.log(f"  [Stress Audit] 鈿狅笍 SAFETY BREACH at {level * 100.0}% cooling efficiency.", style="bold red")
        
        # Restore original config
        self.config.default_cooling_w = original_cooling
        return stress_results

    async def evaluate_plan(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        status_callback: Any = None,
    ) -> ConsensusResult:
        """Evaluate an existing synthesis plan.

        Checks the Decision Memory Cache first; on a hit the full committee
        analysis is skipped.  Successful evaluations are persisted to the
        cache for future reuse.
        """
        _env = environment or EnvironmentContext(
            humidity_percent=self.config.lab_humidity,
            temperature_celsius=self.config.lab_temperature,
            budget_usd=self.config.lab_budget,
        )
        self._refresh_decision_memory_context()

        # Cache lookup (plan-level key)
        if not self.demo_mode:
            cached = await self.decision_memory.lookup(plan, _env)
            if cached is not None:
                await self.log(
                    "鈿?[DecisionCache] evaluate_plan HIT 鈥?returning stored result.",
                    style="bold cyan",
                )
                return cached

        result = await self.evaluation_engine.evaluate(plan, environment, status_callback)

        # Cache save
        if (
            not self.demo_mode
            and result is not None
            and result.final_plan is not None
        ):
            await self.decision_memory.extract_and_save(
                result.final_plan, _env, result,
            )

        return result

    # 鈹€鈹€ Safety Committee 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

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
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None,
    ) -> list[SafetyReport]:
        """Orchestrate parallel review by all active safety agents (delegates to CommitteeOrchestrator)."""
        if self.demo_mode:
            reports = await self._mock_committee_review(
                plan, environment,
                previous_rejection_reasoning=previous_rejection_reasoning,
                active_agents=active_agents,
            )
        else:
            # Sync committee reference in case it was replaced after init (e.g. tests)
            self.committee_orchestrator.safety_committee = self.safety_committee
            reports = await self.committee_orchestrator.review(
                plan=plan,
                environment=environment,
                previous_rejection_reasoning=previous_rejection_reasoning,
                active_agents=active_agents,
                status_callback=status_callback,
                cache=cache,
                parallel=parallel,
                calibration=calibration,
                simulation_trajectory=simulation_trajectory,
                experimental_priors=experimental_priors,
            )

        # Ordered-plan integrity is a deterministic committee member.  It runs
        # after routing, including on a fast path, because dependency/order
        # validity must never depend on which language-model expert was selected.
        from chemconsensus.consensus.plan_integrity import audit_plan_integrity

        integrity_report = audit_plan_integrity(plan, environment)
        if integrity_report is not None and not any(
            report.agent_key == integrity_report.agent_key for report in reports
        ):
            reports.append(integrity_report)
        from chemconsensus.consensus.goal_contract import audit_goal_contract
        goal_contract_report = audit_goal_contract(plan, environment)
        if goal_contract_report is not None and not any(
            report.agent_key == goal_contract_report.agent_key for report in reports
        ):
            reports.append(goal_contract_report)
        return reports

    @staticmethod
    def _check_hard_constraints(merged_report: SafetyReport) -> str | None:
        """Check for terminal issues that require an automatic veto (delegates to CommitteeOrchestrator)."""
        return CommitteeOrchestrator.check_hard_constraints(merged_report)

    def _merge_safety_reports(self, reports: list[SafetyReport]) -> SafetyReport:
        """Merge multiple safety reports (delegates to CommitteeOrchestrator)."""
        return self.committee_orchestrator.merge_safety_reports(reports)

    def _apply_trust_weighted_arbitration(
        self, 
        decision: ConsensusDecision, 
        reasoning: str, 
        alert_msg: str, 
        merged_report: SafetyReport,
        physics_confidence: Optional[PhysicsConfidence] = None,
        assessment_evidence: Any | None = None,
    ) -> tuple[ConsensusDecision, str, str]:
        """Modulate the arbiter's decision based on sensor confidence and risk (Delegated to DecisionEngine)."""
        logger.debug(f"TWA: Inbound Decision: {decision}")
        weighted_conf = self.reputation_manager.get_weighted_confidence(merged_report.sub_reports)
        return self.decision_engine.apply_twa(
            decision, reasoning, alert_msg, merged_report, weighted_conf,
            physics_confidence, assessment_evidence,
        )

    async def _cross_examine(
        self,
        reports: list[SafetyReport],
        plan: Any,
        environment: Any,
        simulation_trajectory: list[Any] | None = None,
        experimental_priors: dict[str, Any] | None = None,
    ) -> list[SafetyReport]:
        """Run a cross-examination round (delegates to CommitteeOrchestrator)."""
        return await self.committee_orchestrator.cross_examine(reports, plan, environment, simulation_trajectory=simulation_trajectory, experimental_priors=experimental_priors)

    def _update_reputations(self, reports: list[SafetyReport], final_decision: ConsensusDecision, physics_confidence: Optional[PhysicsConfidence] = None):
        """Update agent reputation (Delegated to ReputationManager)."""
        self.reputation_manager.update_reputations(reports, final_decision)
        logger.info(f"  [Reputation] Updated scores: {self.reputation_manager.reputations}")

    # 鈹€鈹€ Mock / Demo Mode 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

    def _mock_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock plan for demo mode (delegates to DemoProtocol)."""
        return self.demo_protocol.mock_plan(instruction)

    def _mock_revised_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock revised plan (delegates to DemoProtocol)."""
        return self.demo_protocol.mock_revised_plan(instruction)

    async def _mock_committee_review(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        active_agents: ActiveAgents | None = None,
    ) -> list[SafetyReport]:
        """Generate mock safety reports (delegates to DemoProtocol)."""
        return await self.demo_protocol.mock_committee_review(plan, environment, previous_rejection_reasoning, active_agents)

    async def _mock_arbiter_review(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int,
        max_rounds: int,
        previous_directives: RevisionDirective | None = None,
    ) -> ConsensusResult:
        """Generate mock arbiter decision (delegates to DemoProtocol)."""
        return await self.demo_protocol.mock_arbiter_review(plan, safety_report, round_number, max_rounds, previous_directives)

    # 鈹€鈹€ Display helpers (delegated to consensus.display) 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

    @staticmethod
    def _display_plan_summary(plan: SynthesisPlan) -> None:
        from chemconsensus.consensus.display import display_plan_summary
        display_plan_summary(plan)

    @staticmethod
    def _display_safety_summary(report: SafetyReport) -> None:
        from chemconsensus.consensus.display import display_safety_summary
        display_safety_summary(report)

    @staticmethod
    def _display_decision(decision: ConsensusDecision, reasoning: str) -> None:
        from chemconsensus.consensus.display import display_decision
        display_decision(decision, reasoning)


# Backward-compatible re-export
from chemconsensus.consensus.evaluation import EvaluationEngine  # noqa: F401, E402
