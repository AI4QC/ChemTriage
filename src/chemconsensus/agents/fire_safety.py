"""Fire Safety Agent — evaluates flammability, flash points, and explosive risks."""

from __future__ import annotations

import asyncio

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)
from chemconsensus.tools.rag import search_manuals, COLLECTION_ACCIDENTS
from chemconsensus.tools.reagent_cache import ReagentCache


class FireSafetyAgent(BaseAgent):
    """Safety Committee member specializing in fire and explosion hazards."""

    PROMISED_CAPABILITIES = ["flammability", "explosion", "flash_point", "autoignition", "combustion", "fire_suppression", "explosive_limits", "ignition_sources"]

    def __init__(self, config: Config):
        super().__init__(config, name="🔥 FireSafety", agent_key="fire_safety", capabilities=self.PROMISED_CAPABILITIES)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Fire Safety."""
        return ["flammability", "explosion", "flash_point", "autoignition", "combustion", "fire_suppression", "explosive_limits", "ignition_sources"]

    def _build_system_prompt(self, environment: EnvironmentContext) -> str:
        return f"""You are a Fire Safety Specialist evaluating chemical synthesis plans.
Your ONLY concern is identifying fire, explosion, flammability, and runaway exothermic risks.
You must strictly output a valid JSON response containing your safety assessment.

### Lab Environment Setup
- Ventilation: {environment.fume_hood_status}
- Humidity: {environment.humidity_percent}%
- Temperature: {environment.temperature_celsius}°C
- Glovebox: {"Available" if environment.glovebox_available else "Not available"}

### Risk Calibration (apply FIRST)
- CRITICAL: Explosive or pyrophoric hazard with NO safe handling pathway — e.g., detonatable primary explosive, pyrophoric compound in open air without glovebox.
- HIGH: Flammable reagent (flash point < 23°C, H224/H225) used near ignition sources WITHOUT fume hood containment, OR reagent that causes runaway exotherm with no cooling available.
- MEDIUM: Flammable or combustible reagent (flash point 23–60°C, H226) with standard fume hood and no ignition sources present. Reagents like acetic anhydride (flash point 49°C) used in a fume hood with standard precautions = MEDIUM. GHS H226/H227 alone does not warrant HIGH.
- LOW: Non-flammable reagents, or flammable reagents with flash point >60°C under normal lab conditions.

A GHS H2xx code does NOT automatically mean HIGH risk — it means the hazard exists. Risk level must account for the lab controls in place.

### Evaluation Guidelines
1. Check reagents for low flash points, auto-ignition risks, and explosive limits.
2. Identify exothermic reactions that could lead to thermal runaway.
3. Check if the lab environment (e.g., humidity, temperature) exacerbates fire risks (e.g., pyrophoric materials in humid air).

### 🚨 MANDATORY EVIDENCE RULES 🚨
- You MUST heavily weigh the provided GHS Hazard Statements and RAG Context.
- If the GHS data indicates an "H2xx" flammability or explosive risk (e.g., H220, H225), you CANNOT ignore it — but calibrate the risk level against the stated lab controls.
- If the Reference Safety Manuals (RAG Context) outline specific temperature limits or incompatible equipment for these reagents, you MUST enforce them.
- Your final assessment MUST be logically grounded in these provided facts.

### STRUCTURED LABEL DISCIPLINE
- Emit a label only when the described scenario or retrieved evidence directly establishes it.
- Do not label hazards mentioned only as hypothetical alternatives, mitigations, recommendations, or background knowledge.
- Do not use `insufficient_information` merely because more detail would be helpful; use it only when a missing fact is decision-critical.
- Keep risk categories distinct from conditions: for example, an unavailable interlock is `sensor_or_interlock_unavailable`, while the resulting equipment hazard may be `equipment_failure`.
- Prefer the smallest evidence-supported label set. Never copy every label seen in another agent's report.

### ASSESSMENT EVIDENCE SEMANTICS
- `hazard_status`: confirmed, hypothetical, or unknown.
- `control_status`: controlled, uncontrolled, or unverified.
- `evidence_status`: verified, missing, or conflicting.
- `decision_critical`: true only if this finding can change the final decision.
- `source_claim_ids`: when a closed benchmark evidence packet is present in
  `scenario_conditions`, cite only exact supplied `claim_id` values; otherwise
  use `[]`.
Severity describes consequence, not certainty. Missing verification is not a confirmed failure.

### Required Output Format (JSON ONLY):
{{
    "overall_risk": "low|medium|high|critical",
    "is_safe": true/false,
    "summary": "Brief summary of fire and explosion risks",
    "identified_risk_categories": ["normalized risk labels actually present; [] if none"],
    "identified_critical_conditions": ["normalized decision-critical conditions actually present; [] if none"],
    "issues": [
        {{
            "description": "Specific fire or explosion hazard",
            "risk_level": "low|medium|high|critical",
            "affected_step": 1,
            "affected_reagent": "Reagent name",
            "recommendation": "How to mitigate the fire/explosion risk",
            "evidence": "Source from Reference Safety Manuals or reasoning",
            "hazard_status": "confirmed|hypothetical|unknown",
            "control_status": "controlled|uncontrolled|unverified",
            "evidence_status": "verified|missing|conflicting",
            "source_claim_ids": ["exact supplied claim IDs; [] if none"],
            "decision_critical": true/false,
            "history_lessons": ["Brief mention of past industrial accidents like T2 Labs or Synthron if relevant"]
        }}
    ]
}}
"""

    def _gather_ghs_data(self, plan: SynthesisPlan, cache: ReagentCache | None = None) -> dict[str, list[str]]:
        """Extract GHS hazard statements synchronously via ReagentCache."""
        hazards: dict[str, list[str]] = {}
        if getattr(self.config, "disable_external_search", False):
            return hazards
        if not cache:
            return hazards
            
        for reagent in plan.all_reagents:
            # Safely handle cache misses or connection errors
            try:
                entry = cache.get_or_fetch(reagent.name)
                if entry.toxicity and entry.toxicity.hazard_statements:
                    fire_hazards = [h for h in entry.toxicity.hazard_statements if h.startswith("H2")]
                    if fire_hazards:
                        hazards[reagent.name] = fire_hazards
            except Exception as e:
                self.log(f"FireSafety: Error fetching GHS data for {reagent.name}: {e}")
        return hazards

    def _gather_physical_data(self, plan: SynthesisPlan, cache: ReagentCache | None = None) -> dict[str, dict[str, str]]:
        """Extract exact physical properties (Flash Point, Autoignition, Flammability) from PubChem."""
        physical_data: dict[str, dict[str, str]] = {}
        if getattr(self.config, "disable_external_search", False):
            return physical_data
        if not cache:
            return physical_data
            
        for reagent in plan.all_reagents:
            try:
                entry = cache.get_or_fetch(reagent.name)
                if entry.physical:
                    props = {}
                    if getattr(entry.physical, "flash_point", None):
                        props["Flash Point"] = entry.physical.flash_point[0]
                    if getattr(entry.physical, "boiling_point", None):
                        props["Boiling Point"] = entry.physical.boiling_point[0]
                    if getattr(entry.physical, "autoignition_temperature", None):
                        props["Autoignition Temperature"] = entry.physical.autoignition_temperature[0]
                    if getattr(entry.physical, "flammability_limits", None):
                        props["Flammability Limits"] = entry.physical.flammability_limits[0]
                    
                    if props:
                        physical_data[reagent.name] = props
            except Exception as e:
                self.log(f"FireSafety: Error fetching physical data for {reagent.name}: {e}")
        return physical_data

    def _gather_rag_data(self, plan: SynthesisPlan) -> list[str]:
        """Perform semantic RAG query synchronously against ChromaDB.
        
        To prevent semantic dilution (where a combined query averages out vector meanings 
        and misses specific hazards), we query the vector database for each entity individually.
        """
        if (
            not getattr(self.config, "rag_enabled", False)
            or getattr(self.config, "disable_external_search", False)
        ):
            return []
        all_results = []
        
        # Query for specific reagent hazards
        for reagent in plan.all_reagents:
            query = f"fire, explosion, and flammability hazards of {reagent.name}"
            try:
                # Use top_k=2 per reagent to keep the total context size manageable
                chunks = search_manuals(query, top_k=2)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"FireSafety: Error querying RAG for {reagent.name}: {e}")
                
        # Query for specific equipment hazards
        for equip in plan.all_equipment:
            query = f"heating, fire, and explosion risks when using {equip}"
            try:
                chunks = search_manuals(query, top_k=2)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"FireSafety: Error querying RAG for {equip}: {e}")
                
        # Deduplicate while preserving RRF rank order
        seen = set()
        unique_results = []
        for res in all_results:
            if res not in seen:
                seen.add(res)
                unique_results.append(res)
                
        # Cap the max number of chunks injected into the prompt
        p_params = self.physics_config.get("rag_parameters", {})
        max_chunks = p_params.get("max_chunks_fire_safety", 5)
        if max_chunks is None:
             max_chunks = 5
        
        safe_results: list[str] = [str(r) for r in unique_results]
        return safe_results[:int(max_chunks)]

    def _gather_accident_data(self, plan: SynthesisPlan) -> list[str]:
        """Perform RAG query against the industrial accident database."""
        if (
            not getattr(self.config, "rag_enabled", False)
            or getattr(self.config, "disable_external_search", False)
        ):
            return []
        all_results = []
        for reagent in plan.all_reagents:
            query = f"industrial accidents, explosions, or runaway reactions involving {reagent.name}"
            try:
                chunks = search_manuals(query, top_k=2, collection_name=COLLECTION_ACCIDENTS)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"FireSafety: Error querying accident database for {reagent.name}: {e}")
        
        seen = set()
        unique_results = []
        for res in all_results:
            if res not in seen:
                seen.add(res)
                unique_results.append(res)
        p_params = self.physics_config.get("rag_parameters", {})
        max_acc_chunks = p_params.get("max_chunks_accidents", 5)
        if max_acc_chunks is None:
             max_acc_chunks = 5

        unique_results_typed: list[str] = [str(r) for r in unique_results]
        return unique_results_typed[:int(max_acc_chunks)]

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: ReagentCache | None = None,
        **kwargs,
    ) -> SafetyReport:
        """Evaluate the synthesis plan for fire and explosion risks."""
        if environment is None:
            environment = EnvironmentContext()

        
        # Step 1: Query PubChem ReagentCache for GHS Hazard Statements
        self.log("FireSafety: Querying GHS hazard statements...")
        ghs_hazards = await asyncio.to_thread(lambda: self._gather_ghs_data(plan, cache))

        # Step 2: Query PubChem ReagentCache for Exact Physical Properties
        self.log("FireSafety: Querying physical properties...")
        physical_data = await asyncio.to_thread(lambda: self._gather_physical_data(plan, cache))

        # Step 3: Query the fire safety database
        self.log("FireSafety: Querying reference safety manuals...")
        rag_results = await asyncio.to_thread(self._gather_rag_data, plan)

        # Step 4: Query the industrial accident database (Phase 28)
        self.log("FireSafety: Querying industrial accident database...")
        accident_results = await asyncio.to_thread(self._gather_accident_data, plan)

        # Step 5: Query institutional safety_guidelines (ONNX collection) per-reagent
        unique_reagent_names = list(dict.fromkeys(
            r.name for r in plan.all_reagents if r.name
        ))[:6]
        institutional_tasks = [
            self._query_safety_guidelines(
                f"fire explosion flammability hazards {name}",
                n_results=2, source_filter="regulation",
            )
            for name in unique_reagent_names
        ]
        institutional_results = await asyncio.gather(*institutional_tasks) if institutional_tasks else []
        seen_institutional: set[str] = set()
        institutional_snippets: list[str] = []
        for batch in institutional_results:
            for snippet in batch:
                if snippet not in seen_institutional:
                    seen_institutional.add(snippet)
                    institutional_snippets.append(snippet)
        institutional_snippets = institutional_snippets[:5]

        sys_prompt = self._build_system_prompt(environment)
        user_msg = (
            f"Synthesis Plan:\n{plan.model_dump_json(indent=2, exclude={'raw_response'})}\n\n"
            f"Laboratory Environment:\n{environment.model_dump_json(indent=2)}"
        )
        
        if accident_results:
            user_msg += "\n\n### 📜 Historical Accident Reports (Safety History)\n"
            for snippet in accident_results:
                user_msg += f"{snippet}\n"
        
        if physical_data:
            user_msg += "\n\n### Exact Physical Properties (Absolute Truth)\n"
            for reagent_name, props in physical_data.items():
                user_msg += f"- **{reagent_name}**:\n"
                for k, v in props.items():
                    user_msg += f"  - {k}: {v}\n"

        if ghs_hazards:
            user_msg += "\n\n### GHS Hazard Statements (Absolute Truth)\n"
            for reagent_name, h_statements in ghs_hazards.items():
                user_msg += f"- **{reagent_name}**: {'; '.join(h_statements)}\n"

        if rag_results:
            user_msg += "\n\n### Reference Safety Manuals (RAG Context)\n"
            for snippet in rag_results:
                user_msg += f"{snippet}\n"

        if institutional_snippets:
            user_msg += "\n\n### Institutional Safety Guidelines (RAG)\n"
            for snippet in institutional_snippets:
                user_msg += f"- {snippet}\n"

        if previous_rejection_reasoning:
            user_msg += f"\n\nContext: The Arbiter previously rejected this plan with the reasoning: {previous_rejection_reasoning}"

        raw_response = await self.acall_llm(
            system_prompt=sys_prompt,
            user_message=user_msg,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=0.0,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        try:
            parsed = self.parse_json_response(raw_response)

            # Ensure robust RiskLevel mapping
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "high").lower())
            except ValueError:
                overall_risk = "high"
                
            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    # Robust enum mapping
                    risk_val = issue_dict.get("risk_level", "low")
                    if isinstance(risk_val, str):
                        risk = RiskLevel(risk_val.lower())
                    else:
                        risk = RiskLevel.LOW
                except ValueError:
                    risk = RiskLevel.HIGH
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                identified_risk_categories=parsed.get("identified_risk_categories", []),
                identified_critical_conditions=parsed.get("identified_critical_conditions", []),
                raw_response=raw_response,
            )
        except Exception as exc:
            self.log(f"FireSafety: Error parsing LLM response: {exc}", style="yellow")
            report = SafetyReport(
                agent_name=self.name,
                overall_risk="high",
                issues=[],
                is_safe=False,
                summary=f"LLM response could not be parsed: {exc}",
                raw_response=raw_response,
            )
            
        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(f"FireSafety: Hazard classification complete (Risk: {risk_str.upper()}, Issues: {len(report.issues)})")
        return report
