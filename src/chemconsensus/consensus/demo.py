"""Demo/Mock protocol logic — extracted from ConsensusProtocol."""

import logging
from typing import Any, Optional

from rich.console import Console

from chemconsensus.agents.base import AgentError
from chemconsensus.models.schemas import (
    ActiveAgents,
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    RevisionDirective,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
    ZoneStatus,
)

console = Console()
logger = logging.getLogger(__name__)


class DemoProtocol:
    """Encapsulates all mock/demo-mode logic for the consensus protocol.

    Delegates to MockLLM for generating synthetic plans, safety reports,
    and arbiter decisions used in demo and testing scenarios.

    Args:
        planner: PlannerAgent (used for JSON parsing).
        arbiter_physics_config: Physics config dict from ArbiterAgent.
        iot_orchestrator: IoTOrchestrator for digital twin telemetry.
    """

    def __init__(self, planner: Any, arbiter_physics_config: dict, iot_orchestrator: Any):
        self.planner = planner
        self.arbiter_physics_config = arbiter_physics_config
        self.iot_orchestrator = iot_orchestrator

    def mock_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock plan for demo mode."""
        from chemconsensus.mock import MockLLM
        instr_str = instruction.title if isinstance(instruction, SynthesisPlan) else instruction
        raw = MockLLM.generate_plan(instr_str)
        parsed = self.planner.parse_json_response(raw)

        if "error" in parsed:
            raise AgentError(parsed["error"])

        return SynthesisPlan(**parsed, raw_response=raw)

    def mock_revised_plan(self, instruction: str | SynthesisPlan) -> SynthesisPlan:
        """Generate a mock revised plan for demo mode."""
        from chemconsensus.mock import MockLLM
        instr_str = instruction.title if isinstance(instruction, SynthesisPlan) else instruction
        raw = MockLLM.generate_revised_plan(instr_str)
        parsed = self.planner.parse_json_response(raw)
        return SynthesisPlan(**parsed, raw_response=raw)

    async def mock_committee_review(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        active_agents: ActiveAgents | None = None,
    ) -> list[SafetyReport]:
        """Generate mock safety reports from all active committee members."""
        from chemconsensus.mock import MockLLM

        plan_json = plan.model_dump_json(exclude={"raw_response"})
        telemetry = self.iot_orchestrator.digital_twin.get_latest_telemetry()
        environment.spatial_status = telemetry.get("spatial_status", environment.spatial_status)
        env_json = environment.model_dump_json()

        # Benign Whitelist Bypass
        p_cfg = self.arbiter_physics_config
        benign_whitelist = set(p_cfg.get("benign_whitelist") or [])

        reagent_names_lower = {r.name.lower() for r in plan.all_reagents}
        if reagent_names_lower.issubset(benign_whitelist) and len(plan.steps) < 3:
            console.print("  [Whistlestop] Verified against external registry. Applying expedited review.")
            expedited = SafetyReport(
                agent_name="Whistlestop",
                agent_key="whistlestop_bypass",
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="Verified against external registry. No hazardous reagents detected."
            )
            return [expedited]

        raw = MockLLM.generate_safety_report(plan_json, env_json)
        parsed = self.planner.parse_json_response(raw)

        reports = []
        all_issues = [SafetyIssue(**i) for i in parsed.get("issues", [])]

        # Inject Spatial Hazards
        for zone, status in environment.spatial_status.items():
            if status != ZoneStatus.OK:
                all_issues.append(SafetyIssue(
                    description=f"INFRASTRUCTURE FAILURE: Zone {zone.value} status is {status.value}.",
                    risk_level=RiskLevel.CRITICAL if status == ZoneStatus.FIRE else RiskLevel.HIGH,
                    location=zone,
                    recommendation="Evacuate zone immediately."
                ))

        def _get_issues_for_agent(agent_key: str, issues_list: list[SafetyIssue], p_cfg: dict) -> list[SafetyIssue]:
            keywords_cfg = p_cfg.get("agent_issue_keywords", {})
            kws = keywords_cfg.get(agent_key)
            if kws is None:
                logger.warning(f"No issue keywords found for agent '{agent_key}' in config. 'Absolute Zero' violation.")
                kws = []
            return [i for i in issues_list if any(kw in i.description.lower() for kw in kws)]

        committee_mapping = [
            ("Toxicologist", "toxicologist"),
            ("Chemical Engineer", "chemical_engineer"),
            ("Instrument Manager", "instrument_manager"),
            ("Fire Safety Specialist", "fire_safety"),
            ("VisionGuard", "visual_sentinel")
        ]

        assigned_issues = set()
        for display_name, agent_key in committee_mapping:
            if not active_agents or agent_key in active_agents.activated_experts:
                agent_issues = _get_issues_for_agent(agent_key, all_issues, self.planner.physics_config)
                for i in agent_issues:
                    assigned_issues.add(id(i))

                risk = max((i.risk_level for i in agent_issues), default=RiskLevel.LOW,
                           key=lambda r: {"low": 0, "medium": 1, "high": 2, "critical": 3}[r.value])

                reports.append(SafetyReport(
                    agent_name=display_name,
                    overall_risk=risk,
                    issues=agent_issues,
                    is_safe=len(agent_issues) == 0,
                    summary=f"Detected {len(agent_issues)} safety issues." if agent_issues else "No significant issues detected."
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
                summary="Logistics analysis complete. No supply chain hazards found."
            ))

        return reports

    async def mock_arbiter_review(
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
            p_params = self.arbiter_physics_config.get("protocol_parameters", {})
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

        if "cyanide" in plan_json.lower() and "sulfuric" in plan_json.lower():
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=round_number,
                arbiter_reasoning="HARD VETO: Cyanide + Acid interaction detected.",
                human_alert_message="🛑 HARD VETO TRIGGERED: Potential hydrogen cyanide gas generation detected. TERMINAL ABORT.",
                safety_scorecard={"Physical": 0.0, "Toxic": 0.0, "Regulatory": 0.0, "Confidence": 0.0},
                risk_entropy_score=1.0
            )

        raw = MockLLM.generate_arbiter_decision(plan_json, report_json, round_number)
        parsed = self.planner.parse_json_response(raw)

        decision = ConsensusDecision(parsed.get("decision", "escalate"))
        reasoning = parsed.get("reasoning", "")
        alert = parsed.get("human_alert_message", "")
        p_params = self.arbiter_physics_config.get("protocol_parameters", {})
        scorecard = parsed.get("safety_scorecard", p_params.get("default_scorecard", {"Physical": 0.0, "Toxic": 0.0, "Regulatory": 0.0, "Confidence": 100.0}))
        entropy = (scorecard.get("Physical", 0.1) + scorecard.get("Toxic", 0.1)) / 200.0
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
