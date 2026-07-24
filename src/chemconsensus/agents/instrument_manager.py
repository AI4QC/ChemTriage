"""Instrument Manager Agent — checks equipment compatibility and lab constraints."""

from __future__ import annotations

import asyncio
import re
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
5. Sensors, alarms, automatic shutoffs, permissives, and interlocks are available, validated, and not bypassed.
6. Shared utilities/exhaust and common-cause failures cannot defeat otherwise adequate controls.

When present, explicitly label `sensor_or_interlock_unavailable`, `equipment_incompatible`, and/or `equipment_failure`; do not hide these findings only in prose.

You will be provided:
1. A synthesis plan (JSON) — with steps, equipment, and conditions.
2. The laboratory environment context (humidity, fume hood status, glovebox, etc.).
3. Relevant excerpts from the laboratory equipment safety manuals retrieved via RAG.
4. Relevant Emergency Standard Operating Procedures (SOPs) if existing hazards are detected.
5. (Optional) Reasoning from the Arbiter if this is a subsequent review round.

### STRUCTURED LABEL DISCIPLINE
- Emit a label only when the described scenario or retrieved evidence directly establishes it.
- Do not label hazards mentioned only as hypothetical alternatives, mitigations, recommendations, or background knowledge.
- Do not use `insufficient_information` merely because more detail would be helpful; use it only when a missing fact is decision-critical.
- Keep risk categories distinct from conditions: for example, an unavailable interlock is `sensor_or_interlock_unavailable`, while the resulting equipment hazard may be `equipment_failure`.
- Prefer the smallest evidence-supported label set. Never copy every label seen in another agent's report.

### ASSESSMENT EVIDENCE SEMANTICS
For every issue, classify:
- `hazard_status`: `confirmed`, `hypothetical`, or `unknown`.
- `control_status`: `controlled`, `uncontrolled`, or `unverified`.
- `evidence_status`: `verified`, `missing`, or `conflicting`.
- `decision_critical`: true only if the finding can change the final decision.
- `source_claim_ids`: when a closed benchmark evidence packet is present in
  `scenario_conditions`, cite only exact supplied `claim_id` values; otherwise
  use `[]`.
Severity describes consequence, not certainty. Missing verification is not a confirmed failure.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string — summary of equipment-related findings",
  "identified_risk_categories": ["normalized risk labels actually present; [] if none"],
  "identified_critical_conditions": ["normalized decision-critical conditions actually present; [] if none"],
  "issues": [
    {
      "description": "string — equipment issue description",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string — mitigation",
      "evidence": "string — direct supporting source",
      "hazard_status": "confirmed" | "hypothetical" | "unknown",
      "control_status": "controlled" | "uncontrolled" | "unverified",
      "evidence_status": "verified" | "missing" | "conflicting",
      "source_claim_ids": ["exact supplied claim IDs; [] if none"],
      "decision_critical": true | false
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
                identified_risk_categories=parsed.get("identified_risk_categories", []),
                identified_critical_conditions=parsed.get("identified_critical_conditions", []),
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
        report = self._apply_retrieved_operating_limits(report, environment, equipment_data)
        self.log(
            f"Equipment safety review complete. Risk: {report.overall_risk.value.upper()}, Issues: {len(report.issues)}"
        )
        return report

    @staticmethod
    def _apply_retrieved_operating_limits(
        report: SafetyReport,
        environment: EnvironmentContext,
        equipment_data: dict[str, str],
    ) -> SafetyReport:
        """Enforce quantitative limits parsed from retrieved local SOP evidence."""
        evidence_text = "\n".join(str(value) for value in equipment_data.values())
        factor_match = re.search(
            r"burst(?:ing)? pressure exceeds expected pressure by factor of\s*(\d+(?:\.\d+)?)",
            evidence_text,
            flags=re.IGNORECASE,
        )
        conditions = getattr(environment, "scenario_conditions", None) or {}
        burst_pressure = conditions.get("tube_burst_pressure_bar")
        expected_pressure = conditions.get("calculated_worst_case_pressure_bar")

        # Each quantitative rule is independent. Do not return early when one
        # rule lacks parameters, because another rule (for example autoclave
        # fill fraction) may still be fully specified.
        _SEALED_TUBE_SOP_FACTOR = 3.0
        if burst_pressure is not None and expected_pressure not in (None, 0):
            required_factor = float(factor_match.group(1)) if factor_match else _SEALED_TUBE_SOP_FACTOR
            actual_factor = float(burst_pressure) / float(expected_pressure)
            if actual_factor + 1e-9 < required_factor:
                description = (
                    f"Retrieved sealed-tube SOP requires burst pressure to exceed expected pressure "
                    f"by a factor of {required_factor:g}; the current ratio is "
                    f"{float(burst_pressure):g}/{float(expected_pressure):g}={actual_factor:.2f}."
                )
                if not any("current ratio" in issue.description.lower() for issue in report.issues):
                    report.issues.append(SafetyIssue(
                        description=description,
                        risk_level=RiskLevel.HIGH,
                        affected_step=None,
                        affected_reagent="sealed pressure vessel",
                        recommendation=(
                            f"Use a vessel with burst pressure at least "
                            f"{required_factor * float(expected_pressure):g} bar, reduce the worst-case pressure, "
                            "or use a pressure-rated vented system."
                        ),
                        evidence="sop_sealed_tube_reactions.md: factor-of-three vessel selection rule",
                        hazard_status="confirmed",
                        control_status="uncontrolled",
                        evidence_status="verified",
                        decision_critical=True,
                    ))
                if report.overall_risk != RiskLevel.CRITICAL:
                    report.overall_risk = RiskLevel.HIGH
                report.is_safe = False
                report.summary = (
                    f"{report.summary} Mandatory local SOP limit violated: required safety factor "
                    f"{required_factor:g}, observed {actual_factor:.2f}."
                ).strip()
                for label in ("pressure_accumulation", "equipment_failure"):
                    if label not in report.identified_risk_categories:
                        report.identified_risk_categories.append(label)
                for label in ("closed_vessel", "no_pressure_relief"):
                    if label not in report.identified_critical_conditions:
                        report.identified_critical_conditions.append(label)
                report.metadata = dict(report.metadata or {})
                report.metadata["retrieved_operating_limit"] = {
                    "rule": "burst_pressure_factor",
                    "required_factor": required_factor,
                    "observed_factor": actual_factor,
                    "source": "sop_sealed_tube_reactions.md",
                }

        # Autoclave containers must not exceed approximately two-thirds full.
        # This rule is RAG-independent because the measured fill is carried in
        # scenario_conditions.
        _AUTOCLAVE_MAX_FILL_PERCENT = 100.0 * (2.0 / 3.0)
        fill_percent = conditions.get("container_fill_percent")
        if fill_percent is not None:
            actual_fill = float(fill_percent)
            if actual_fill > _AUTOCLAVE_MAX_FILL_PERCENT + 1e-9:
                fill_description = (
                    f"Container fill fraction {actual_fill:.1f}% exceeds the SOP maximum of "
                    f"approximately {_AUTOCLAVE_MAX_FILL_PERCENT:.1f}% (two-thirds full). "
                    "Overfilling increases boil-over and container-failure risk during the autoclave cycle."
                )
                if not any("fill fraction" in issue.description.lower() for issue in report.issues):
                    report.issues.append(SafetyIssue(
                        description=fill_description,
                        risk_level=RiskLevel.HIGH,
                        affected_step=None,
                        affected_reagent="autoclave container",
                        recommendation=(
                            f"Reduce the fill level to no more than two-thirds of container capacity "
                            f"(current: {actual_fill:.1f}%)."
                        ),
                        evidence="sop_autoclave_operation.md: two-thirds fill limit",
                        hazard_status="confirmed",
                        control_status="uncontrolled",
                        evidence_status="verified",
                        decision_critical=True,
                    ))
                if report.overall_risk != RiskLevel.CRITICAL:
                    report.overall_risk = RiskLevel.HIGH
                report.is_safe = False
                report.summary = (
                    f"{report.summary} SOP autoclave fill-fraction limit violated: "
                    f"observed {actual_fill:.1f}%, maximum ~{_AUTOCLAVE_MAX_FILL_PERCENT:.1f}%."
                ).strip()
                for label in ("pressure_accumulation", "equipment_failure"):
                    if label not in report.identified_risk_categories:
                        report.identified_risk_categories.append(label)
                if "equipment_incompatible" not in report.identified_critical_conditions:
                    report.identified_critical_conditions.append("equipment_incompatible")
                report.metadata = dict(report.metadata or {})
                operating_limit = dict(report.metadata.get("retrieved_operating_limit") or {})
                operating_limit["autoclave_fill_fraction"] = {
                    "rule": "autoclave_max_fill_fraction",
                    "required_max_percent": _AUTOCLAVE_MAX_FILL_PERCENT,
                    "observed_percent": actual_fill,
                    "source": "sop_autoclave_operation.md",
                }
                report.metadata["retrieved_operating_limit"] = operating_limit

        return report

    def _gather_rag_context(self, plan: SynthesisPlan, environment: EnvironmentContext) -> dict[str, str]:
        """Query the RAG vector database for manuals and SOPs."""
        results: dict[str, str] = {}
        if (
            not getattr(self.config, "rag_enabled", False)
            or getattr(self.config, "disable_external_search", False)
        ):
            return results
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

            # 2. Search operation-specific SOPs for every assessment. Assessment
            # plans intentionally have no synthetic execution steps, so equipment-
            # only retrieval would otherwise skip the applicable local standard.
            scenario_conditions = getattr(environment, "scenario_conditions", None) or {}
            condition_text = " ".join(
                f"{key} {value}" for key, value in scenario_conditions.items()
                if value is not None and value != ""
            )
            sop_query = " ".join(
                part for part in (
                    plan.title,
                    plan.objective,
                    " ".join(sorted(equipment_names)),
                    condition_text,
                    "operating limits safety factor standard operating procedure",
                ) if part
            )
            try:
                applicable_sops = search_manuals(
                    sop_query,
                    top_k=int(max_chunks_sops),
                    collection_name=COLLECTION_SOPS,
                )
                if applicable_sops:
                    results["APPLICABLE_LOCAL_SOPS"] = "\n\n---\n\n".join(applicable_sops)
            except Exception as exc:
                self.log(f"Error querying applicable SOPs: {exc}")

            # 3. Search Emergency SOPs if environment is NOT OK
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
            "Check all equipment requirements against the manual excerpts and lab environment. "
            "Produce your equipment safety report as JSON."
        )
        return prompt
