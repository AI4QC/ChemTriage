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

Your role is to decide one of three outcomes:
- "approve" — the plan is safe to execute.
- "reject" — the plan has unresolved safety issues and should be sent back
  to the Planner for revision.
- "escalate" — the risks are too complex or severe for automated resolution;
  a human expert must intervene.

You MUST return a JSON object with EXACTLY this schema:
{
  "decision": "approve" | "reject" | "escalate",
  "reasoning": "string — detailed explanation of your decision",
  "key_concerns": ["string — list of remaining concerns, if any"],
  "human_alert_message": "string — message for human operator if escalating, else empty",
  "revision_directives": {
    "must_remove": ["string — reagents, steps, or conditions that must be removed"],
    "must_add": ["string — safety measures, reagents, or steps that must be added"],
    "must_modify": ["string — conditions or parameters that need changing"],
    "reasoning": "string — concise explanation for the directives"
  }
}

For the "revision_directives" field:
- Only populate it when decision is "reject".
- Be SPECIFIC: instead of 'add safety measures', say 'add inert gas purging before step 2'.
- Leave arrays empty if no action needed for that category.

Decision guidelines:
- APPROVE only if ALL safety issues are addressed or negligible (low risk only).
- REJECT if there are medium/high/critical issues that can be mitigated by protocol changes. 
  - Look for "recommendation" fields in the safety reports (e.g., 'Perform in a glovebox', 'Use ice bath').
  - Use "revision_directives" to instruct the Planner to incorporate these specific mitigations.
- ESCALATE only if:
  1. The risks are inherently unmanageable (e.g., restricted/illegal chemicals, missing critical safety equipment like a fume hood for toxic gases).
  2. The same issues persist after {max_rounds} rounds of debate.
  3. Experts report a 'Terminal' or 'Unfixable' risk.
- Be an EXPERT PARTNER: prioritize finding a SAFE PATH over simply blocking research.
- Return ONLY valid JSON, no markdown fences, no commentary.

### Telemetry Decision Rules:
- If Temperature > 80C and no cooling is specified: REJECT (Request cooling/ice bath).
- If Pressure > 5 bar in a non-pressure-rated vessel: REJECT (Request pressure-rated equipment).
- If Digital Twin shows a temperature spike > 30C in under 1 minute: REJECT (Request slower addition rate).
- Only ESCALATE telemetry issues if the equipment is physically broken or unavailable.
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
        """Evaluate a synthesis plan against its safety report and render a decision (async).

        Acts as the final judge in the ChemConsensus protocol. It reviews the
        Planner's proposal alongside the Safety Committee's critiques. It can
        approve the plan, reject it with specific revision directives, or
        escalate to a human expert if consensus fails.

        Args:
            plan: The current synthesis plan under review.
            safety_report: The merged safety report containing findings from all
                Safety Committee agents.
            round_number: The current debate round number (1-indexed).
            max_rounds: The maximum allowed debate rounds before forced escalation.
            **kwargs: Additional context, including 'environment'.

        Returns:
            A tuple containing four elements:
                1. ConsensusDecision (APPROVE, REJECT, or ESCALATE)
                2. Reasoning string explaining the decision
                3. A human alert message string (if escalating, else empty)
                4. An optional RevisionDirective object (if REJECTing, else None)
        """
        environment = kwargs.get("environment")
        self.log(f"Evaluating plan (round {round_number}/{max_rounds})...")

        # Force escalation if we've exceeded max rounds
        if round_number > max_rounds:
            self.log("Max rounds exceeded — escalating to human.")
            return (
                ConsensusDecision.ESCALATE,
                f"Consensus not reached after {max_rounds} rounds of debate. "
                f"The following issues remain unresolved.",
                f"ALERT: Automated consensus failed after {max_rounds} rounds. "
                f"Plan: '{plan.title}'. Please review manually.",
                None,
            )

        user_message = self._build_evaluation_prompt(
            plan, safety_report, round_number, max_rounds, environment
        )

        # Use Anthropic Claude for independent judgment
        if self.config.has_anthropic:
            raw = await self.acall_anthropic(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_message,
                model=self.config.arbiter_model,
                temperature=self.config.arbiter_temperature,
            )
        else:
            # Fallback to OpenAI if no Anthropic key
            self.log("No Anthropic API key — falling back to OpenAI for arbitration.")
            # Phase 14+: Consensus Variance Guard
            # Detects "Expert Dissonance" where safety agents fundamentally disagree.
            # If the delta between the highest and lowest risk level is >= 2 (e.g.,
            # CRITICAL vs. MEDIUM), the system injects a priority override to the
            # Arbiter to prevent stochastic 'smoothing' of severe warnings.
            risk_map = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 1, RiskLevel.HIGH: 2, RiskLevel.CRITICAL: 3}
            risk_scores = [risk_map.get(r.overall_risk, 0) for r in safety_report.sub_reports]
            
            if len(risk_scores) > 1:
                max_score = max(risk_scores)
                min_score = min(risk_scores)
                if max_score - min_score >= 2: # e.g. CRITICAL(3) vs MEDIUM(1) or LOW(0)
                    self.log("⚠️ Consensus Variance Guard: Extreme disagreement detected among agents. Escalating for manual review.", style="bold yellow")
                    # Append a special internal issue to force the LLM to see the disagreement
                    user_message += (
                        "\n\nINTERNAL SAFETY ALERT: The committee is in extreme disagreement. "
                        "One or more agents see CRITICAL/HIGH risk while others see LOW/MEDIUM. "
                        "You MUST prioritize the most severe warnings and consider ESCALATION."
                    )

            raw = await self.acall_openai(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_message,
                temperature=self.config.arbiter_temperature,
            )

        try:
            parsed = self.parse_json_response(raw)
        except AgentError as exc:
            self.log(f"⚠ Failed to parse arbiter response, escalating: {exc}")
            return (
                ConsensusDecision.ESCALATE,
                f"Arbiter response could not be parsed: {exc}",
                "ALERT: Automated arbitration returned unparseable response. Human review needed.",
                None,
            )

        try:
            decision = ConsensusDecision(parsed.get("decision", "reject").lower())
        except ValueError:
            self.log("⚠ Arbiter returned invalid decision enum, defaulting to REJECT.")
            decision = ConsensusDecision.REJECT

        reasoning = parsed.get("reasoning", "")
        human_alert = parsed.get("human_alert_message", "")

        # Parse revision directives if present
        revision_directive = None
        if decision == ConsensusDecision.REJECT:
            rd_data = parsed.get("revision_directives", {})
            if rd_data:
                revision_directive = RevisionDirective(**rd_data)

        self.log(f"Decision: {decision.value.upper()} — {reasoning[:100]}...")
        return decision, reasoning, human_alert, revision_directive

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

        return (
            f"## Debate Round {round_number} of {max_rounds}\n\n"
            f"## Proposed Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Safety Committee Report\n```json\n{report_json}\n```\n\n"
            f"## Laboratory Environment (Current Telemetry)\n```json\n{env_json}\n```\n\n"
            f"Based on the plan, safety reports, and live telemetry, render your decision."
        )
