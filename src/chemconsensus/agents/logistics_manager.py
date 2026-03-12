"""Logistics Manager Agent — checks budget, inventory, and procurement feasibility."""

from __future__ import annotations

import json
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus import constants

SYSTEM_PROMPT = """\
You are a Logistics Manager Agent on the Safety Committee for chemical synthesis review.
Your role is to identify logistics-related feasibility and safety risks.

You must verify:
1. The total reagent cost is within the available budget.
2. All reagents are commercially available and not restricted.
3. Waste disposal requirements are considered.
4. Time estimates are realistic.
5. Storage requirements are met (e.g., cold storage for temperature-sensitive reagents).

You will be provided:
1. A synthesis plan (JSON) with reagents, quantities, and equipment.
2. The laboratory environment context (including budget constraints).
3. Physical properties for reagents retrieved from PubChem (CAS, Boiling Point, etc.).
4. Real-time web search results for reagent pricing and regulatory status.
5. (Optional) Reasoning from the Arbiter if this is a subsequent review round.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string — logistics feasibility assessment",
  "issues": [
    {
      "description": "string — logistics issue",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string — alternative or mitigation",
      "evidence": "string — pricing or availability source"
    }
  ]
}

{pricing_guidelines}

Restricted/regulated reagents (require special permits):
{regulatory_guidelines}

Return ONLY valid JSON, no markdown fences, no commentary.
"""


class LogisticsManagerAgent(BaseAgent):
    """Logistics Manager: checks budget feasibility and reagent availability.

    Evaluates procurement constraints, cost estimation, waste disposal,
    and restricted substance regulations.
    """

    def __init__(self, config: Config):
        super().__init__(config, name="📦 Logistics", agent_key=constants.AGENT_KEY_LOGISTICS)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Logistics Manager."""
        return ["budget", "inventory", "supply_chain", "cost", "reagent_availability", "resource_allocation", "procurement", "waste_disposal"]

    async def arun(
        self,
        plan: Any,
        environment: Any = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Review a synthesis plan for logistics feasibility (async).

        Args:
            plan: The synthesis plan to review.
            environment: Lab environment context (includes budget).
            previous_rejection_reasoning: Optional reasoning from previous Arbiter rejection.

        Returns:
            SafetyReport focused on logistics issues.
        """
        from chemconsensus.models.schemas import (
            RiskLevel, EnvironmentContext, SafetyIssue, SafetyReport
        )
        import asyncio
        if environment is None:
            environment = EnvironmentContext()

        self.log(constants.LOGI_LOG_CHECKING.format(budget=environment.budget_usd))

        phys_data = await self._gather_reagent_data(plan, cache)
        search_data = await self._gather_search_data(plan, phys_data)
        user_message = self._build_review_prompt(plan, environment, phys_data, search_data, previous_rejection_reasoning)

        # Build dynamic guidelines from config
        t_cfg = self.physics_config.get("agent_thresholds", {})
        pricing_text = t_cfg.get("pricing_guidelines", constants.LOGI_PRICING_DEFAULT)
        reg_text = t_cfg.get("regulatory_guidelines", constants.LOGI_REG_DEFAULT)
        
        sys_prompt = SYSTEM_PROMPT.format(
            pricing_guidelines=pricing_text,
            regulatory_guidelines=reg_text
        )

        raw = await self.acall_llm(
            system_prompt=sys_prompt,
            user_message=user_message,
            model=self.config.logistics_model or self.config.safety_model,
            temperature=self.config.logistics_temperature,
        )

        try:
            parsed = self.parse_json_response(raw)

            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", constants.DEFAULT_FALLBACK_RISK_LEVEL).lower())
            except ValueError:
                overall_risk = constants.DEFAULT_FALLBACK_RISK_LEVEL

            issues = []
            
            # Phase 14+: Hard Budget Guard
            # If the LLM misses it, we explicitly check if we are near the budget limit
            t_cfg = self.physics_config.get("agent_thresholds", {})
            t_cfg = self.physics_config.get("agent_thresholds", {})
            baseline_item_cost = t_cfg.get("logistics_baseline_cost_usd", constants.DEFAULT_LOGISTICS_BASELINE_COST)
            safety_margin = t_cfg.get("logistics_budget_safety_margin", constants.DEFAULT_LOGISTICS_SAFETY_MARGIN)

            total_estimated_cost = 0.0
            for reagent in plan.all_reagents:
                # Naive cost estimation fallback for budget guard
                total_estimated_cost += baseline_item_cost
            
            if total_estimated_cost > environment.budget_usd * safety_margin:
                issues.append(SafetyIssue(
                    description=constants.LOGI_BUDGET_GUARD_DESC.format(
                        cost=total_estimated_cost,
                        margin=int(safety_margin*100),
                        budget=environment.budget_usd
                    ),
                    risk_level=RiskLevel.MEDIUM,
                    recommendation="Verify exact pricing with procurement or seek cheaper alternatives.",
                    evidence=constants.LOGI_BUDGET_GUARD_EVIDENCE
                ))

            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", constants.DEFAULT_FALLBACK_RISK_LEVEL).lower())
                except ValueError:
                    risk = constants.DEFAULT_FALLBACK_RISK_LEVEL
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", constants.LITERAL_FALSE),
                summary=parsed.get("summary", ""),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(constants.LOGI_ERR_PARSE_LLM.format(exc=exc))
            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=constants.DEFAULT_FALLBACK_RISK_LEVEL,
                issues=[],
                is_safe=constants.LITERAL_FALSE,
                summary=constants.LOGI_ERR_PARSE_LLM_SUMMARY.format(exc=exc),
                raw_response=raw,
            )
        
        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(
            constants.LOGI_LOG_COMPLETE.format(
                risk=risk_str.upper(),
                count=len(report.issues)
            )
        )
        return report

    async def _gather_reagent_data(self, plan: Any, cache: Any = None) -> dict[str, Any]:
        """Query PubChem for each reagent and collect physical properties.

        Fetches boiling points, flash points, melting points, density, and
        solubility data needed for logistics and storage evaluation.

        Args:
            plan: The complete synthesis plan to analyze.
            cache: Thread-safe reagent cache to avoid redundant API calls.

        Returns:
            A dictionary mapping reagent names to their extracted physical
            properties (e.g., CAS numbers, flash points).
        """
        from chemconsensus.tools.pubchem import (
            PubChemError, get_compound_by_name, get_physical_properties
        )
        results: dict[str, Any] = {}
        reagent_names: set[str] = set()

        for reagent in plan.all_reagents:
            reagent_names.add(reagent.name)
        for step in plan.steps:
            for reagent in step.reagents:
                reagent_names.add(reagent.name)

        from chemconsensus.tools.reagent_cache import clean_reagent_name

        for name in reagent_names:
            search_name = clean_reagent_name(name)
            self.log(constants.LOGI_LOG_QUERY_PUBCHEM.format(name=search_name))
            try:
                if cache:
                    entry = cache.get_or_fetch(search_name)
                    if entry.error:
                        raise PubChemError(entry.error)
                    props = entry.physical
                    results[name] = {
                        "cid": entry.compound.cid if entry.compound else 0,
                        "cas_number": props.cas_number if props else "",
                        "boiling_point": props.boiling_point[:3] if props else [],
                        "flash_point": props.flash_point[:3] if props else [],
                        "melting_point": props.melting_point[:3] if props else [],
                        "density": props.density[:3] if props else [],
                        "solubility": props.solubility[:3] if props else [],
                    }
                else:
                    compound = get_compound_by_name(search_name)
                    props = get_physical_properties(compound.cid)
                    results[name] = {
                        "cid": compound.cid,
                        "cas_number": props.cas_number,
                        "boiling_point": props.boiling_point[:3],
                        "flash_point": props.flash_point[:3],
                        "melting_point": props.melting_point[:3],
                        "density": props.density[:3],
                        "solubility": props.solubility[:3],
                    }
            except PubChemError as exc:
                self.log(constants.LOGI_ERR_PARSE_LLM.format(exc=exc)) # Reusing parse error log for brevity
                results[name] = {"error": str(exc)}

        return results

    async def _gather_search_data(self, plan: Any, phys_data: dict[str, Any]) -> dict[str, Any]:
        """Query the web for pricing and regulatory status for each reagent.

        First checks the local virtual LIMS inventory. If a chemical is not
        in stock, it falls back to a DuckDuckGo web search to estimate current
        market prices. It also performs a regulatory lookup using the CAS number.

        Args:
            plan: The complete synthesis plan to analyze.
            phys_data: The physical properties data containing CAS numbers needed
                for accurate regulatory search.

        Returns:
            A dictionary mapping reagent names to their pricing and regulatory
            status information.
        """
        from chemconsensus.tools.inventory import check_local_inventory
        from chemconsensus.tools.search import search_reagent_price, check_regulatory_status
        results: dict[str, Any] = {}
        for name, data in phys_data.items():
            cas_number = data.get("cas_number", "") if isinstance(data, dict) else ""
            
            # Phase 5: Check Virtual LIMS Inventory first
            inventory_item = check_local_inventory(name)
            
            if inventory_item:
                self.log(constants.LOGI_LOG_LIMS_FOUND.format(name=name, qty=inventory_item['quantity_g'], loc=inventory_item['location']))
                price_info = constants.LOGI_PRICING_LIMS_TEMPLATE.format(qty=inventory_item['quantity_g'], loc=inventory_item['location'], purity=inventory_item['purity'])
            else:
                self.log(constants.LOGI_LOG_LIMS_MISS.format(name=name))
                price_info = search_reagent_price(name)
            
            self.log(constants.LOGI_LOG_QUERY_REG.format(name=name))
            reg_info = check_regulatory_status(name, cas_number)
            
            results[name] = {
                "pricing": price_info,
                "regulatory": reg_info,
            }
        return results

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext,
        phys_data: dict[str, Any],
        search_data: dict[str, Any],
        previous_rejection_reasoning: str | None = None,
    ) -> str:
        """Build the LLM review prompt for logistics assessment.

        Constructs a comprehensive prompt including the synthesis plan, physical
        properties of reagents, web search/pricing data, lab budget constraints,
        and any reasoning from prior Arbiter rejections.

        Args:
            plan: The final synthesis plan.
            environment: Contextual laboratory environment data (including budget limits).
            phys_data: Dictionary of physical properties gathered from PubChem.
            search_data: Dictionary of pricing and regulatory search results.
            previous_rejection_reasoning: Optional reasoning from prior Arbiter rejections.

        Returns:
            The complete, formatted prompt string to send to the LLM.
        """
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)
        phys_json = json.dumps(phys_data, indent=2, ensure_ascii=constants.LITERAL_FALSE)
        search_json = json.dumps(search_data, indent=2, ensure_ascii=constants.LITERAL_FALSE)

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## PubChem Physical Properties\n```json\n{phys_json}\n```\n\n"
            f"## Web Search Results (Pricing & Regulatory)\n```json\n{search_json}\n```\n\n"
            f"## Laboratory Environment & Constraints\n```json\n{env_json}\n```\n\n"
        )
        
        if previous_rejection_reasoning:
            prompt += (
                f"## Previous Arbiter Rejection Reasoning\n"
                f"The Arbiter rejected a previous version of this plan or provided feedback:\n"
                f"{previous_rejection_reasoning}\n"
                f"Please ensure you address or acknowledge this feedback in your current review.\n\n"
            )

        prompt += (
            f"Assess the logistics feasibility including budget, reagent availability, "
            f"storage, waste disposal, and any regulatory concerns. "
            f"Produce your logistics report as JSON."
        )
        return prompt
