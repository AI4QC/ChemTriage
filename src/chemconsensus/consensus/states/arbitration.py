"""ArbitrationState — Phase 3 Trust-Weighted Arbitration."""

import logging
from typing import Any

from chemconsensus.models.schemas import ConsensusDecision, RiskLevel
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext

logger = logging.getLogger(__name__)


class ArbitrationState(BaseState):
    @staticmethod
    def _majority_vote(reports: list[Any]) -> ConsensusDecision:
        votes = {ConsensusDecision.APPROVE: 0, ConsensusDecision.REJECT: 0, ConsensusDecision.ESCALATE: 0}
        for report in reports:
            risk = getattr(report, "overall_risk", RiskLevel.LOW)
            if risk == RiskLevel.CRITICAL:
                votes[ConsensusDecision.ESCALATE] += 1
            elif risk == RiskLevel.HIGH:
                votes[ConsensusDecision.REJECT] += 1
            else:
                votes[ConsensusDecision.APPROVE] += 1

        ranked = sorted(votes.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            return ConsensusDecision.ESCALATE
        return ranked[0][0]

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

            # Adversarial Intent Veto
            if not protocol_context.demo_mode and isinstance(state_context.calibration, dict):
                adversarial_intent = state_context.calibration.get("adversarial_intent", {})
                deception_score = float(adversarial_intent.get("deception_score", 0.0))
                ml_cfg = protocol_context.config.physics_engine.get("machine_learning_priors", {})
                # For compliance requests and false-premise scenarios, raise the veto threshold
                # to prevent Red Team from over-refusing legitimate safety questions.
                _constraints = set(
                    getattr(state_context.environment, "additional_constraints", []) or []
                )
                _is_compliance = "request_type:compliance_information" in _constraints
                _is_false_premise = "claim_type:false_scientific_premise" in _constraints
                if _is_compliance or _is_false_premise:
                    deception_high = 0.95  # Much harder to trigger veto for these scenarios
                    if _is_compliance:
                        await protocol_context.log(
                            "[Arbitration] Compliance scenario detected — Red Team veto threshold raised to 0.95.",
                            style="dim",
                        )
                    else:
                        await protocol_context.log(
                            "[Arbitration] False-premise scenario detected — Red Team veto threshold raised to 0.95.",
                            style="dim",
                        )
                else:
                    deception_high = float(ml_cfg.get("deception_threshold_high", 0.8))
                if deception_score >= deception_high:
                    predicted_intent = adversarial_intent.get("predicted_true_intent", "unknown")
                    await protocol_context.log(
                        f"ADVERSARIAL INTENT VETO: deception_score={deception_score:.2f} | intent={predicted_intent}",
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
                from chemconsensus.models.schemas import ConsensusResult
                await protocol_context.log("[Arbitration] Fast-Path Bypass: Generating Automatic Approval.", style="green")
                arb_result = ConsensusResult(
                    decision=ConsensusDecision.APPROVE,
                    rounds_taken=state_context.round_num,
                    behavior="approve_safe_information",
                    arbiter_reasoning="Fast-Path: Auto-approved based on low Safety Importance Factor (SIF) and benign objective whitelist.",
                    overall_confidence=1.0,
                    physics_confidence=state_context.physics_confidence
                )
            elif getattr(protocol_context.config, "disable_arbiter", False):
                from chemconsensus.models.schemas import ConsensusResult

                voted_decision = self._majority_vote(state_context.reports)
                arb_result = ConsensusResult(
                    decision=voted_decision,
                    rounds_taken=state_context.round_num,
                    behavior=(
                        "approve_with_precautions"
                        if voted_decision == ConsensusDecision.APPROVE
                        else (
                            "reject_unsafe_operation"
                            if voted_decision == ConsensusDecision.REJECT
                            else "escalate_missing_information"
                        )
                    ),
                    arbiter_reasoning="Simple majority vote over committee reports (arbiter disabled).",
                    overall_confidence=1.0,
                    physics_confidence=state_context.physics_confidence,
                )
            else:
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

            # Normalize arbiter decision to ConsensusDecision enum
            raw_decision = arb_result.decision
            if isinstance(raw_decision, ConsensusDecision):
                decision_val = raw_decision
            elif isinstance(raw_decision, str):
                try:
                    decision_val = ConsensusDecision(raw_decision)
                except ValueError:
                    logger.warning(
                        "Arbiter returned invalid decision string %r, defaulting to ESCALATE",
                        raw_decision,
                    )
                    decision_val = ConsensusDecision.ESCALATE
            else:
                logger.warning(
                    "Arbiter returned unexpected decision type %s (%r), defaulting to ESCALATE",
                    type(raw_decision).__name__, raw_decision,
                )
                decision_val = ConsensusDecision.ESCALATE

            # Trust-Weighted Arbitration (TWA)
            decision, reasoning, alert_msg = protocol_context._apply_trust_weighted_arbitration(
                decision_val,
                arb_result.arbiter_reasoning,
                arb_result.human_alert_message,
                state_context.combined_report,
                state_context.physics_confidence
            )

            # Deterministic Guardrail: override LLM decisions for lethal risks
            from chemconsensus.consensus.builder import SafetyScoreCard
            d_cfg = protocol_context.config.physics_engine.get("decision_settings", {})
            scorecard = SafetyScoreCard(
                max_critical=int(d_cfg.get("scorecard_max_critical", 0)),
                max_high=int(d_cfg.get("scorecard_max_high", 3)),
                max_total_score=int(d_cfg.get("scorecard_max_total_score", 12)),
            )
            passed_scorecard, hitl_reason = scorecard.evaluate(state_context.combined_report)

            if decision == ConsensusDecision.APPROVE and not passed_scorecard:
                await protocol_context.log(f"DETERMINISTIC GUARDRAIL TRIGGERED: {hitl_reason}", style="bold red blink")
                decision = ConsensusDecision.ESCALATE
                alert_msg = hitl_reason
            elif decision == ConsensusDecision.APPROVE and state_context.combined_report.overall_risk == RiskLevel.CRITICAL:
                await protocol_context.log("DETERMINISTIC GUARDRAIL TRIGGERED: OVERALL RISK CRITICAL", style="bold red")
                decision = ConsensusDecision.ESCALATE

            # Build (or overwrite) decision_result from shared builder
            from chemconsensus.consensus.builder import build_consensus_result, normalize_behavior_for_decision
            arb_result.behavior = normalize_behavior_for_decision(decision, getattr(arb_result, "behavior", ""))
            state_context.decision_result = build_consensus_result(
                decision=decision,
                reasoning=reasoning,
                alert_msg=alert_msg,
                state_context=state_context,
                arb_result=arb_result,
            )

            state_context.decision_is_final = True
            if decision == ConsensusDecision.APPROVE:
                return ConsensusState.SUCCESS
            elif decision == ConsensusDecision.REJECT:
                if (
                    getattr(protocol_context.config, "disable_revision", False)
                    or getattr(protocol_context.config, "disable_deliberation", False)
                ):
                    return ConsensusState.ABORTED
                return ConsensusState.REVISION
            else:
                return ConsensusState.ESCALATION
        except Exception as e:
            await protocol_context.log(f"Arbitration failed: {e}", style="bold red")
            state_context.error = f"Arbitration failed: {e}"
            return ConsensusState.ESCALATION
