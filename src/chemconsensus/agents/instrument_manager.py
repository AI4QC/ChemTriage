"""Instrument Manager Agent — checks equipment compatibility and lab constraints."""

from __future__ import annotations

import json
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    RiskLevel,
    EnvironmentContext,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)
from chemconsensus.tools.rag import search_manuals

SYSTEM_PROMPT = """\
You are an Instrument Manager Agent on the Safety Committee for chemical synthesis review.
Your role is to identify equipment-related safety risks in a proposed synthesis plan.

You must verify:
1. All required equipment is compatible with the reagents and conditions.
2. Equipment operating limits are not exceeded (temperature, pressure, RPM).
3. The lab environment supports the required equipment (e.g., glovebox availability).
4. Equipment maintenance status does not create hazards.

You will be provided:
1. A synthesis plan (JSON) — with steps, equipment, and conditions.
2. The laboratory environment context (humidity, fume hood status, glovebox, etc.).
3. Relevant excerpts from the laboratory equipment safety manuals retrieved via RAG.
4. (Optional) Reasoning from the Arbiter if this is a subsequent review round.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string — summary of equipment-related findings",
  "issues": [
    {
      "description": "string — equipment issue description",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string — mitigation",
      "evidence": "string — source"
    }
  ]
}

IMPORTANT: Base your safety assessment on the EQUIPMENT MANUAL EXCERPTS provided.
These are real safety guidelines from laboratory equipment manuals.
If the manuals mention specific limits, enforce them strictly.

Return ONLY valid JSON, no markdown fences, no commentary.
"""


class InstrumentManagerAgent(BaseAgent):
    """Instrument Manager: checks equipment compatibility and operating limits.

    Uses embedded equipment knowledge base plus LLM reasoning to identify
    equipment-related hazards in synthesis plans.
    """

    def __init__(self, config: Config):
        """Initialize the InstrumentManagerAgent.

        Args:
            config: The global configuration object containing LLM settings
                and API keys.
        """
        super().__init__(config, name="⚙️ Instrument Manager")

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Review a synthesis plan for equipment-related issues (async).

        Args:
            plan: The synthesis plan to review.
            environment: Lab environment context.
            previous_rejection_reasoning: Optional reasoning from previous Arbiter rejection.

        Returns:
            SafetyReport focused on equipment issues.
        """
        import asyncio
        if environment is None:
            environment = EnvironmentContext()

        self.log("Reviewing equipment compatibility and lab constraints...")

        equipment_data = await asyncio.to_thread(self._gather_equipment_data, plan)
        user_message = self._build_review_prompt(plan, environment, equipment_data, previous_rejection_reasoning)

        raw = await self.acall_openai(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=self.config.instrument_model or self.config.safety_model,
            temperature=self.config.instrument_temperature,
        )

        try:
            parsed = self.parse_json_response(raw)
            
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "high").lower())
            except ValueError:
                overall_risk = RiskLevel.HIGH
                
            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "high").lower())
                except ValueError:
                    risk = RiskLevel.HIGH
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))
                
            report = SafetyReport(
                agent_name="Instrument Manager",
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(f"⚠ Failed to parse LLM response, returning high-risk fallback: {exc}")
            report = SafetyReport(
                agent_name="Instrument Manager",
                overall_risk=RiskLevel("high"),
                issues=[],
                is_safe=False,
                summary=f"LLM response could not be parsed: {exc}",
                raw_response=raw,
            )
        self.log(
            f"Equipment review complete: {report.overall_risk.value.upper()} risk, "
            f"{len(report.issues)} issue(s)"
        )
        return report

    def _gather_equipment_data(self, plan: SynthesisPlan) -> dict[str, str]:
        """Query the RAG vector database for each piece of equipment in the plan.

        This method extracts all unique equipment names from the synthesis plan
        (both global equipment and step-specific equipment) and performs a semantic
        search against the embedded laboratory safety manuals.

        Args:
            plan: The complete synthesis plan to analyze.

        Returns:
            A dictionary mapping equipment names to retrieved manual excerpts
            as formatted strings.
        """
        results: dict[str, str] = {}
        equipment_names: set[str] = set()

        for equip in plan.all_equipment:
            equipment_names.add(equip)
        for step in plan.steps:
            for equip in step.equipment:
                equipment_names.add(equip)

        # Build a context string from reagents for better RAG queries
        reagent_context = ", ".join(
            r.name for r in plan.all_reagents
        ) if plan.all_reagents else ""

        for name in equipment_names:
            self.log(f"  Querying equipment manual RAG for: {name}")
            try:
                manual_excerpt_list = search_manuals(name)
                results[name] = "\n\n---\n\n".join(manual_excerpt_list) if manual_excerpt_list else f"No manual entries found for '{name}'."
            except Exception as exc:
                self.log(f"  ⚠ RAG query failed for {name!r}: {exc}")
                results[name] = f"Manual query failed: {exc}"

        return results

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        equipment_data: dict[str, str],
        previous_rejection_reasoning: str | None = None,
    ) -> str:
        """Build the LLM review prompt for equipment analysis.

        Constructs a comprehensive prompt that includes the synthesis plan,
        the retrieved laboratory manual excerpts (RAG data), the current
        environmental context, and any feedback from previous review rounds.

        Args:
            plan: The synthesis plan to be reviewed.
            environment: The laboratory environment context (e.g., fume hood status).
            equipment_data: Dictionary mapping equipment names to their manual excerpts.
            previous_rejection_reasoning: Optional reasoning from previous Arbiter rejections.

        Returns:
            The complete, formatted prompt string to send to the LLM.
        """
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)

        # Format RAG excerpts
        manual_sections = []
        for equip_name, excerpt in equipment_data.items():
            manual_sections.append(f"### {equip_name}\n{excerpt}")
        manual_text = "\n\n".join(manual_sections) if manual_sections else "No manual data retrieved."

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Equipment Manual Excerpts (from RAG)\n{manual_text}\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
        )
        if previous_rejection_reasoning:
            prompt += (
                f"## Previous Arbiter Rejection Reasoning\n"
                f"The Arbiter rejected a previous version of this plan or provided feedback:\n"
                f"{previous_rejection_reasoning}\n"
                f"Please ensure you address or acknowledge this feedback in your current review.\n\n"
            )
        prompt += (
            f"Check all equipment requirements against the manual excerpts and lab environment. "
            f"Produce your equipment safety report as JSON."
        )
        return prompt
