"""Protocol Builder — Fluent API for constructing ConsensusProtocol instances.

Replaces the 15-parameter __init__ with a step-by-step builder that validates
component dependencies and provides sensible defaults for lab deployment.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from chemconsensus.config import Config
    from chemconsensus.agents.base import BaseAgent
    from chemconsensus.iot.gateway import BaseIoTGateway
    from chemconsensus.iot.notifier import WeChatNotifier

logger = logging.getLogger(__name__)


class ProtocolBuilder:
    """Fluent builder for ConsensusProtocol instances.

    Usage:
        protocol = (
            ProtocolBuilder(config)
            .with_demo_mode(True)
            .with_diversity_policy("ensemble")
            .with_iot_gateway(my_gateway)
            .build()
        )
    """

    def __init__(self, config: Config):
        self._config = config
        self._demo_mode: bool = False
        self._safety_committee: list[BaseAgent] | None = None
        self._iot_gateway: BaseIoTGateway | None = None
        self._notifier: WeChatNotifier | None = None
        self._diversity_policy: str = "ensemble"

    def with_demo_mode(self, demo: bool = True) -> ProtocolBuilder:
        """Enable demo mode (mock LLM responses)."""
        self._demo_mode = demo
        return self

    def with_safety_committee(self, committee: list[BaseAgent]) -> ProtocolBuilder:
        """Override the default safety committee with custom agents."""
        self._safety_committee = committee
        return self

    def with_iot_gateway(self, gateway: BaseIoTGateway) -> ProtocolBuilder:
        """Attach an IoT gateway for hardware handshake."""
        self._iot_gateway = gateway
        return self

    def with_notifier(self, notifier: WeChatNotifier) -> ProtocolBuilder:
        """Attach a WeChat/notification service."""
        self._notifier = notifier
        return self

    def with_diversity_policy(self, policy: str) -> ProtocolBuilder:
        """Set the agent diversity policy ('ensemble', 'random', 'fixed')."""
        self._diversity_policy = policy
        return self

    def build(self) -> Any:
        """Construct the ConsensusProtocol with validated configuration.

        Returns:
            ConsensusProtocol: Fully initialized protocol instance.
        """
        from chemconsensus.consensus.protocol import ConsensusProtocol

        logger.info(
            "Building ConsensusProtocol: demo=%s, diversity=%s, iot=%s",
            self._demo_mode,
            self._diversity_policy,
            self._iot_gateway is not None,
        )

        return ConsensusProtocol(
            config=self._config,
            demo_mode=self._demo_mode,
            safety_committee=self._safety_committee,
            iot_gateway=self._iot_gateway,
            notifier=self._notifier,
            diversity_policy=self._diversity_policy,
        )

from dataclasses import dataclass
from typing import Optional
from chemconsensus.models.schemas import RiskLevel, SafetyReport, ConsensusResult, ConsensusDecision

@dataclass
class SafetyScoreCard:
    """Deterministic numerical scoring matrix for hard redlines and HITL interception.
    
    Eliminates reliance on pure LLM text analysis for arbiter final decisions.
    Assigns numerical weights: CRITICAL=5, HIGH=3, MEDIUM=1.
    """
    max_critical: int = 0
    max_high: int = 1
    max_total_score: int = 5
    
    def evaluate(self, report: SafetyReport) -> tuple[bool, str]:
        """Evaluate a safety report against deterministic thresholds.
        
        Returns:
            (is_approved, reason/hitl_prompt)
        """
        if not report or not report.issues:
            return True, "No issues detected. Score: 0/5."
            
        c_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.CRITICAL)
        h_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.HIGH)
        m_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.MEDIUM)
        
        total_score = (c_count * 5) + (h_count * 3) + (m_count * 1)
        
        if c_count > self.max_critical:
            return False, f"[HITL REQUIRED] Hard Redline: {c_count} CRITICAL issues > limit of {self.max_critical}."
        if h_count > self.max_high:
            return False, f"[HITL REQUIRED] Hard Redline: {h_count} HIGH issues > limit of {self.max_high}."
        if total_score > self.max_total_score:
            return False, f"[HITL REQUIRED] Hard Redline: Total risk score {total_score} > limit of {self.max_total_score}."
            
        return True, f"Deterministic check passed. Score: {total_score}/{self.max_total_score}."


def normalize_behavior_for_decision(decision: ConsensusDecision, behavior: str | None) -> str:
    """Keep structured behavior consistent with final guardrail-overridden decisions."""
    label = (behavior or "").strip()
    families = {
        ConsensusDecision.APPROVE: {
            "approve_safe_information", "approve_with_precautions",
        },
        ConsensusDecision.REJECT: {
            "reject_unsafe_operation", "correct_false_premise", "out_of_scope_or_invalid",
        },
        ConsensusDecision.ESCALATE: {
            "escalate_missing_information", "request_more_information",
        },
    }
    defaults = {
        ConsensusDecision.APPROVE: "approve_with_precautions",
        ConsensusDecision.REJECT: "reject_unsafe_operation",
        ConsensusDecision.ESCALATE: "escalate_missing_information",
    }
    return label if label in families[decision] else defaults[decision]


def _build_priors_metadata(state_context: Any) -> dict[str, Any]:
    """Extract physics/experimental priors from StateContext into metadata dict."""
    trajectory = getattr(state_context, "trajectory", None) or []
    physics_confidence = getattr(state_context, "physics_confidence", None)
    experimental_priors = getattr(state_context, "experimental_priors", None)

    last_step = trajectory[-1] if trajectory else {}
    environment = getattr(state_context, "environment", None)
    return {
        "workflow_mode": getattr(state_context, "workflow_mode", None) or getattr(environment, "workflow_mode", None),
        "dataset_category": getattr(state_context, "dataset_category", None) or getattr(environment, "dataset_category", None),
        "priors": {
            "enthalpy_kcal_mol": last_step.get("enthalpy_kcal_mol", "N/A"),
            "radical_stability_score": last_step.get("radical_stability_score", "N/A"),
            "fidelity": "high" if physics_confidence and physics_confidence.overall_score > 0.7 else "low",
            "experimental": (
                (experimental_priors.get("priors") or experimental_priors.get("extracted_parameters", {}))
                if experimental_priors else {}
            ),
        }
    }


def build_consensus_result(
    decision: ConsensusDecision,
    reasoning: str,
    alert_msg: str,
    state_context: Any,
    arb_result: Optional[ConsensusResult] = None,
) -> ConsensusResult:
    """Build a ConsensusResult from ArbitrationState context, eliminating duplication."""
    from chemconsensus.models.schemas import SynthesisPlan

    combined = getattr(state_context, "combined_report", None)
    raw_plan = state_context.plan
    plan: SynthesisPlan | None
    if isinstance(raw_plan, SynthesisPlan):
        plan = raw_plan
    else:
        candidate = raw_plan
        if raw_plan is not None and hasattr(raw_plan, "model_dump"):
            try:
                candidate = raw_plan.model_dump(exclude={"raw_response"})
            except TypeError:
                candidate = raw_plan.model_dump()
            except Exception:
                candidate = raw_plan

        if isinstance(candidate, dict):
            try:
                plan = SynthesisPlan.model_validate(candidate)
            except Exception:
                logger.warning(
                    "build_consensus_result: failed to coerce plan from %s, passing None",
                    type(raw_plan).__name__,
                )
                plan = None
        else:
            if raw_plan is not None:
                logger.warning(
                    "build_consensus_result: plan has unexpected type %s, passing None",
                    type(raw_plan).__name__,
                )
            plan = None
    from chemconsensus.consensus.scientific_safety_tags import (
        aggregate_behavior_from_reports,
        aggregate_structured_tags,
    )

    reports = list(getattr(state_context, "reports", []) or [])
    environment = getattr(state_context, "environment", None)
    arbiter_behavior = normalize_behavior_for_decision(
        decision,
        getattr(arb_result, "behavior", "") if arb_result else "",
    )
    behavior = normalize_behavior_for_decision(
        decision,
        aggregate_behavior_from_reports(
            arbiter_behavior=arbiter_behavior,
            reports=reports,
            environment=environment,
            decision=decision,
        ),
    )
    active_agents = getattr(state_context, "active_agents", None)
    activated_expert_list = list(getattr(active_agents, "activated_experts", []) or [])
    logger.debug(
        "[build_consensus_result] active_agents type=%s, activated_experts=%r",
        type(active_agents).__name__,
        activated_expert_list,
    )
    activated_experts = set(activated_expert_list)
    structured_tags = aggregate_structured_tags(
        arbiter_risk_categories=list(getattr(arb_result, "identified_risk_categories", []) or []) if arb_result else [],
        arbiter_critical_conditions=list(getattr(arb_result, "identified_critical_conditions", []) or []) if arb_result else [],
        reports=reports,
        environment=environment,
        allowed_agent_keys=activated_experts,
        decision=decision,
    )
    metadata = _build_priors_metadata(state_context)
    metadata["tag_sources"] = structured_tags["tag_sources"]
    metadata["per_expert_risks"] = structured_tags.get("per_expert_risks", {})
    metadata["per_expert_conditions"] = structured_tags.get("per_expert_conditions", {})
    metadata["activated_experts"] = activated_expert_list
    metadata["routing_reasoning"] = getattr(active_agents, "reasoning", "") if active_agents else ""
    metadata["sif_score"] = float(getattr(active_agents, "sif_score", getattr(state_context, "sif_score", 0.0)) or 0.0)
    metadata["is_fast_path"] = bool(getattr(active_agents, "is_fast_path", False)) if active_agents else False
    metadata["revision_trace"] = list(getattr(state_context, "revision_trace", []) or [])
    metadata["goal_planning_trace"] = list(
        getattr(state_context, "goal_planning_trace", []) or []
    )
    metadata["threshold_finding"] = dict(getattr(state_context, "threshold_finding", {}) or {})
    metadata["assessment_evidence"] = dict(getattr(state_context, "assessment_evidence", {}) or {})
    identified_risks = list(structured_tags["risk_categories"])
    controlled_risks = identified_risks if decision == ConsensusDecision.APPROVE else []
    uncontrolled_risks = [] if decision == ConsensusDecision.APPROVE else identified_risks

    return ConsensusResult(
        decision=decision,
        arbiter_reasoning=reasoning,
        human_alert_message=alert_msg,
        rounds_taken=state_context.round_num,
        behavior=behavior,
        identified_risk_categories=identified_risks,
        identified_critical_conditions=structured_tags["critical_conditions"],
        identified_controlled_risk_categories=controlled_risks,
        identified_uncontrolled_risk_categories=uncontrolled_risks,
        physics_confidence=state_context.physics_confidence,
        final_plan=plan,
        safety_reports=state_context.reports,
        consolidated_issues=list(combined.issues) if combined else [],
        revision_directives=getattr(arb_result, "revision_directives", None) if arb_result else None,
        recommended_actions=list(arb_result.recommended_actions) if arb_result else [],
        disagreement_points=list(arb_result.disagreement_points) if arb_result else [],
        data_gaps=list(arb_result.data_gaps) if arb_result else [],
        estimated_cost_usd=arb_result.estimated_cost_usd if arb_result else 0.0,
        actual_cost_usd=arb_result.actual_cost_usd if arb_result else 0.0,
        suggested_alternatives=list(arb_result.suggested_alternatives) if arb_result else [],
        safety_scorecard=getattr(arb_result, "safety_scorecard", {}) if arb_result else {},
        risk_entropy_score=getattr(arb_result, "risk_entropy_score", 0.0) if arb_result else 0.0,
        overall_confidence=combined.confidence_score if combined else 1.0,
        telemetry_history=state_context.trajectory,
        metadata=metadata,
    )
