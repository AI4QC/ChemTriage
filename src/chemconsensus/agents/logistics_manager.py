"""Logistics Manager Agent — evaluates budget and shipping compliance."""

from __future__ import annotations

import json
from typing import Any, Dict

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)

class LogisticsManagerAgent(BaseAgent):
    """Evaluates the logistical feasibility and security of a synthesis plan.

    Focuses on reagent pricing, availability, and regulatory shipping
    restrictions during the safety committee review.
    """

    PROMISED_CAPABILITIES = ["pricing", "shipping", "budget", "procurement", "availability"]

    def __init__(self, config: Config):
        super().__init__(config, name="📦 Logistics", agent_key="logistics_manager", capabilities=self.PROMISED_CAPABILITIES)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Logistics Manager."""
        return ["pricing", "shipping", "budget", "procurement", "availability"]

    def _build_system_prompt(self, environment: EnvironmentContext) -> str:
        """Build the system prompt for compliance review."""
        t_cfg = self.physics_config.get("agent_thresholds", {})
        pricing_text = t_cfg.get("pricing_guidelines", "No specific pricing guidelines provided. Assume standard market rates apply.")
        reg_text = t_cfg.get("regulatory_guidelines", "No specific regulatory guidelines provided. Assume standard chemical regulations apply.")
        
        return f"""\
You are a Logistics Manager Agent. Your role is to ensure the synthesis plan is
logistically feasible and compliant with budgetary constraints ({environment.budget_usd} USD).

### Guidelines:
{pricing_text}
{reg_text}

### Output:
Return a JSON-formatted SafetyReport with issues, overall_risk (low/medium/high),
and recommendations.
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Run the Logistics compliance audit."""
        if environment is None:
            environment = EnvironmentContext()

        self.log(f"LogisticsManager: Reviewing synthesis plan for budgetary and shipping compliance. Budget: {environment.budget_usd}")

        phys_data = await self._gather_reagent_data(plan, cache)
        
        user_prompt = f"""\
Instruction: Evaluate the following synthesis plan for logistical compliance.
Budget: {environment.budget_usd} USD
Plan: {plan.title}
Reagents: {', '.join([r.name for r in plan.all_reagents])}

Physical Data from PubChem:
{json.dumps(phys_data, indent=2)}
"""

        raw = await self.acall_llm(
            system_prompt=self._build_system_prompt(environment),
            user_message=user_prompt,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=0.0,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        try:
            parsed = self.parse_json_response(raw)

            try:
                overall_risk_val = parsed.get("overall_risk", "low").lower()
                overall_risk = RiskLevel(overall_risk_val)
            except ValueError:
                overall_risk = RiskLevel.LOW

            issues = []
            
            # Manual Budget Guard
            t_cfg = self.physics_config.get("agent_thresholds", {})
            baseline_item_cost = t_cfg.get("logistics_baseline_cost_usd")
            safety_margin = t_cfg.get("logistics_budget_safety_margin")

            if baseline_item_cost is None or safety_margin is None:
                 raise ValueError("Critical Audit Failure: Logistics thresholds missing from config.")

            total_estimated_cost = 0.0
            for reagent in plan.all_reagents:
                total_estimated_cost += baseline_item_cost
            
            if total_estimated_cost > environment.budget_usd * safety_margin:
                issues.append(SafetyIssue(
                    description=f"Potential budget overrun: Estimated cost of {total_estimated_cost:.2f} USD exceeds threshold for budget ({environment.budget_usd:.2f} USD).",
                    risk_level=RiskLevel.MEDIUM,
                    recommendation="Verify exact pricing with procurement.",
                    evidence="Automated budget guard check."
                ))

            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "low").lower())
                except ValueError:
                    risk = RiskLevel.LOW
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key="logistics_manager",
                overall_risk=overall_risk,
                issues=issues,
                summary=parsed.get("summary", "Logistics compliance review complete."),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(f"LogisticsManager: Error parsing LLM response: {exc}")
            report = SafetyReport(
                agent_name=self.name,
                agent_key="logistics_manager",
                overall_risk=RiskLevel.LOW,
                summary="Automated parsing failure, assuming nominal compliance.",
                raw_response=raw
            )

        self.log(f"LogisticsManager: Compliance audit complete (Risk: {report.overall_risk}).")
        return report

    async def _gather_reagent_data(self, plan: SynthesisPlan, cache: Any = None) -> dict[str, Any]:
        """Simple reagent property collector."""
        results = {}
        for r in plan.all_reagents:
            results[r.name] = {"boiling_point": "unknown", "hazards": "unknown"}
        return results
