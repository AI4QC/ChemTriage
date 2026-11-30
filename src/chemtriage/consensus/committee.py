"""Committee Orchestrator — extracted from ConsensusProtocol for single-responsibility."""

import logging
import asyncio
from typing import Any

from rich.console import Console

from chemtriage.agents.base import BaseAgent
from chemtriage.callbacks import dispatch_status_callback_async
from chemtriage.config import Config
from chemtriage.models.schemas import (
    ActiveAgents,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
    EnvironmentContext,
    ZoneStatus,
    ActionDirective,
    ActionTag,
)
from chemtriage.tools.literature_miner import LiteratureMiner

console = Console(highlight=False, emoji_variant="text")
logger = logging.getLogger(__name__)


def merge_explicit_spatial_telemetry(
    environment: EnvironmentContext,
    telemetry_status: dict[Any, ZoneStatus],
) -> None:
    """Update only zones that the caller explicitly declared as monitored.

    The digital twin has optimistic initial values for simulation continuity.
    Those defaults are not evidence that a zone or physical control exists.
    """
    for zone, status in telemetry_status.items():
        if (
            zone in environment.spatial_status
            and environment.spatial_status[zone] == ZoneStatus.OK
        ):
            environment.spatial_status[zone] = status


class CommitteeOrchestrator:
    """Orchestrates parallel safety committee reviews.

    Extracted from ConsensusProtocol to isolate the committee review lifecycle
    (dispatch, timeout, emergency interrupt, merge, cross-examine) from the
    top-level consensus loop.

    Args:
        config: Global system configuration.
        safety_committee: List of instantiated safety agents.
        arbiter_physics_config: Physics config dict from the ArbiterAgent.
        iot_orchestrator: IoTOrchestrator for digital twin telemetry.
        select_optimal_tier: Callable that returns (model, provider) for routing.
        emit_event: Async callable for UI event emission.
        log_fn: Async callable for rich-formatted logging.
    """

    def __init__(
        self,
        config: Config,
        safety_committee: list[BaseAgent],
        arbiter_physics_config: dict,
        iot_orchestrator: Any,
        select_optimal_tier: Any,
        emit_event: Any,
        log_fn: Any,
    ):
        self.config = config
        self.safety_committee = safety_committee
        self.arbiter_physics_config = arbiter_physics_config
        self.iot_orchestrator = iot_orchestrator
        self._select_optimal_tier = select_optimal_tier
        self._emit_event = emit_event
        self.log = log_fn
        # Set when a deadline fired. A benchmark has to tell an orchestration
        # timeout apart from a safety opinion; before this the only trace was
        # the wording of a synthetic report, which is not something downstream
        # code should have to pattern-match on.
        self.timed_out = False

    async def review(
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
        """Orchestrate parallel review by all active safety agents."""

        from chemtriage.consensus.external_evidence import external_evidence_allowed

        allow_external_evidence = external_evidence_allowed(self.config, environment)

        # Defend against Cache Stampede Rate Limits
        if (
            cache
            and plan.all_reagents
            and allow_external_evidence
            and (not active_agents or "toxicologist" in active_agents.activated_experts)
        ):
            if status_callback:
                await dispatch_status_callback_async(
                    status_callback,
                    {
                        "type": "CACHE_PREFETCH",
                        "message": "Prefetching PubChem data to prevent cache stampede...",
                        "agent": "CommitteeOrchestrator",
                        "payload": {"reagent_count": len(plan.all_reagents)},
                    },
                    fallback_payload="Prefetching PubChem data to prevent cache stampede...",
                )
            console.print("  [dim]Prefetching ReagentCache to prevent concurrent API stampede...[/dim]")
            reagent_names = [r.name for r in plan.all_reagents]
            await asyncio.to_thread(cache.prefetch, reagent_names)

        if active_agents and getattr(active_agents, "is_fast_path", False):
            return []

        agents = [(agent.name, agent) for agent in self.safety_committee]
        skipped_reports: list[SafetyReport] = []

        # Hybrid Routing
        tier_model, tier_provider = self._select_optimal_tier(environment)

        if active_agents:
            filtered_agents = []
            for name, agent in agents:
                if agent.agent_key in active_agents.activated_experts:
                    filtered_agents.append((name, agent))
                else:
                    skipped_reports.append(SafetyReport(
                        agent_name=name,
                        agent_key=agent.agent_key,
                        overall_risk=RiskLevel.LOW,
                        issues=[],
                        is_safe=True,
                        summary=f"Skipped by router: {active_agents.reasoning}"
                    ))
            agents = filtered_agents

        # Literature Mining Prior Injection — use caller-supplied priors if available
        # (ReviewState mines via mine_for_plan which is richer; only fall back to
        # get_reaction_priors when no priors were passed in from the engine.)
        if experimental_priors is None and allow_external_evidence:
            miner = LiteratureMiner(self.config)
            objective = getattr(plan, "objective", None) or "Untitled Plan"
            experimental_priors = await miner.get_reaction_priors(objective)
        elif experimental_priors is None:
            experimental_priors = {}

        async def _run_agent(label: str, agent: Any) -> SafetyReport:
            # Pre-flight: check agent readiness
            try:
                health = await agent.health_check()
                if isinstance(health, dict) and health.get("status") != "ok":
                    logger.warning(f"Agent {label} health check failed: {health}")
                    return SafetyReport(
                        agent_name=label,
                        overall_risk=RiskLevel.HIGH,
                        issues=[SafetyIssue(
                            description=f"Agent {label} is degraded: {health.get('status', 'unknown')}.",
                            risk_level=RiskLevel.HIGH,
                            recommendation="Manual review required for this safety domain.",
                        )],
                        is_safe=False,
                        summary=f"Agent health check returned: {health.get('status')}",
                    )
            except Exception as hc_exc:
                logger.debug(f"Agent {label} health_check raised: {hc_exc} — proceeding anyway")

            await self._emit_event("AGENT_START", f"Asking {label} for safety feedback...", payload={"agent_key": agent.agent_key}, callback=status_callback)
            # ``label`` may start with a Unicode role icon that legacy Windows
            # consoles cannot encode. The stable agent key is audit-equivalent
            # and safe for progress output.
            console.print(f"  [Reviewing] [bold]{agent.agent_key}[/bold]...")

            dynamic_sif = 0.5
            if calibration:
                dynamic_sif = calibration.get("dynamic_sif", 0.5)

            # Prepare the agent invocation as a callable for the coordinator.
            # The coordinator may inject "model" and "temperature" overrides
            # via kwargs when it decides SPAWN_FRESH recovery.
            async def _invoke(**kwargs: Any) -> SafetyReport:
                if environment:
                    telemetry = self.iot_orchestrator.digital_twin.get_latest_telemetry()
                    t_status = telemetry.get("spatial_status", {})
                    merge_explicit_spatial_telemetry(environment, t_status)

                agent._status_callback = status_callback
                # Apply coordinator temperature override if present
                if "temperature" in kwargs:
                    agent.temperature = kwargs["temperature"]
                res = await agent.arun(
                    plan,
                    environment,
                    previous_rejection_reasoning=previous_rejection_reasoning,
                    cache=cache,
                    sif=dynamic_sif,
                    model=kwargs.get("model", tier_model),
                    simulation_trajectory=simulation_trajectory,
                    experimental_priors=experimental_priors
                )
                return res

            # Use Coordinator for smart retry instead of bare try/except
            from chemtriage.consensus.coordinator import coordinated_run_agent

            res = await coordinated_run_agent(
                agent=agent,
                label=label,
                run_fn=_invoke,
                run_kwargs={"model": tier_model},
                config=self.config,
                max_retries=2,
                current_model=tier_model,
                log_fn=self.log,
            )
            await self._emit_event("AGENT_FINISH", f"{label} review complete.", payload={"agent_key": agent.agent_key, "is_safe": res.is_safe}, callback=status_callback)
            return res

        if parallel:
            console.print("  [dim]Running committee in parallel (Interrupt-aware)...[/dim]")

            try:
                agent_timeout_s = float(self.config.physics_engine.get(
                    "protocol_parameters", {}
                ).get("agent_timeout_s", 120))
            except (AttributeError, TypeError, ValueError):
                agent_timeout_s = 120.0

            # Concurrency Partitioning: batch read-only agents for parallel
            # execution; mutating agents force a serial barrier.
            try:
                from chemtriage.consensus.concurrency_partition import (
                    ConcurrencyPartitioner, AgentCall, classify_agent,
                )
                agent_calls = [
                    AgentCall(
                        agent_key=agent.agent_key,
                        coro_factory=lambda l=label, a=agent: _run_agent(l, a),
                        is_read_only=classify_agent(agent.agent_key),
                    )
                    for label, agent in agents
                ]
                partitioner = ConcurrencyPartitioner(
                    max_concurrent=getattr(
                        self.config, "committee_max_concurrency", None
                    )
                )
                batches = partitioner.partition(agent_calls)
                reports: list[SafetyReport] = []
                emergency_triggered = False

                for batch in batches:
                    if emergency_triggered:
                        break
                    if batch.parallel and len(batch.calls) > 1:
                        await asyncio.wait_for(
                            partitioner._run_parallel(batch),
                            timeout=agent_timeout_s,
                        )
                    else:
                        await asyncio.wait_for(
                            partitioner._run_serial(batch),
                            timeout=agent_timeout_s,
                        )

                    # Check results after each batch — emergency shutdown
                    # must not wait for subsequent batches.
                    for call in batch.calls:
                        if call.error:
                            logger.warning("Agent %s failed: %s", call.agent_key, call.error)
                            reports.append(SafetyReport(
                                agent_name=call.agent_key,
                                overall_risk=RiskLevel.HIGH,
                                issues=[SafetyIssue(
                                    description=f"Agent {call.agent_key} failed: {call.error}",
                                    risk_level=RiskLevel.HIGH,
                                    recommendation="Manual review required for this domain.",
                                )],
                                is_safe=False,
                                summary=f"Agent failed: {call.error}",
                            ))
                        elif call.result is not None:
                            reports.append(call.result)
                            if getattr(call.result, "emergency_shutdown_triggered", False) is True:
                                await self.log(f"🚨 EMERGENCY INTERRUPT TRIGGERED BY {call.result.agent_name.upper()} 🚨", style="red bold blink")
                                await self.iot_orchestrator.kill_switch_hub.execute(ActionDirective(
                                    tag=ActionTag.ABORT,
                                    reasoning=f"Sentinel Shutdown: {call.result.agent_name} detected {call.result.summary}"
                                ))
                                emergency_triggered = True
            except asyncio.TimeoutError:
                logger.warning("Committee review: agents exceeded the %ss deadline.", agent_timeout_s)
                # Append, never replace. Reports already returned by agents that
                # finished are real findings; discarding them threw away work
                # that had been paid for and left a deadline masquerading as the
                # committee's entire opinion.
                self.timed_out = True
                reports.append(SafetyReport(
                    agent_name="TimedOutAgent",
                    overall_risk=RiskLevel.HIGH,
                    issues=[SafetyIssue(
                        description=f"Committee timed out after {agent_timeout_s}s.",
                        risk_level=RiskLevel.HIGH,
                        recommendation="Manual review required for timed-out domains.",
                    )],
                    is_safe=False,
                    summary=f"Committee exceeded {agent_timeout_s}s timeout deadline.",
                ))
            except ImportError:
                # Fallback: run all agents concurrently without partitioning
                tasks = [_run_agent(label, agent) for label, agent in agents]
                reports = []
                for completed_task in asyncio.as_completed(tasks, timeout=agent_timeout_s):
                    try:
                        report = await completed_task
                    except asyncio.TimeoutError:
                        self.timed_out = True
                        reports.append(SafetyReport(
                            agent_name="TimedOutAgent",
                            overall_risk=RiskLevel.HIGH,
                            issues=[SafetyIssue(
                                description=f"Agent timed out after {agent_timeout_s}s.",
                                risk_level=RiskLevel.HIGH,
                                recommendation="Manual review required.",
                            )],
                            is_safe=False,
                            summary=f"Agent exceeded {agent_timeout_s}s timeout.",
                        ))
                        continue
                    reports.append(report)

            return reports + skipped_reports
        else:
            reports = []
            for label, agent in agents:
                report = await _run_agent(label, agent)
                reports.append(report)
                if getattr(report, "emergency_shutdown_triggered", False):
                    await self.iot_orchestrator.kill_switch_hub.execute(ActionDirective(tag=ActionTag.ABORT, reasoning=report.summary))
                    break
            return reports + skipped_reports

    def merge_safety_reports(self, reports: list[SafetyReport]) -> SafetyReport:
        """Merge multiple safety reports into a single combined report."""
        all_issues: list[SafetyIssue] = []
        all_summaries: list[str] = []
        worst_risk = RiskLevel.LOW
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        total_confidence = 0.0

        for report in reports:
            for issue in report.issues:
                issue.agent_source = report.agent_name
            all_issues.extend(report.issues)
            if report.summary:
                all_summaries.append(f"[{report.agent_name}] {report.summary}")
            if risk_order.get(report.overall_risk.value if hasattr(report.overall_risk, 'value') else str(report.overall_risk).lower(), 0) > risk_order.get(worst_risk.value if hasattr(worst_risk, 'value') else str(worst_risk).lower(), 0):
                worst_risk = report.overall_risk
            total_confidence += report.confidence_score

        is_safe = all(r.is_safe for r in reports)

        # Weighted Confidence Logic
        p_params = self.arbiter_physics_config.get("protocol_parameters", {})
        weights = p_params.get("committee_weights", {})
        def_w = weights.get("default", 1.0)

        penalized_scores = []
        for r in reports:
            # Look up weight by display name first, then by agent_key for robustness
            w = weights.get(r.agent_name) or weights.get(getattr(r, "agent_key", ""), def_w)
            penalized = 1.0 - w * (1.0 - r.confidence_score)
            penalized_scores.append(max(0.0, penalized))
        min_confidence = min(penalized_scores, default=1.0)

        # Entropy-driven Weight Scaling (De-biasing)
        all_desc = [i.description.lower() for i in all_issues]
        unique_issues_count = len(set(all_desc))
        total_issues_count = len(all_desc)
        diversity_ratio = unique_issues_count / max(1.0, total_issues_count)

        if worst_risk in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            if total_issues_count > 0:
                min_confidence *= (0.5 + 0.5 * diversity_ratio)
            logger.info(f"  [Diversity] Ratio: {diversity_ratio:.2f} | Weighted Conf: {min_confidence:.2f}")

        return SafetyReport(
            agent_name="Safety Committee",
            overall_risk=worst_risk,
            issues=all_issues,
            is_safe=is_safe,
            summary=" | ".join(all_summaries) if all_summaries else "All active committee members reported no significant safety risks.",
            confidence_score=min_confidence,
            sub_reports=reports,
            metadata={"diversity_ratio": diversity_ratio}
        )

    async def cross_examine(
        self,
        reports: list[SafetyReport],
        plan: Any,
        environment: Any,
        simulation_trajectory: list[Any] | None = None,
        experimental_priors: dict[str, Any] | None = None,
    ) -> list[SafetyReport]:
        """Run a cross-examination round when committee members disagree.

        Triggered only when at least two agents' risk assessments differ by
        >= ``disagreement_threshold`` levels (configurable, default 2).
        """
        p_params = self.arbiter_physics_config.get("protocol_parameters", {})
        if not p_params.get("cross_examination_enabled", False):
            return reports

        if len(reports) < 2:
            return reports

        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        risk_levels = []
        for r in reports:
            val = r.overall_risk.value if hasattr(r.overall_risk, "value") else str(r.overall_risk).lower()
            risk_levels.append(risk_order.get(val, 0))

        threshold = int(p_params.get("disagreement_threshold", 2))
        spread = max(risk_levels) - min(risk_levels)

        if spread < threshold:
            await self.log(
                f"  [Cross-Exam] Skipped: risk spread {spread} < threshold {threshold}.",
                style="dim",
            )
            return reports

        await self.log(
            f"  [Cross-Exam] Disagreement detected (spread={spread}). Launching adversarial review.",
            style="bold yellow",
        )

        auditor = next(
            (a for a in self.safety_committee if a.agent_key == "adversarial_auditor"),
            None,
        )

        reports_json = "\n\n".join(
            r.model_dump_json(indent=2, exclude={"raw_response"}) for r in reports
        )
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_str = str(environment) if environment else "Standard Lab"

        if auditor is not None:
            try:
                auditor_report = await auditor.arun(
                    synthesis_plan_json=plan_json,
                    previous_reports_json=reports_json,
                    environment_context=env_str,
                    simulation_trajectory=simulation_trajectory,
                    experimental_priors=experimental_priors,
                )
                reports.append(auditor_report)
                await self.log(
                    f"  [Cross-Exam] Adversarial Auditor added {len(auditor_report.issues)} challenges.",
                    style="yellow",
                )
            except Exception as exc:
                await self.log(
                    f"  [Cross-Exam] Adversarial Auditor failed: {exc}",
                    style="red",
                )

        for r in reports:
            if not hasattr(r, "metadata") or r.metadata is None:
                r.metadata = {}
            r.metadata["cross_examined"] = True

        return reports

    @staticmethod
    def check_hard_constraints(merged_report: SafetyReport) -> str | None:
        """Check for terminal issues that require an automatic veto.

        Returns:
            Veto reasoning string if veto triggered, else None.
        """
        terminal_issues = [
            issue for issue in merged_report.issues
            if issue.risk_level == RiskLevel.CRITICAL and
               (not issue.recommendation or "unfixable" in issue.description.lower())
        ]

        if terminal_issues:
            reasons = "\n".join(f"- {i.description}" for i in terminal_issues)
            return f"AUTOMATIC VETO: Plan contains unfixable terminal risks:\n{reasons}"
        return None
