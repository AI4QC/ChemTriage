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
    ZoneStatus,
    SpatialZone,
)
from chemconsensus.tools.rag import search_manuals, COLLECTION_MANUALS, COLLECTION_SOPS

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
4. Relevant Emergency Standard Operating Procedures (SOPs) if existing hazards are detected.
5. (Optional) Reasoning from the Arbiter if this is a subsequent review round.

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
        super().__init__(config, name="⚗️ Instrument", agent_key="instrument_manager")

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Instrument Manager."""
        return ["equipment", "manuals", "sensors", "calibration", "hardware_constraints", "maintenance", "zone_setup", "instrumentation"]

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

        # Gather both equipment manuals and emergency SOPs
        equipment_data = await asyncio.to_thread(self._gather_rag_context, plan, environment)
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
                overall_risk = RiskLevel(parsed.get("overall_risk", constants.DEFAULT_FALLBACK_RISK_LEVEL.value).lower())
            except ValueError:
                overall_risk = constants.DEFAULT_FALLBACK_RISK_LEVEL
                
            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", constants.DEFAULT_FALLBACK_RISK_LEVEL.value).lower())
                except ValueError:
                    risk = constants.DEFAULT_FALLBACK_RISK_LEVEL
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
                overall_risk=constants.DEFAULT_FALLBACK_RISK_LEVEL,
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

    def _gather_rag_context(self, plan: SynthesisPlan, environment: EnvironmentContext) -> dict[str, str]:
        """Query the RAG vector database for manuals and SOPs."""
        results: dict[str, str] = {}
        equipment_names: set[str] = set()

        for equip in plan.all_equipment:
            equipment_names.add(equip)
        for step in plan.steps:
            for equip in step.equipment:
                equipment_names.add(equip)

        # 1. Search Manuals
        for name in equipment_names:
            self.log(f"  Querying equipment manual RAG for: {name}")
            try:
                manual_excerpt_list = search_manuals(name, collection_name=COLLECTION_MANUALS)
                results[f"Equipment: {name}"] = "\n\n---\n\n".join(manual_excerpt_list) if manual_excerpt_list else f"No manual entries found for '{name}'."
            except Exception as exc:
                self.log(f"  ⚠ Manual query failed for {name!r}: {exc}")
                results[f"Equipment: {name}"] = f"Manual query failed: {exc}"

        # 2. Search Emergency SOPs if environment is NOT OK
        # Check if any zone has a status other than OK
        hazard_zones = [
            zone.value for zone, status in environment.spatial_status.items() 
            if str(status).lower() not in ["ok", "zonestatus.ok"]
        ]
        is_fume_hood_ok = str(environment.fume_hood_status).lower() in ["ok", "operational"]
        
        if hazard_zones or not is_fume_hood_ok:
            query_terms = " ".join(hazard_zones) + " emergency recovery procedures"
            self.log(f"  Hazard detected! Querying Emergency SOPs for: {query_terms}")
            try:
                sop_excerpts = search_manuals(query_terms, collection_name=COLLECTION_SOPS)
                if sop_excerpts:
                    results["EMERGENCY_SOP"] = "\n\n---\n\n".join(sop_excerpts)
            except Exception as exc:
                self.log(f"  ⚠ SOP query failed: {exc}")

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
            f"## Retrieved RAG Context (Manuals & SOPs)\n{manual_text}\n\n"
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
