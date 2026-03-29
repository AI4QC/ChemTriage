"""Instrument Manager Agent — checks equipment compatibility and lab constraints."""

from __future__ import annotations

import json
import asyncio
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

    PROMISED_CAPABILITIES = ["equipment", "manuals", "sensors", "calibration", "hardware_constraints", "maintenance", "zone_setup", "instrumentation"]

    def __init__(self, config: Config):
        super().__init__(config, name="⚗️ Instrument", agent_key="instrument_manager", capabilities=self.PROMISED_CAPABILITIES)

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
        if environment is None:
            environment = EnvironmentContext()

        self.log("🔬 Reviewing synthesis plan for equipment compatibility...")

        # Gather both equipment manuals and emergency SOPs (legacy RAG)
        equipment_data = await asyncio.to_thread(self._gather_rag_context, plan, environment)

        # Query institutional safety_guidelines per-equipment (ONNX collection)
        equipment_names_for_rag = list(dict.fromkeys(
            equip for equip in plan.all_equipment if equip
        ))[:6]
        institutional_tasks = []
        for name in equipment_names_for_rag:
            query = f"equipment safety operating limits maintenance {name}"
            institutional_tasks.append(
                self._query_safety_guidelines(query, n_results=2, source_filter="instrument")
            )
            institutional_tasks.append(
                self._query_safety_guidelines(query, n_results=2, source_filter="regulation")
            )
        institutional_results = await asyncio.gather(*institutional_tasks) if institutional_tasks else []
        seen_institutional: set[str] = set()
        institutional_snippets: list[str] = []
        for batch in institutional_results:
            for snippet in batch:
                if snippet not in seen_institutional:
                    seen_institutional.add(snippet)
                    institutional_snippets.append(snippet)
        institutional_snippets = institutional_snippets[:5]

        user_message = self._build_review_prompt(plan, environment, equipment_data, previous_rejection_reasoning, institutional_snippets=institutional_snippets)

        raw = await self.acall_llm(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=kwargs.get("model") or self.config.instrument_manager_model or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=self.config.instrument_manager_temperature,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        try:
            parsed = self.parse_json_response(raw)
            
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
                agent_name="Instrument Manager",
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(f"Error parsing Instrument Manager LLM response: {exc}")
            report = SafetyReport(
                agent_name="Instrument Manager",
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=False,
                summary=f"System error: Failed to parse equipment safety response. {exc}",
                raw_response=raw,
            )
        self.log(
            f"Equipment safety review complete. Risk: {report.overall_risk.value.upper()}, Issues: {len(report.issues)}"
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

        try:
            # 1. Search Manuals
            p_params = self.physics_config.get("protocol_parameters", {})
            max_chunks_manuals = p_params.get("max_chunks_instrument_manuals", 3)
            max_chunks_sops = p_params.get("max_chunks_sops", 3)

            for name in equipment_names:
                self.log(f"Querying RAG for equipment manual: {name}")
                try:
                    manual_excerpt_list = search_manuals(name, top_k=int(max_chunks_manuals), collection_name=COLLECTION_MANUALS)
                    results[f"Equipment: {name}"] = "\n\n---\n\n".join(manual_excerpt_list) if manual_excerpt_list else f"No specific manuals found for: {name}. Assuming standard laboratory safety protocols."
                except Exception as exc:
                    self.log(f"Error querying manual for {name}: {exc}")
                    results[f"Equipment: {name}"] = f"Error retrieving manuals: {exc}"

            # 2. Search Emergency SOPs if environment is NOT OK
            # Check if any zone has a status other than OK
            hazard_zones = []
            for zone, status in environment.spatial_status.items():
                status_str = str(status).lower()
                if status_str not in ["ok", "normal", "healthy", "nominal"] and status != ZoneStatus.OK:
                    hazard_zones.append(zone.value if hasattr(zone, "value") else str(zone))
            
            is_fume_hood_ok = str(environment.fume_hood_status).lower() in ["ok", "normal", "healthy", "nominal"]
            
            if hazard_zones or not is_fume_hood_ok:
                query_terms = " ".join(hazard_zones) + " Emergency Standard Operating Procedure Safety"
                self.log(f"Active environmental hazards detected. Querying SOPs for: {query_terms}")
                try:
                    sop_excerpts = search_manuals(query_terms, top_k=int(max_chunks_sops), collection_name=COLLECTION_SOPS)
                    if sop_excerpts:
                        results["EMERGENCY_SOP"] = "\n\n---\n\n".join(sop_excerpts)
                except Exception as exc:
                    self.log(f"Error querying SOPs: {exc}")

            return results
        except Exception as exc:
            self.log(f"Critical error in RAG context gathering: {exc}")
            return results

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        equipment_data: dict[str, str],
        previous_rejection_reasoning: str | None = None,
        institutional_snippets: list[str] | None = None,
    ) -> str:
        """Build the LLM review prompt for equipment analysis."""
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)

        # Format RAG excerpts
        manual_sections = []
        for equip_name, excerpt in equipment_data.items():
            manual_sections.append(f"### {equip_name}\n{excerpt}")
        manual_text = "\n\n".join(manual_sections) if manual_sections else "No relevant equipment manuals or SOPs retrieved."

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Retrieved RAG Context (Manuals & SOPs)\n{manual_text}\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
        )
        if institutional_snippets:
            prompt += "## Institutional Safety Guidelines (RAG)\n"
            for snippet in institutional_snippets:
                prompt += f"- {snippet}\n"
            prompt += "\n"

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
