"""Scale-Up Risk Agent — evaluates hazards that emerge when scaling beyond lab bench quantities."""

from __future__ import annotations

import json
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


class ScaleUpRiskAgent(BaseAgent):
    """Safety Committee member specializing in scale-dependent hazards."""

    PROMISED_CAPABILITIES = [
        "scale_up", "heat_transfer", "mixing_uniformity", "thermal_runaway",
        "surface_to_volume", "mass_transfer", "accumulation_risk",
    ]

    def __init__(self, config: Config):
        super().__init__(config, name="Scale-Up Risk", agent_key="scale_up_risk", capabilities=self.PROMISED_CAPABILITIES)

    def get_capabilities(self) -> list[str]:
        return self.PROMISED_CAPABILITIES

    def _build_system_prompt(self, environment: EnvironmentContext) -> str:
        return f"""You are a Process Scale-Up Safety Specialist evaluating chemical synthesis plans.
Your ONLY concern is identifying risks that emerge or worsen when scaling the proposed synthesis.

### Lab Environment
- Fume Hood: {environment.fume_hood_status}
- Temperature: {environment.temperature_celsius} C

### Evaluation Guidelines
1. Surface-to-volume ratio: larger vessels lose heat slower. An exotherm easily managed in a 50 mL flask can cause thermal runaway in a 5 L reactor.
2. Mixing dead zones: incomplete mixing at larger scales can create local hot spots or concentration gradients, leading to side reactions or decomposition.
3. Reagent addition rate: batch addition of a reactive reagent at scale (vs. dropwise at bench) can cause sudden heat release or gas evolution.
4. Accumulation risk: if a reagent is added faster than it reacts, unreacted material accumulates and may react all at once (Synthron 2024 explosion pattern).
5. Cooling capacity: lab-scale ice baths or jacketed flasks may not provide sufficient cooling at scale.
6. Pressure buildup: gas-evolving reactions that vent safely from an open flask can pressurize a sealed reactor.

### Required Output Format (JSON ONLY):
{{
    "overall_risk": "low|medium|high|critical",
    "is_safe": true/false,
    "summary": "Brief summary of scale-up risks",
    "issues": [
        {{
            "description": "Specific scale-dependent hazard",
            "risk_level": "low|medium|high|critical",
            "affected_step": 1,
            "recommendation": "Mitigation strategy for scaled operation",
            "evidence": "Physical reasoning or reference to known incidents"
        }}
    ]
}}
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache=None,
        **kwargs,
    ) -> SafetyReport:
        if environment is None:
            environment = EnvironmentContext()

        sys_prompt = self._build_system_prompt(environment)

        # Retrieve per-reagent scale-up safety guidelines (parallel)
        unique_reagent_names = list(dict.fromkeys(
            r.name for r in plan.all_reagents if r.name
        ))[:6]
        guideline_tasks = [
            self._query_safety_guidelines(
                f"scale-up thermal runaway accumulation risk cooling capacity {name}",
                n_results=2, source_filter="regulation",
            )
            for name in unique_reagent_names
        ]
        guideline_results = await asyncio.gather(*guideline_tasks) if guideline_tasks else []
        seen_snippets: set[str] = set()
        guideline_snippets: list[str] = []
        for batch in guideline_results:
            for snippet in batch:
                if snippet not in seen_snippets:
                    seen_snippets.add(snippet)
                    guideline_snippets.append(snippet)
        guideline_snippets = guideline_snippets[:5]

        user_msg = f"Synthesis Plan:\n{plan.model_dump_json(indent=2, exclude={'raw_response'})}"

        if guideline_snippets:
            user_msg += (
                "\n\n## Institutional Safety Guidelines (RAG)\n"
                + "\n".join(f"- {s}" for s in guideline_snippets)
            )

        if previous_rejection_reasoning:
            user_msg += f"\n\nPrevious rejection: {previous_rejection_reasoning}"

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
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "medium").lower())
            except ValueError:
                overall_risk = RiskLevel.MEDIUM

            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "low").lower())
                except ValueError:
                    risk = RiskLevel.MEDIUM
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", True),
                summary=parsed.get("summary", ""),
                raw_response=raw_response,
            )
        except Exception as exc:
            self.log(f"ScaleUpRisk: Error parsing response: {exc}", style="yellow")
            report = SafetyReport(
                agent_name=self.name,
                overall_risk=RiskLevel.MEDIUM,
                issues=[],
                is_safe=False,
                summary=f"LLM response could not be parsed: {exc}",
                raw_response=raw_response,
            )

        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(f"ScaleUpRisk: Assessment complete (Risk: {risk_str.upper()}, Issues: {len(report.issues)})")
        return report
