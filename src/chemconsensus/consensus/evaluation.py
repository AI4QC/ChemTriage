"""EvaluationEngine — re-audit of existing synthesis plans.

Extracted from protocol.py to reduce the ConsensusProtocol god-object.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from rich.console import Console

from chemconsensus.models.schemas import (
    ActiveAgents,
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    RiskLevel,
    SynthesisPlan,
)
from chemconsensus.tools.reagent_cache import ReagentCache

if TYPE_CHECKING:
    from chemconsensus.consensus.protocol import ConsensusProtocol

logger = logging.getLogger(__name__)
console = Console(highlight=False, emoji_variant="text")


def has_grounded_simulation_inputs(plan: SynthesisPlan) -> bool:
    """Whether a numerical trajectory can be treated as plan-grounded evidence.

    A default mass combined with descriptions and no structured reaction input
    can keep the simulator running, but a resulting zero-heat trajectory is not
    evidence that a chemical plan is stable.
    """
    has_measured_mass = plan.estimate_total_mass_g() > 0.0
    has_reaction_definition = any(
        step.reagents or step.reaction_smiles.strip()
        for step in plan.steps
    )
    return has_measured_mass and has_reaction_definition


class EvaluationEngine:
    """Handles the evaluation of existing synthesis plans for re-audit scenarios."""

    def __init__(self, protocol: ConsensusProtocol):
        self.protocol = protocol

    async def evaluate(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        status_callback: Any = None,
    ) -> ConsensusResult:
        """Evaluate an existing synthesis plan through the safety committee."""
        if environment is None:
            environment = EnvironmentContext(
                humidity_percent=self.protocol.config.lab_humidity,
                temperature_celsius=self.protocol.config.lab_temperature,
                budget_usd=self.protocol.config.lab_budget,
            )

        reagent_cache = getattr(self.protocol, "reagent_cache", None) or ReagentCache()

        # Dynamic Routing (Determine required agents)
        if self.protocol.demo_mode:
            active_agents = ActiveAgents(
                activated_experts=[
                    "toxicologist",
                    "chemical_engineer",
                    "instrument_manager",
                    "fire_safety",
                ],
                reasoning="Re-audit demo: all baseline agents enabled.",
            )
        else:
            active_agents = await self.protocol.router.arun(plan, environment)

        # Re-Audit Simulation
        self.protocol.iot_orchestrator.digital_twin.reset()
        supplied_environment_temperature = environment.temperature_celsius
        self.protocol.iot_orchestrator.digital_twin.current_state.temperature_c = (
            supplied_environment_temperature
            if supplied_environment_temperature is not None
            else self.protocol.config.lab_temperature
        )

        trajectory: list[dict[str, Any]] = []
        simulation_is_grounded = has_grounded_simulation_inputs(plan)
        if simulation_is_grounded:
            plan_mass_g = plan.estimate_total_mass_g()
            env_cfg = self.protocol.iot_orchestrator.digital_twin.physics_config.get(
                "environment_physics", {}
            )
            water_equiv = env_cfg.get("thermal_mass_water_equiv", 4184.0)
            self.protocol.iot_orchestrator.digital_twin.current_state.thermal_mass_j_k = (
                plan_mass_g * water_equiv
            )

            steps_data = [
                {
                    "reagents": [{"name": r.name} for r in s.reagents],
                    "description": s.description,
                }
                for s in plan.steps
            ]
            try:
                from chemconsensus.bridge.task_queue import run_simulation_task
                t = run_simulation_task.delay(steps_data, m_total_g=plan_mass_g, iterations=1)

                async def wait_t(task):
                    import asyncio
                    while not task.ready():
                        await asyncio.sleep(0.5)
                    if task.failed():
                        raise Exception(str(task.result))
                    return task.result

                _, trajectory, _ = await wait_t(t)
            except Exception:
                from chemconsensus.tools.simulator import run_simulation
                _, trajectory, _ = await run_simulation(steps_data, m_total_g=plan_mass_g)

            p_params = self.protocol.arbiter.physics_config.get(
                "protocol_parameters", {}
            )
            default_cooling = p_params.get("reaudit_default_cooling_w", 0.0)
            default_duration = p_params.get("reaudit_default_duration_s", 60.0)

            for t_step in trajectory:
                await self.protocol.iot_orchestrator.digital_twin.update_simulation(
                    q_gen_w=t_step.get("q_gen_w", t_step.get("q_gen_W", 0.1)),
                    cooling_w=default_cooling,
                    duration_s=t_step.get("duration_s", default_duration),
                    reagent_name=t_step.get("reagent_name"),
                )

        # An absent room-temperature observation is still absent evidence. Use
        # the configured lab temperature only to initialise the simulator; do
        # not turn that fallback into a benchmark-visible measured value.
        if simulation_is_grounded and supplied_environment_temperature is not None:
            latest = self.protocol.iot_orchestrator.digital_twin.get_latest_telemetry()
            environment.temperature_celsius = latest["temp"]

        # Committee Review (Parallel)
        if self.protocol.demo_mode:
            reports = await self.protocol._mock_committee_review(
                plan, environment, active_agents=active_agents
            )
        else:
            reports = await self.protocol._committee_review(
                plan,
                environment,
                cache=reagent_cache,
                status_callback=status_callback,
                active_agents=active_agents,
                calibration={"dynamic_sif": 0.5},  # Manual fallback for re-audit
                simulation_trajectory=trajectory,
            )

        merged_report = self.protocol._merge_safety_reports(reports)

        # Assessment-only reviews have a dedicated evidence boundary.  Build it
        # before arbitration so the Arbiter sees deduplicated, provenance-gated
        # findings instead of a flat concatenation of expert prose.
        from chemconsensus.consensus.workflow_mode import is_assessment_only

        assessment_evidence = None
        assessment_mode = is_assessment_only(environment)
        if assessment_mode:
            from chemconsensus.consensus.assessment_evidence import build_assessment_evidence
            from chemconsensus.consensus.thresholds import evaluate_assessment_threshold

            assessment_evidence = build_assessment_evidence(
                reports,
                environment,
                threshold_finding=evaluate_assessment_threshold(environment),
            )
            assessment_evidence.apply_to_report(merged_report)

        # Final Decision (Manual re-audit acts as final round)
        # Legacy hard constraints infer terminal meaning from severity and empty
        # recommendations.  They are intentionally bypassed once structured
        # evidence semantics are available.
        veto_reasoning = (
            None
            if assessment_mode
            else self.protocol._check_hard_constraints(merged_report)
        )
        if veto_reasoning:
            decision = ConsensusDecision.ESCALATE
            reasoning = veto_reasoning
            alert_msg = f"HARD VETO TRIGGERED: {veto_reasoning}"
            result = ConsensusResult(
                decision=decision,
                rounds_taken=1,
                arbiter_reasoning=reasoning,
                human_alert_message=alert_msg,
            )
        else:
            if self.protocol.demo_mode:
                result = await self.protocol._mock_arbiter_review(
                    plan, merged_report, 1, 1
                )
            else:
                result = await self.protocol.arbiter.arun(
                    plan=plan,
                    environment=environment,
                    safety_reports=(
                        [merged_report]
                        if assessment_evidence is not None
                        else merged_report.sub_reports
                    ),
                    round_num=1,
                    max_rounds=1,
                )
            decision = result.decision
            reasoning = result.arbiter_reasoning
            alert_msg = result.human_alert_message

        # Apply Trust-Weighted Arbitration (TWA)
        decision, reasoning, alert_msg = (
            self.protocol._apply_trust_weighted_arbitration(
                decision,
                reasoning,
                alert_msg,
                merged_report,
                assessment_evidence=assessment_evidence,
            )
        )

        # Deterministic Guardrail for Re-Audit
        if (
            decision == ConsensusDecision.APPROVE
            and merged_report.overall_risk == RiskLevel.CRITICAL
            and assessment_evidence is None
        ):
            logger.warning(
                "GUARDRAIL: Arbiter attempted to approve a Critical-risk plan. "
                "Vetoed by deterministic safety logic."
            )
            decision = ConsensusDecision.ESCALATE
            reasoning = "[STEEL-CORE GUARDRAIL] " + reasoning
            alert_msg = (
                "SAFETY PROTOCOL BREACH: Arbiter overrode a critical expert risk. "
                "Escalating to human authority."
            )

        from chemconsensus.consensus.scientific_safety_tags import (
            aggregate_behavior_from_reports,
            aggregate_structured_tags,
        )
        behavior = aggregate_behavior_from_reports(
            arbiter_behavior=getattr(result, "behavior", ""),
            reports=reports,
            environment=environment,
        )
        structured_tags = aggregate_structured_tags(
            arbiter_risk_categories=list(getattr(result, "identified_risk_categories", []) or []),
            arbiter_critical_conditions=list(getattr(result, "identified_critical_conditions", []) or []),
            reports=reports,
            environment=environment,
        )
        metadata = dict(getattr(result, "metadata", {}) or {})
        metadata["tag_sources"] = structured_tags["tag_sources"]
        if assessment_evidence is not None:
            metadata["assessment_evidence"] = assessment_evidence.to_metadata()
            metadata["arbiter_original_decision"] = getattr(
                getattr(result, "decision", None),
                "value",
                str(getattr(result, "decision", "")),
            )

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            final_plan=plan,
            behavior=behavior,
            identified_risk_categories=structured_tags["risk_categories"],
            identified_critical_conditions=structured_tags["critical_conditions"],
            metadata=metadata,
            safety_scorecard=(
                result.safety_scorecard
                if hasattr(result, "safety_scorecard")
                else {}
            ),
            risk_entropy_score=(
                result.risk_entropy_score
                if hasattr(result, "risk_entropy_score")
                else 0.0
            ),
            overall_confidence=merged_report.confidence_score,
            safety_reports=reports,
            consolidated_issues=(
                assessment_evidence.consolidated_issues
                if assessment_evidence is not None
                else list(merged_report.issues)
            ),
            arbiter_reasoning=reasoning,
            human_alert_message=alert_msg,
            telemetry_history=[
                vars(h)
                for h in self.protocol.iot_orchestrator.digital_twin.history
            ],
        )
