"""Fire Safety Agent — evaluates flammability, flash points, and explosive risks."""

from __future__ import annotations

import json

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext,
    RiskLevel,
    SafetyReport,
    SynthesisPlan,
)
from chemconsensus.tools.rag import search_manuals
from chemconsensus.tools.reagent_cache import ReagentCache


class FireSafetyAgent(BaseAgent):
    """Safety Committee member specializing in fire and explosion hazards."""

    def __init__(self, config: Config):
        super().__init__(config, name="🔥 Fire Safety Specialist")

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
            "evidence": "Source from Reference Safety Manuals or reasoning"
        }}
    ]
}}
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: ReagentCache | None = None,
    ) -> SafetyReport:
        """Evaluate the synthesis plan for fire and explosion risks."""
        if environment is None:
            environment = EnvironmentContext()

        # Step 1: Query PubChem ReagentCache for GHS Hazard Statements
        ghs_hazards: dict[str, list[str]] = {}
        if cache:
            self.log("Querying ReagentCache for GHS Hazard Statements...")
            
            def _fetch_ghs() -> dict[str, list[str]]:
                hazards: dict[str, list[str]] = {}
                for reagent in plan.all_reagents:
                    entry = cache.get_or_fetch(reagent.name)
                    if entry.toxicity and entry.toxicity.hazard_statements:
                        fire_hazards = [h for h in entry.toxicity.hazard_statements if h.startswith("H2")]
                        if fire_hazards:
                            hazards[reagent.name] = fire_hazards
                return hazards

            import asyncio
            ghs_hazards = await asyncio.to_thread(_fetch_ghs)

        # Step 2: Extract keywords to query the fire safety database
        reagents_str = ", ".join([r.name for r in plan.all_reagents])
        equipment_str = ", ".join(plan.all_equipment)
        # Construct a natural language query for the Semantic Vector Search
        rag_query = f"What are the fire, heating, flammability, and explosion hazards when handling {reagents_str} using {equipment_str}?"
        
        self.log("Querying Fire & Safety Manuals with RAG...")
        import asyncio
        rag_results = await asyncio.to_thread(search_manuals, rag_query, top_k=3)

        sys_prompt = self._build_system_prompt(environment)
        
        user_msg = f"Synthesis Plan:\n{plan.model_dump_json(indent=2, exclude={'raw_response'})}"
        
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
            temperature=0.2,
        )

        parsed = self.parse_json_response(raw_response)
        
        # Ensure robust RiskLevel mapping
        try:
            parsed["overall_risk"] = RiskLevel(parsed.get("overall_risk", "low").lower())
        except ValueError:
            parsed["overall_risk"] = RiskLevel.HIGH
            
        for issue in parsed.get("issues", []):
            try:
                issue["risk_level"] = RiskLevel(issue.get("risk_level", "low").lower())
            except ValueError:
                issue["risk_level"] = RiskLevel.HIGH

        return SafetyReport(
            agent_name=self.name,
            **parsed,
            raw_response=raw_response,
        )
