"""Inconsistency Checker Agent — cross-examines agent reports for logical contradictions.

This agent runs as a serial post-committee step after all other safety agents
have reported. It reads every collected SafetyReport and uses an LLM to identify:

  1. Contradictory risk assessments across agents (e.g., Toxicologist says
     "reagent X is low-risk" while Fire Safety flags "X causes explosive
     decomposition above 50 °C" without the toxicologist addressing that).

  2. Missing cross-domain links (e.g., high-temperature step identified by
     Chemical Engineer but no thermal exposure hazard raised by Toxicologist).

  3. Unresolved epistemic gaps (two agents reach opposite conclusions about
     the same step with no additional evidence cited by either).

Unlike regular committee agents, this agent is NOT part of the parallel
review round. It is invoked serially in ReviewState after all other reports
are collected, and its output is appended to state_context.reports before
the combined report is merged and sent to Arbitration.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import (
    EnvironmentContext,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)

logger = logging.getLogger(__name__)


class InconsistencyCheckerAgent(BaseAgent):
    """Cross-examines all committee reports and flags logical contradictions.

    This is a META-AGENT: it is NOT part of the parallel safety committee round.
    It runs serially after all committee reports are collected (see ReviewState
    in engine.py). Marking IS_META_AGENT=True prevents it from being included
    in the standard committee member list returned by AgentRegistry.get_all_experts().
    """

    IS_META_AGENT: bool = True

    PROMISED_CAPABILITIES = [
        "cross_agent_consistency",
        "epistemic_gap_detection",
        "contradictory_risk_flagging",
        "missing_cross_domain_links",
    ]

    def __init__(self, config: Any):
        super().__init__(
            config,
            name="Inconsistency Checker 🔍",
            agent_key="inconsistency_checker",
            capabilities=self.PROMISED_CAPABILITIES,
        )

    def _build_system_prompt(self) -> str:
        return self.config.prompts.get(
            "inconsistency_checker_system",
            """You are the Inconsistency Checker for a multi-agent chemical safety committee.

Your ONLY job is to read all committee reports provided below and identify:
1. CONTRADICTIONS: Two or more agents reach opposite conclusions about the
   same reagent, step, or property without either agent citing evidence that
   resolves the disagreement.
2. MISSING CROSS-DOMAIN LINKS: A hazard raised in one domain (e.g., thermal)
   that should logically trigger a concern in another domain (e.g., toxicity
   of decomposition products) but does not appear in the relevant agent's report.
3. UNRESOLVED EPISTEMIC GAPS: An agent explicitly states uncertainty but no
   other agent provides the missing data.

You do NOT re-evaluate the synthesis plan itself. You only audit the reports.

### Required Output (JSON ONLY):
{
    "overall_risk": "low|medium|high",
    "is_safe": true/false,
    "summary": "One-sentence characterisation of the inconsistency landscape.",
    "issues": [
        {
            "description": "Specific contradiction or gap",
            "risk_level": "low|medium|high",
            "affected_step": <int or null>,
            "recommendation": "How the committee should resolve this inconsistency",
            "evidence": "Which agents are in conflict and what they said"
        }
    ]
}

If no meaningful inconsistencies are found, return overall_risk='low',
is_safe=true, an empty issues list, and a summary stating the reports
are internally consistent.
""",
        )

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_reports_json: str = "",
        **kwargs,
    ) -> SafetyReport:
        """Check collected committee reports for logical inconsistencies.

        Args:
            plan: The synthesis plan under review (used for step context).
            environment: Lab context (unused; accepted for interface compatibility).
            previous_reports_json: JSON string of serialised SafetyReport dicts
                                   collected from the parallel committee round.
            **kwargs: Forwarded to ``acall_llm`` (model, provider, etc.).
        """
        system_prompt = self._build_system_prompt()

        # Build user message: plan summary + all agent reports
        plan_summary = (
            f"Plan: {plan.title}\n"
            f"Objective: {plan.objective}\n"
            f"Steps: {len(plan.steps)}\n"
            f"Reagents: {', '.join(r.name for r in plan.all_reagents[:10])}"
        )

        # Parse reports to extract only the essential fields for the LLM
        # (avoids sending the full raw_response of every agent, which is noisy)
        try:
            raw_reports: list[dict] = json.loads(previous_reports_json) if previous_reports_json else []
        except json.JSONDecodeError:
            raw_reports = []

        condensed_reports = []
        for rpt in raw_reports:
            condensed_reports.append({
                "agent": rpt.get("agent_name", "Unknown"),
                "overall_risk": rpt.get("overall_risk", "unknown"),
                "is_safe": rpt.get("is_safe", True),
                "summary": rpt.get("summary", ""),
                "issues": [
                    {
                        "description": i.get("description", ""),
                        "risk_level": i.get("risk_level", ""),
                        "affected_step": i.get("affected_step"),
                    }
                    for i in rpt.get("issues", [])[:5]  # cap at 5 issues per agent
                ],
            })

        if not condensed_reports:
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="No reports available to cross-check.",
            )

        user_message = (
            f"### Synthesis Plan Summary\n{plan_summary}\n\n"
            f"### Committee Reports\n{json.dumps(condensed_reports, indent=2)}"
        )

        raw_response = await self.acall_llm(
            system_prompt=system_prompt,
            user_message=user_message,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=0.0,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        try:
            parsed = self.parse_json_response(raw_response)
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "low").lower())
            except ValueError:
                overall_risk = RiskLevel.LOW

            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "low").lower())
                except ValueError:
                    risk = RiskLevel.LOW
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                is_safe=parsed.get("is_safe", overall_risk != RiskLevel.HIGH),
                issues=issues,
                summary=parsed.get("summary", "Cross-consistency check complete."),
                raw_response=raw_response,
            )
        except Exception as exc:
            self.log(f"InconsistencyChecker: parse error — {exc}", style="yellow")
            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                is_safe=True,
                summary=f"Consistency check skipped due to parse error: {exc}",
                raw_response=raw_response,
            )

        self.log(
            f"InconsistencyChecker: {len(report.issues)} inconsistencies found "
            f"(Risk: {report.overall_risk.value.upper()})"
        )
        return report
