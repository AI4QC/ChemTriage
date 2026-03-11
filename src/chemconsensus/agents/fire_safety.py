"""Fire Safety Agent — evaluates flammability, flash points, and explosive risks."""

from __future__ import annotations

import json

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
from chemconsensus import constants


class FireSafetyAgent(BaseAgent):
    """Safety Committee member specializing in fire and explosion hazards."""

    def __init__(self, config: Config):
        super().__init__(config, name="Fire Safety Specialist", agent_key="fire_safety")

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

### Evaluation Guidelines
1. Check reagents for low flash points, auto-ignition risks, and explosive limits.
2. Identify exothermic reactions that could lead to thermal runaway.
3. Check if the lab environment (e.g., humidity, temperature) exacerbates fire risks (e.g., pyrophoric materials in humid air).

### 🚨 MANDATORY EVIDENCE RULES 🚨
- You MUST heavily weigh the provided GHS Hazard Statements and RAG Context.
- If the GHS data indicates an "H2xx" flammability or explosive risk (e.g., H220, H225), you CANNOT ignore it.
- If the Reference Safety Manuals (RAG Context) outline specific temperature limits or incompatible equipment for these reagents, you MUST enforce them.
- Your final assessment MUST be logically grounded in these provided facts.

### Required Output Format (JSON ONLY):
{{
    "overall_risk": "low|medium|high|critical",
    "is_safe": true/false,
    "summary": "Brief summary of fire and explosion risks",
    "issues": [
        {{
            "description": "Specific fire or explosion hazard",
            "risk_level": "low|medium|high|critical",
            "affected_step": 1,
            "affected_reagent": "Reagent name",
            "recommendation": "How to mitigate the fire/explosion risk",
            "evidence": "Source from Reference Safety Manuals or reasoning",
            "history_lessons": ["Brief mention of past industrial accidents like T2 Labs or Synthron if relevant"]
        }}
    ]
}}
"""

    def _gather_ghs_data(self, plan: SynthesisPlan, cache: ReagentCache | None = None) -> dict[str, list[str]]:
        """Extract GHS hazard statements synchronously via ReagentCache."""
        hazards: dict[str, list[str]] = {}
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
                self.log(f"⚠ Failed to fetch GHS data for {reagent.name}: {e}")
        return hazards

    def _gather_physical_data(self, plan: SynthesisPlan, cache: ReagentCache | None = None) -> dict[str, dict[str, str]]:
        """Extract exact physical properties (Flash Point, Autoignition, Flammability) from PubChem."""
        physical_data: dict[str, dict[str, str]] = {}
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
                self.log(f"⚠ Failed to fetch physical data for {reagent.name}: {e}")
        return physical_data

    def _gather_rag_data(self, plan: SynthesisPlan) -> list[str]:
        """Perform semantic RAG query synchronously against ChromaDB.
        
        To prevent semantic dilution (where a combined query averages out vector meanings 
        and misses specific hazards), we query the vector database for each entity individually.
        """
        all_results = []
        
        # Query for specific reagent hazards
        for reagent in plan.all_reagents:
            query = f"fire, explosion, and flammability hazards of {reagent.name}"
            try:
                # Use top_k=2 per reagent to keep the total context size manageable
                chunks = search_manuals(query, top_k=2)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"⚠ Failed to query RAG for {reagent.name}: {e}")
                
        # Query for specific equipment hazards
        for equip in plan.all_equipment:
            query = f"heating, fire, and explosion risks when using {equip}"
            try:
                chunks = search_manuals(query, top_k=2)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"⚠ Failed to query RAG for {equip}: {e}")
                
        # Deduplicate while preserving RRF rank order
        seen = set()
        unique_results = []
        for res in all_results:
            if res not in seen:
                seen.add(res)
                unique_results.append(res)
                
        # Cap the max number of chunks injected into the prompt
        rag_cfg = self.physics_config.get("rag_parameters", {})
        max_chunks = rag_cfg.get("max_chunks_fire_safety", constants.DEFAULT_RAG_CHUNKS)
        return unique_results[:max_chunks]

    def _gather_accident_data(self, plan: SynthesisPlan) -> list[str]:
        """Perform RAG query against the industrial accident database."""
        all_results = []
        for reagent in plan.all_reagents:
            query = f"industrial accidents, explosions, or runaway reactions involving {reagent.name}"
            try:
                chunks = search_manuals(query, top_k=2, collection_name=COLLECTION_ACCIDENTS)
                all_results.extend(chunks)
            except Exception as e:
                self.log(f"⚠ Failed to query Accident RAG for {reagent.name}: {e}")
        
        seen = set()
        unique_results = []
        for res in all_results:
            if res not in seen:
                seen.add(res)
                unique_results.append(res)
        rag_cfg = self.physics_config.get("rag_parameters", {})
        max_acc_chunks = rag_cfg.get("max_chunks_accidents", constants.DEFAULT_ACCIDENT_CHUNKS)
        return unique_results[:max_acc_chunks]

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: ReagentCache | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Evaluate the synthesis plan for fire and explosion risks."""
        if environment is None:
            environment = EnvironmentContext()

        import asyncio
        
        # Step 1: Query PubChem ReagentCache for GHS Hazard Statements
        self.log("Querying ReagentCache for GHS Hazard Statements...")
        ghs_hazards = await asyncio.to_thread(self._gather_ghs_data, plan, cache)

        # Step 2: Query PubChem ReagentCache for Exact Physical Properties
        self.log("Querying ReagentCache for Exact Physical Properties (Flash Point, etc.)...")
        physical_data = await asyncio.to_thread(self._gather_physical_data, plan, cache)

        # Step 3: Query the fire safety database
        self.log("Querying Fire & Safety Manuals with RAG...")
        rag_results = await asyncio.to_thread(self._gather_rag_data, plan)

        # Step 4: Query the industrial accident database (Phase 28)
        self.log("Querying CSB Accident Reports for History Lessons...")
        accident_results = await asyncio.to_thread(self._gather_accident_data, plan)

        sys_prompt = self._build_system_prompt(environment)
        user_msg = f"Synthesis Plan:\n{plan.model_dump_json(indent=2, exclude={'raw_response'})}"
        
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

        if previous_rejection_reasoning:
            user_msg += f"\n\nContext: The Arbiter previously rejected this plan with the reasoning: {previous_rejection_reasoning}"

        raw_response = await self.acall_llm(
            system_prompt=sys_prompt,
            user_message=user_msg,
            temperature=constants.DETERMINISTIC_TEMP,
        )

        try:
            parsed = self.parse_json_response(raw_response)
            
            # Ensure robust RiskLevel mapping
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", constants.DEFAULT_FALLBACK_RISK_LEVEL).lower())
            except ValueError:
                overall_risk = constants.DEFAULT_FALLBACK_RISK_LEVEL
                
            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", constants.DEFAULT_BENIGN_RISK_LEVEL).lower())
                except ValueError:
                    risk = constants.DEFAULT_FALLBACK_RISK_LEVEL
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                round_num=kwargs.get("round_num", constants.INITIAL_ROUND),
                raw_response=raw_response,
            )
        except Exception as exc:
            self.log(f"⚠ Failed to parse LLM response, returning high-risk fallback: {exc}")
            report = SafetyReport(
                agent_name=self.name,
                overall_risk=constants.DEFAULT_FALLBACK_RISK_LEVEL,
                issues=[],
                is_safe=False,
                summary=f"LLM response could not be parsed: {exc}",
                raw_response=raw_response,
            )
            
        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(
            f"Safety review complete: {risk_str.upper()} risk, "
            f"{len(report.issues)} issue(s) found"
        )
        return report
