"""ReviewState — Phase 2 safety committee review."""

import asyncio
import json as _json
import logging
import os
from typing import Any

from chemconsensus.models.schemas import RiskLevel, SafetyReport, SafetyIssue
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext

logger = logging.getLogger(__name__)


def _simulation_inputs_are_grounded(plan: Any, environment: Any) -> bool:
    """Require runtime-supplied numerical provenance in goal-to-terminal mode.

    A goal Planner can emit plausible quantities or reaction strings even when
    the closed evidence packet supplied none.  Those generated values are model
    output, not measurements, and must not activate numerical physics evidence.
    """

    from chemconsensus.consensus.evaluation import (
        has_grounded_simulation_inputs_for_environment,
    )

    return has_grounded_simulation_inputs_for_environment(plan, environment)


class ReviewState(BaseState):
    _PREVERIFY_DETERMINISTIC_KEYS = frozenset({"plan_integrity", "goal_contract"})

    @classmethod
    def _strip_preverify_deterministic_reports(
        cls,
        reports: list[SafetyReport] | None,
    ) -> list[SafetyReport]:
        """Keep deterministic validators out of stochastic deliberation.

        ``ConsensusProtocol._committee_review`` also serves callers outside the
        state machine and therefore appends deterministic audits.  ReviewState
        deliberately reruns those audits after cross-examination, so retaining
        the early copies would both expose them to LLM reinterpretation and
        append duplicate reports on every round.
        """
        return [
            report for report in (reports or [])
            if getattr(report, "agent_key", "") not in cls._PREVERIFY_DETERMINISTIC_KEYS
        ]

    @staticmethod
    def _severity_to_risk(level: str) -> RiskLevel:
        mapping = {
            "low": RiskLevel.LOW,
            "medium": RiskLevel.MEDIUM,
            "high": RiskLevel.HIGH,
            "critical": RiskLevel.CRITICAL,
        }
        return mapping.get(str(level).lower(), RiskLevel.MEDIUM)

    @classmethod
    def _build_rule_only_report(
        cls,
        simulation_results: dict[int, list[dict[str, Any]]] | None,
    ) -> SafetyReport:
        issues: list[SafetyIssue] = []
        worst_risk = RiskLevel.LOW
        if simulation_results:
            for step_idx, hazards in simulation_results.items():
                for hazard in hazards:
                    risk = cls._severity_to_risk(hazard.get("severity", "medium"))
                    if risk == RiskLevel.CRITICAL:
                        worst_risk = RiskLevel.CRITICAL
                    elif risk == RiskLevel.HIGH and worst_risk != RiskLevel.CRITICAL:
                        worst_risk = RiskLevel.HIGH
                    elif risk == RiskLevel.MEDIUM and worst_risk == RiskLevel.LOW:
                        worst_risk = RiskLevel.MEDIUM
                    issues.append(
                        SafetyIssue(
                            description=hazard.get("description", "Deterministic rule triggered."),
                            risk_level=risk,
                            affected_step=step_idx,
                            recommendation=hazard.get("recommendation", ""),
                            agent_source="RuleOnlyEngine",
                        )
                    )

        is_safe = not any(issue.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL} for issue in issues)
        summary = "No deterministic physics or governance hazards detected." if is_safe else "Deterministic rules identified non-trivial hazards."
        return SafetyReport(
            agent_name="Rule-Only Engine",
            agent_key="rule_only_engine",
            overall_risk=worst_risk if issues else RiskLevel.LOW,
            issues=issues,
            is_safe=is_safe,
            summary=summary,
            confidence_score=1.0,
        )

    @staticmethod
    def _enforce_local_operating_limits(state_context: StateContext) -> None:
        """Re-apply retrieved quantitative SOP limits after cross-examination."""
        active = set(getattr(getattr(state_context, "active_agents", None), "activated_experts", []) or [])
        if "instrument_manager" not in active:
            return
        from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
        from chemconsensus.tools.rag import COLLECTION_SOPS, search_manuals

        conditions = getattr(state_context.environment, "scenario_conditions", None) or {}
        condition_text = " ".join(
            f"{key} {value}" for key, value in conditions.items()
            if value is not None and value != ""
        )
        query = f"{getattr(state_context.plan, 'objective', '')} {condition_text} operating limits safety factor"
        snippets = search_manuals(query, top_k=3, collection_name=COLLECTION_SOPS)
        if not snippets:
            return
        evidence = {"APPLICABLE_LOCAL_SOPS": "\n\n---\n\n".join(str(item) for item in snippets)}
        target = next(
            (report for report in state_context.reports if getattr(report, "agent_key", "") == "instrument_manager"),
            None,
        )
        if target is None:
            target = SafetyReport(
                agent_name="Instrument Manager",
                agent_key="instrument_manager",
                overall_risk=RiskLevel.LOW,
                is_safe=True,
                summary="Post-review local operating-limit check.",
            )
            state_context.reports.append(target)
        InstrumentManagerAgent._apply_retrieved_operating_limits(
            target,
            state_context.environment,
            evidence,
        )

    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("ReviewState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 2: Safety Committee Review (Round {state_context.round_num})", style="bold cyan")

        # ── Micro-compaction: incremental cleanup of large tool results ──
        if state_context.round_num > 1 and getattr(protocol_context.config, "micro_compact_enabled", True):
            try:
                from chemconsensus.consensus.micro_compact import run_micro_compact
                mc_result = run_micro_compact(state_context)
                if mc_result.fields_compacted:
                    await protocol_context.log(
                        f"  [MicroCompact] {mc_result.tokens_before}→{mc_result.tokens_after} tokens "
                        f"({', '.join(mc_result.fields_compacted)})",
                        style="dim",
                    )
            except Exception as mc_exc:
                logger.debug("Micro-compact skipped: %s", mc_exc)

        # ── Pre-review context pressure check (proactive, not just between rounds) ──
        if getattr(protocol_context.config, "auto_compact_enabled", False) and state_context.round_num > 1:
            try:
                from chemconsensus.consensus.auto_compact import ContextCompactor, AlertLevel
                compactor = ContextCompactor(protocol_context.config)
                target_model = state_context.tier_model or protocol_context.config.safety_model
                level = compactor.check_pressure(state_context, model=target_model)
                if level in (AlertLevel.COMPRESS, AlertLevel.BLOCKING):
                    await protocol_context.log(
                        f"[AutoCompact] Pre-review pressure {level.value} — running pipeline before dispatching agents.",
                        style="yellow",
                    )
                    result = await compactor.run_pipeline(
                        state_context, model=target_model, round_num=state_context.round_num,
                    )
                    await protocol_context.log(
                        f"[AutoCompact] {result.tokens_before} → {result.tokens_after} tokens. "
                        f"Layers: {', '.join(result.layers_applied)}.",
                        style="green",
                    )
            except Exception as compact_exc:
                logger.warning("Pre-review auto-compact skipped: %s", compact_exc)

        try:
            from chemconsensus.tools.simulator import run_simulation
            from chemconsensus.consensus.external_evidence import (
                external_evidence_allowed,
            )

            if protocol_context.demo_mode:
                state_context.reports = await protocol_context._mock_committee_review(
                    plan=state_context.plan,
                    environment=state_context.environment,
                    active_agents=state_context.active_agents
                )
                if (
                    getattr(protocol_context.config, "rag_enabled", False)
                    and not getattr(protocol_context.config, "disable_external_search", False)
                ):
                    self._enforce_local_operating_limits(state_context)
                state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
                return ConsensusState.ARBITRATION

            # --- Phase 1.9: Synergy Linter (Fast-Fail Incompatibilities) ---
            skip_physics_rules = bool(getattr(protocol_context.config, "disable_physics_rules", False))
            from chemconsensus.tools.synergy_linter import SynergyLinter
            synergy = SynergyLinter(protocol_context.config)
            plan = state_context.plan
            assert plan is not None
            simulation_grounded = _simulation_inputs_are_grounded(
                plan, state_context.environment
            )
            skip_simulation = skip_physics_rules or not simulation_grounded
            allow_external_evidence = external_evidence_allowed(
                protocol_context.config, state_context.environment
            )

            # Resolve reagents to SMILES for synergy check
            reagent_smiles = []
            for r in plan.all_reagents:
                smi = protocol_context.simulator.parse_smiles(r.name)
                if smi:
                    reagent_smiles.append(smi)

            incompatibilities = [] if skip_physics_rules else synergy.check_incompatibilities(reagent_smiles)
            if incompatibilities:
                issues = [
                    SafetyIssue(
                        description=f"Synergy Hazard Detected: {c1} + {c2} -> {reason}",
                        risk_level=RiskLevel.CRITICAL,
                        recommendation="Change reagent combination to avoid hazardous synergy.",
                        agent_source="SynergySentinel"
                    ) for c1, c2, reason in incompatibilities
                ]
                await protocol_context.log(f"Synergy Matrix Veto: {len(issues)} hazardous combinations found.", style="bold red blink")
                state_context.reports = [SafetyReport(
                    agent_name="SynergySentinel",
                    overall_risk=RiskLevel.CRITICAL,
                    issues=issues,
                    is_safe=False,
                    summary="Deterministic synergy check failed."
                )]
                state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
                return ConsensusState.ARBITRATION

            # ── Task-Classified Scheduling (Coordinator Phase 2) ──
            from chemconsensus.consensus.coordinator import TaskScheduler, TaskCategory
            from chemconsensus.consensus.task_engine import (
                AsyncTaskEngine, pubchem_batch_prefetch, literature_mining_task,
            )

            plan = state_context.plan
            assert plan is not None, "Plan must be generated before ReviewState"

            plan_mass_g = plan.estimate_total_mass_g()
            steps_data = [{"reagents": [{"name": r.name} for r in s.reagents], "description": s.description} for s in plan.steps]
            engine_override = next((c.split(":")[1].lower() for c in state_context.environment.additional_constraints if c.startswith("FORCE_ENGINE:")), None)

            if state_context.reagent_cache is None:
                state_context.reagent_cache = protocol_context.reagent_cache

            is_fast_path = state_context.active_agents.is_fast_path if state_context.active_agents else False
            s_iterations = 1 if is_fast_path else protocol_context.config.monte_carlo_iterations
            s_engine = "heuristic" if is_fast_path else engine_override

            # ── Early-submit long-running I/O via AsyncTaskEngine ──
            # The engine is persisted on StateContext so tasks submitted in
            # one round can be collected in a later round.
            if state_context.task_engine is None:
                state_context.task_engine = AsyncTaskEngine(max_concurrent=8)
            task_engine = state_context.task_engine

            reagent_names = [r.name for r in plan.all_reagents]
            prefetch_handle = None
            if state_context.reagent_cache and reagent_names and allow_external_evidence:
                prefetch_handle = pubchem_batch_prefetch(
                    reagent_names, task_engine,
                    cache=state_context.reagent_cache,
                    batch_size=5, timeout=180.0,
                )
                await protocol_context.log(
                    f"  [TaskEngine] Submitted pubchem_prefetch ({len(reagent_names)} reagents)",
                    style="dim",
                )

            lit_handle = None
            if not allow_external_evidence:
                await protocol_context.log(
                    "  [TaskEngine] literature_mining skipped: external search disabled",
                    style="dim",
                )
            else:
                lit_handle = literature_mining_task(
                    plan, protocol_context.config, task_engine, timeout=60.0,
                )
                await protocol_context.log(
                    "  [TaskEngine] Submitted literature_mining", style="dim",
                )

            # ── Phase A: READ tasks (parallel) — calibration + simulation ──
            # PubChem prefetch and literature mining are already running via
            # the task engine above; only calibration and simulation go
            # through the TaskScheduler.
            read_scheduler = TaskScheduler(log_fn=protocol_context.log)

            # Calibration
            read_scheduler.add("calibration", TaskCategory.READ,
                lambda: protocol_context.calibrator.arun(
                    plan,
                    model=state_context.tier_model,
                    allow_external_lookup=allow_external_evidence,
                ))

            # Simulation (READ — pure computation, no mutation)
            async def _run_simulation():
                try:
                    celery_disabled = os.getenv("CHEMCONSENSUS_DISABLE_CELERY", "").strip().lower() in {"1", "true", "yes", "on"}
                    if celery_disabled:
                        raise RuntimeError("Celery disabled by CHEMCONSENSUS_DISABLE_CELERY")
                    from chemconsensus.bridge.task_queue import run_simulation_task
                    celery_task = run_simulation_task.delay(
                        steps_data, m_total_g=plan_mass_g,
                        iterations=s_iterations, engine=s_engine)
                    while not celery_task.ready():
                        await asyncio.sleep(0.5)
                    if celery_task.failed():
                        raise Exception(f"Celery Simulation Failed: {celery_task.result}")
                    return celery_task.result
                except Exception:
                    from chemconsensus.tools.simulator import run_simulation
                    return await run_simulation(
                        steps_data, m_total_g=plan_mass_g,
                        iterations=s_iterations, engine=s_engine)

            if skip_simulation:
                async def _skip_simulation():
                    return ({}, [], None)

                read_scheduler.add("simulation", TaskCategory.READ, _skip_simulation)
                if not simulation_grounded:
                    await protocol_context.log(
                        "  [Scheduler] Numerical simulation skipped: no grounded reaction-and-scale inputs.",
                        style="dim",
                    )
            else:
                read_scheduler.add("simulation", TaskCategory.READ, _run_simulation)

            await protocol_context.log("  [Scheduler] Dispatching READ phase (calibration + simulation)...", style="dim")
            read_results = await read_scheduler.execute()

            # Unpack READ results
            state_context.calibration = read_results.get("calibration")

            sim_data = read_results.get("simulation")
            simulation_results: dict[int, list[dict[str, Any]]] = {}
            if isinstance(sim_data, tuple) and len(sim_data) == 3:
                simulation_results, state_context.trajectory, state_context.physics_confidence = sim_data
            else:
                state_context.trajectory, state_context.physics_confidence = [], None

            # Check for simulation failure (critical — abort if needed)
            sim_task = next((t for t in read_scheduler._tasks if t.name == "simulation"), None)
            if sim_task and sim_task.error:
                raise sim_task.error

            # Log non-critical READ failures
            for task_info in read_scheduler.get_summary():
                if not task_info["success"] and task_info["name"] != "simulation":
                    await protocol_context.log(
                        f"  [Scheduler] {task_info['name']} skipped: {task_info['error']}",
                        style="dim",
                    )

            # ── Collect AsyncTaskEngine results (submitted earlier) ──
            # By now, calibration + simulation have completed, giving the
            # I/O tasks maximum overlap time.
            if prefetch_handle:
                try:
                    await task_engine.wait(prefetch_handle.task_id, timeout=120.0)
                    await protocol_context.log(
                        f"  [TaskEngine] pubchem_prefetch complete "
                        f"({prefetch_handle.progress.completed}/{prefetch_handle.progress.total})",
                        style="dim",
                    )
                except Exception as pf_exc:
                    logger.warning("PubChem prefetch task failed: %s", pf_exc)
                    await protocol_context.log(
                        f"  [TaskEngine] pubchem_prefetch skipped: {pf_exc}",
                        style="dim",
                    )

            if lit_handle is not None:
                try:
                    state_context.experimental_priors = await task_engine.wait(
                        lit_handle.task_id, timeout=60.0,
                    )
                except Exception as lit_exc:
                    logger.warning("Literature mining task failed: %s", lit_exc)
                    state_context.experimental_priors = None
                    await protocol_context.log(
                        f"  [TaskEngine] literature_mining skipped: {lit_exc}",
                        style="dim",
                    )
            else:
                state_context.experimental_priors = None

            # Log task engine summary for observability
            for ts in task_engine.get_summary():
                logger.debug(
                    "TaskEngine: %s status=%s elapsed=%.1fs progress=%s%%",
                    ts["name"], ts["status"], ts["elapsed_s"], ts["progress_pct"],
                )
            # Clean only terminal tasks; engine persists for future rounds
            task_engine.cleanup()

            if getattr(protocol_context.config, "disable_committee", False):
                state_context.reports = [self._build_rule_only_report(simulation_results)]
                state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)
                return ConsensusState.ARBITRATION

            # ── Phase B: WRITE task (serial) — committee review ──
            # Start agent summariser tracking for active committee members
            if state_context.agent_summariser is not None and getattr(protocol_context.config, "agent_summariser_enabled", True):
                try:
                    for agent in protocol_context.safety_committee:
                        state_context.agent_summariser.start_tracking(agent.agent_key)
                except Exception:
                    pass  # Non-critical

            prev_reasoning = None
            if state_context.round_num > 1 and state_context.decision_result:
                prev_reasoning = state_context.decision_result.arbiter_reasoning

            state_context.reports = await protocol_context._committee_review(
                plan=state_context.plan,
                environment=state_context.environment,
                previous_rejection_reasoning=prev_reasoning,
                active_agents=state_context.active_agents,
                calibration=None,
                cache=state_context.reagent_cache,
                simulation_trajectory=state_context.trajectory,
                experimental_priors=state_context.experimental_priors,
            )
            state_context.reports = self._strip_preverify_deterministic_reports(
                state_context.reports
            )

            # Tier 0 (Fast-Path) Bypass Check
            if state_context.active_agents and state_context.active_agents.is_fast_path:
                await protocol_context.log("[Review] Fast-Path Bypass: Ensuring reports are clean.", style="green")
                if not state_context.reports:
                    state_context.reports = []

            # ── Phase C: VERIFY tasks (parallel) — independent validation ──
            if state_context.reports and not (
                state_context.active_agents and state_context.active_agents.is_fast_path
            ) and not getattr(protocol_context.config, "disable_deliberation", False):
                verify_scheduler = TaskScheduler(log_fn=protocol_context.log)

                # Inconsistency check
                async def _inconsistency_check():
                    from chemconsensus.agents.inconsistency_checker import InconsistencyCheckerAgent
                    checker = InconsistencyCheckerAgent(protocol_context.config)
                    reports_json = _json.dumps(
                        [r.model_dump(exclude={"raw_response", "sub_reports"}) for r in state_context.reports],
                        indent=2,
                    )
                    return await checker.arun(
                        state_context.plan,
                        state_context.environment,
                        previous_reports_json=reports_json,
                        simulation_trajectory=state_context.trajectory,
                        experimental_priors=state_context.experimental_priors,
                    )

                verify_scheduler.add("inconsistency_check", TaskCategory.VERIFY, _inconsistency_check)

                # Cross-examination
                async def _cross_examine():
                    return await protocol_context._cross_examine(
                        state_context.reports,
                        state_context.plan,
                        state_context.environment,
                        simulation_trajectory=state_context.trajectory,
                        experimental_priors=state_context.experimental_priors,
                    )

                verify_scheduler.add("cross_examination", TaskCategory.VERIFY, _cross_examine)

                await protocol_context.log("  [Scheduler] Dispatching VERIFY phase (inconsistency + cross-exam)...", style="dim")
                verify_results = await verify_scheduler.execute()

                # Apply VERIFY results
                inconsistency_report = verify_results.get("inconsistency_check")
                if inconsistency_report is not None:
                    state_context.reports.append(inconsistency_report)
                else:
                    inc_task = next((t for t in verify_scheduler._tasks if t.name == "inconsistency_check"), None)
                    if inc_task and inc_task.error:
                        logger.warning("Inconsistency checker skipped: %s", inc_task.error)

                cross_result = verify_results.get("cross_examination")
                if cross_result is not None:
                    state_context.reports = cross_result

            # Deterministic executable-plan invariants are appended after LLM
            # deliberation so cross-examination cannot silently vote them away.
            # They enter ordinary evidence aggregation and are still visible to
            # the Arbiter and Planner like any other grounded domain report.
            from chemconsensus.consensus.plan_integrity import audit_plan_integrity
            integrity_report = audit_plan_integrity(
                state_context.plan,
                state_context.environment,
            )
            if integrity_report is not None:
                state_context.reports = [
                    report for report in state_context.reports
                    if report.agent_key != integrity_report.agent_key
                ]
                state_context.reports.append(integrity_report)

            from chemconsensus.consensus.goal_contract import audit_goal_contract
            goal_contract_report = audit_goal_contract(
                state_context.plan,
                state_context.environment,
            )
            if goal_contract_report is not None:
                state_context.reports = [
                    report for report in state_context.reports
                    if report.agent_key != goal_contract_report.agent_key
                ]
                state_context.reports.append(goal_contract_report)

            if (
                getattr(protocol_context.config, "rag_enabled", False)
                and not getattr(protocol_context.config, "disable_external_search", False)
            ):
                self._enforce_local_operating_limits(state_context)
            state_context.combined_report = protocol_context._merge_safety_reports(state_context.reports)

            # Stop agent summariser tracking and push final summaries to dashboard
            if state_context.agent_summariser is not None:
                try:
                    summaries = state_context.agent_summariser.get_all_summaries()
                    for agent_key in list(summaries):
                        state_context.agent_summariser.stop_tracking(agent_key)
                except Exception:
                    pass

            # P1-B: Update dashboard with review completion
            if state_context.dashboard is not None:
                try:
                    state_context.dashboard.update_state(ConsensusState.REVIEW, state_context.round_num)
                    for report in state_context.reports:
                        agent_name = getattr(report, "agent_name", "unknown")
                        state_context.dashboard.update_agent_progress(agent_name, "complete", 0.0)
                    if state_context.task_engine:
                        state_context.dashboard.update_tasks(state_context.task_engine.get_summary())
                except Exception:
                    pass  # Dashboard errors are non-critical

            return ConsensusState.ARBITRATION
        except Exception as e:
            logger.exception("Safety review process halted")
            await protocol_context.log(f"Safety review process halted: {e}", style="bold red")
            state_context.error = f"Review failed: {e}"
            state_context.internal_execution_error = state_context.error
            return ConsensusState.ESCALATION
