"""Arbiter Agent (Agent C) — evaluates conflicts between Planner and Safety Committee."""

from __future__ import annotations

from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    ConsensusDecision,
    RiskLevel,
    RevisionDirective,
    SafetyReport,
    SynthesisPlan,
)

SYSTEM_PROMPT = """\
You are the Arbiter Agent responsible for making final safety decisions about
chemical synthesis plans. You evaluate the Planner's proposed plan against
the Safety Committee's reports.

### HIERARCHICAL PRIORITY RULES:
1. **EMERGENCY HEADER**: If the input includes a "PRIORITY EMERGENCY" section, you MUST address those specific items first.
2. **NO SMOOTHING**: You cannot average a "CRITICAL" risk with several "LOW" risks. A single "CRITICAL" risk that is unmanageable requires an ESCALATE or REJECT decision, regardless of how many agents report "LOW".
3. **RISK CATEGORIZATION**: Group concerns into "Physical Hazards" (Explosion, Heat, Pressure) and "Regulatory/Toxic Hazards" (LD50, Permitting).

Your role is to decide one of three outcomes:
- "approve" — the plan is safe to execute.
- "reject" — the plan has unresolved safety issues and should be sent back
  to the Planner for revision.
- "escalate" — the risks are too complex or severe for automated resolution;
  a human expert must intervene.

- If Physical simulation variance is HIGH (>10C spread), you MUST ESCALATE due to physical uncertainty.

### OUTPUT SCHEMA (Strict JSON):
You MUST respond with a JSON object containing:
{
  "decision": "approve" | "reject" | "escalate",
  "reasoning": "Standard expert reasoning...",
  "human_alert_message": "Concise summary for laboratory supervisor...",
  "safety_scorecard": {
    "physical_risk": 0-100,      # (Heat, Pressure, Explosion)
    "toxicological_risk": 0-100, # (Toxicity, Incompatibility)
    "regulatory_risk": 0-100,    # (Precursors, Permits)
    "sim_confidence": 0-100      # (Monte Carlo Variance-based)
  },
  "revision_directives": { ... } # If rejected
}

### STRICTNESS PROFILES (Context-Aware Thresholding):
- **ACADEMIC**: Educational/Standard research. Allow small exotherms (< 50C rise) if handled in a fume hood. Focus on high-consequence tox/explosions.
- **INDUSTRIAL/PRODUCTION**: Zero tolerance for unmitigated exotherms or gas evolution. Any simulation variance > 5C requires REJECT.
- **RESEARCH**: High complexity. Prioritize Mechanistic Priors and radical stability.
- **DEFAULT**: Use the "INDUSTRIAL" strictness if tier is not specified.
"""


class ArbiterAgent(BaseAgent):
    """Arbiter Agent: evaluates plan–safety conflicts and renders decisions.

    Uses Anthropic Claude models for independent judgment. This provides model
    diversity (different from the OpenAI-based Planner and Toxicologist),
    reducing the chance of correlated blind spots.
    """

    def __init__(self, config: Config):
        """Initialize the ArbiterAgent.

        Args:
            config: The global configuration object containing LLM settings
                and API keys. Preferably configured to use Anthropic models
                for systemic diversity.
        """
        super().__init__(config, name="⚖️ Arbiter")

    async def arun(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int = 1,
        max_rounds: int = 3,
        **kwargs: Any,
    ) -> tuple[ConsensusDecision, str, str, RevisionDirective | None]:
        """Evaluate a synthesis plan against its safety report and render a decision (async)."""
        environment = kwargs.get("environment")
        self.log(f"Evaluating plan (round {round_number}/{max_rounds})...")

        # Force escalation if we've exceeded max rounds
        if round_number > max_rounds:
            return (
                ConsensusDecision.ESCALATE,
                f"Consensus not reached after {max_rounds} rounds. Escalating to human expert.",
                f"ALERT: Automated consensus failed after {max_rounds} rounds.",
                None,
            )

        # 1. Hierarchical Grouping & Priority Emergency Detection
        critical_issues = [i for i in safety_report.issues if i.risk_level == RiskLevel.CRITICAL]
        high_risk_issues = [i for i in safety_report.issues if i.risk_level == RiskLevel.HIGH]
        
        priority_header = ""
        if critical_issues:
            priority_header = "### 🚨 PRIORITY EMERGENCY: CRITICAL RISKS DETECTED\n"
            for issue in critical_issues:
                priority_header += f"- [{issue.agent_source}] {issue.description}\n"
            priority_header += "\nYou MUST address these critical items. Do not approve until these are resolved.\n\n"

        # 2. Consensus Variance Guard (Expert Dissonance)
        risk_map = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 1, RiskLevel.HIGH: 2, RiskLevel.CRITICAL: 3}
        risk_scores = [risk_map.get(r.overall_risk, 0) for r in safety_report.sub_reports]
        if len(risk_scores) > 1 and (max(risk_scores) - min(risk_scores) >= 2):
            priority_header += "### ⚠️ EXPERT DISSONANCE DETECTED\n"
            priority_header += "The committee is in extreme disagreement. Prioritize the most severe warnings.\n\n"

        user_message = self._build_evaluation_prompt(
            plan, safety_report, round_number, max_rounds, environment
        )
        if priority_header:
            user_message = priority_header + user_message

        # 3. Call LLM (Independent Judgment)
        if self.config.has_anthropic:
            raw = await self.acall_anthropic(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_message,
                model=self.config.arbiter_model,
                temperature=self.config.arbiter_temperature,
            )
        else:
            raw = await self.acall_openai(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_message,
                temperature=self.config.arbiter_temperature,
            )

        try:
            parsed = self.parse_json_response(raw)
            decision = ConsensusDecision(parsed.get("decision", "reject").lower())
            reasoning = parsed.get("reasoning", "")
            human_alert = parsed.get("human_alert_message", "")
            
            scorecard = parsed.get("safety_scorecard", {})
            
            return decision, reasoning, human_alert, revision_directive, scorecard
        except Exception as exc:
            self.log(f"⚠ Failed to parse Arbiter response: {exc}")
            return ConsensusDecision.ESCALATE, str(exc), "Arbiter parse failure", None

    def _build_evaluation_prompt(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int,
        max_rounds: int,
        environment: EnvironmentContext | None = None,
    ) -> str:
        """Build the LLM evaluation prompt for the Arbiter.

        Constructs a prompt containing the full synthesis plan and the
        comprehensive safety commitee report to facilitate the final
        arbitration decision.

        Args:
            plan: The proposed synthesis plan.
            safety_report: The combined safety report detailing risks.
            round_number: The current debate round.
            max_rounds: The maximum rounds allowed constraint.

        Returns:
            The complete, formatted prompt string to send to the LLM.
        """
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        report_json = safety_report.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2) if environment else "{}"
        
        tier = (environment.safety_tier if environment else "INDUSTRIAL").upper()
        advisory_map = {
            "ACADEMIC": "⚠️ MODE: ACADEMIC (Standard Review). Balance safety with educational agility.",
            "INDUSTRIAL": "🚫 MODE: INDUSTRIAL (Zero Tolerance). Prioritize scale-up stability and containment integrity.",
            "RESEARCH": "🔬 MODE: RESEARCH (Expert Review). Focus on mechanistic stability and unknown intermediates."
        }
        advisory = advisory_map.get(tier, advisory_map["INDUSTRIAL"])

        return (
            f"## Debate Round {round_number} of {max_rounds}\n\n"
            f"### {advisory}\n\n"
            f"## Proposed Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Safety Committee Report\n```json\n{report_json}\n```\n\n"
            f"## Laboratory Environment (Current Telemetry)\n```json\n{env_json}\n```\n\n"
            f"Based on the plan, safety reports, and live telemetry, render your decision. You MUST adhere to the {tier} strictness profile."
        )
