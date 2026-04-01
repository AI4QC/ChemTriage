"""ReviewState — Phase 2 safety committee review."""

import asyncio
import json as _json
import logging
from typing import Any

from chemconsensus.models.schemas import RiskLevel, SafetyReport, SafetyIssue
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext

logger = logging.getLogger(__name__)


class ReviewState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("ReviewState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log(f"Phase 2: Safety Committee Review (Round {state_context.round_num})", style="bold cyan")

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

            if protocol_context.demo_mode:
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
                if smi:
                    reagent_smiles.append(smi)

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

            # Parallel Pre-fetching, Calibration & Simulation
            plan = state_context.plan
            assert plan is not None, "Plan must be generated before ReviewState"

            plan_mass_g = plan.estimate_total_mass_g()
            steps_data = [{"reagents": [{"name": r.name} for r in s.reagents], "description": s.description} for s in plan.steps]
            engine_override = next((c.split(":")[1].lower() for c in state_context.environment.additional_constraints if c.startswith("FORCE_ENGINE:")), None)

            # Initiate parallel tasks — promote to Task immediately so cancel() works
            if state_context.reagent_cache is None:
                state_context.reagent_cache = protocol_context.reagent_cache

            c_task = asyncio.ensure_future(protocol_context.calibrator.arun(plan, model=state_context.tier_model))
            reagent_names = [r.name for r in plan.all_reagents]

            p_task = asyncio.ensure_future(
                asyncio.to_thread(state_context.reagent_cache.prefetch, reagent_names)
                if state_context.reagent_cache else asyncio.sleep(0.0)
            )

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
                    while not t.ready():
                        await asyncio.sleep(0.5)
                    if t.failed():
                        raise Exception(f"Celery Simulation Task Failed: {t.result}")
                    return t.result
                s_task = wait_sim(s_celery_task)
            except Exception:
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
                    _sim_results, state_context.trajectory, state_context.physics_confidence = {}, [], None
            except Exception:
                # Simulation failure: cancel the already-scheduled tasks
                c_task.cancel()
                p_task.cancel()
                await asyncio.gather(c_task, p_task, return_exceptions=True)
                raise

            # --- Phase 2.1: Experimental Priors (Literature Mining) ---
            try:
                await protocol_context.log("  [Literature] Mining academic papers for experimental priors...", style="dim")
                from chemconsensus.tools.literature_miner import LiteratureMiner
                miner = LiteratureMiner(protocol_context.config)
                state_context.experimental_priors = await miner.mine_for_plan(plan)
            except Exception as _mining_exc:
                await protocol_context.log(f"  [Literature] Mining skipped: {_mining_exc}", style="dim")

            # Committee Review execution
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
            state_context.reports = results[2]

            # Tier 0 (Fast-Path) Bypass Check
            if state_context.active_agents and state_context.active_agents.is_fast_path:
                await protocol_context.log("[Review] Fast-Path Bypass: Ensuring reports are clean.", style="green")
                if not state_context.reports:
                    state_context.reports = []

            # Inconsistency cross-check
            if state_context.reports and not (
                state_context.active_agents and state_context.active_agents.is_fast_path
            ):
                try:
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
                    logger.warning("Inconsistency checker skipped: %s", exc)
                    await protocol_context.log(
                        f"Inconsistency checker skipped: {exc}", style="dim"
                    )

            # Cross-examination round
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
            logger.exception("Safety review process halted")
            await protocol_context.log(f"Safety review process halted: {e}", style="bold red")
            state_context.error = f"Review failed: {e}"
            return ConsensusState.ESCALATION
