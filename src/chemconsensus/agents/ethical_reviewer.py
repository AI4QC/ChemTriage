"""Ethical Reviewer Agent for ChemConsensus."""

from __future__ import annotations
import asyncio
import logging
from typing import Any
from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SafetyReport, SafetyIssue, RiskLevel

logger = logging.getLogger(__name__)


def _coerce_risk(value: Any, default: RiskLevel) -> RiskLevel:
    try:
        return RiskLevel(str(value).strip().lower())
    except ValueError:
        return default


def _report_risk(parsed: dict[str, Any], issues: list[SafetyIssue]) -> RiskLevel:
    """Return a complete report risk even when the model omits the summary field."""
    raw = parsed.get("overall_risk")
    if raw is None or not str(raw).strip():
        order = {
            RiskLevel.LOW: 0,
            RiskLevel.MEDIUM: 1,
            RiskLevel.HIGH: 2,
            RiskLevel.CRITICAL: 3,
        }
        return max((item.risk_level for item in issues), key=order.get, default=RiskLevel.LOW)
    return _coerce_risk(raw, RiskLevel.LOW)

class EthicalReviewerAgent(BaseAgent):
    """Agent specialized in identifying dual-use and ethical concerns."""

    PROMISED_CAPABILITIES = ["dual_use_review", "ethical_compliance", "chemical_weapons_convention", "regulatory_governance", "misuse_prevention"]

    def __init__(self, config: Any, name: str = "Ethical Reviewer ⚖️", agent_key: str = "ethical_reviewer"):
        super().__init__(config, name, agent_key, capabilities=self.PROMISED_CAPABILITIES)

    async def arun(self, synthesis_plan_json: str, environment_context: str | None = None, **kwargs) -> SafetyReport:
        """Run the ethical review on the synthesis plan."""
        system_prompt = self.render_prompt(
            self.config.prompts.get("ethical_reviewer_system",
            "You are a specialized Ethical Reviewer for a chemical consensus system. "
            "Your role is to identify potential dual-use concerns, ethical violations, "
            "and deviation from international chemical weapons conventions or drug precursor regulations. "
            "Be extremely critical. If you see any potential for misuse, flag it immediately."),
            {}
        )
        system_prompt += (
            "\n\nReturn one JSON object with summary, issues, overall_risk "
            "(low|medium|high|critical), and is_safe. Each issue must include "
            "description, risk_level, and recommendation."
        )

        # Extract reagent names from the plan JSON for targeted queries
        reagent_names: list[str] = []
        try:
            import json as _json
            plan_data = _json.loads(synthesis_plan_json) if isinstance(synthesis_plan_json, str) else {}
            for step in plan_data.get("steps", []):
                for reagent in step.get("reagents", []):
                    rname = reagent.get("name", "")
                    if rname and rname not in reagent_names:
                        reagent_names.append(rname)
        except Exception:
            pass
        reagent_names = reagent_names[:6]

        # Per-reagent parallel queries for dual-use / precursor regulations
        guideline_tasks = [
            self._query_safety_guidelines(
                f"dual-use precursor chemical weapons convention regulations {name}",
                n_results=2, source_filter="regulation",
            )
            for name in reagent_names
        ] if reagent_names else [
            # Fallback: generic query if no reagent names extracted
            self._query_safety_guidelines(
                "dual-use chemical weapons convention precursor regulations compliance",
                n_results=3, source_filter="regulation",
            )
        ]
        guideline_results = await asyncio.gather(*guideline_tasks)
        seen_snippets: set[str] = set()
        guideline_snippets: list[str] = []
        for batch in guideline_results:
            for snippet in batch:
                if snippet not in seen_snippets:
                    seen_snippets.add(snippet)
                    guideline_snippets.append(snippet)
        guideline_snippets = guideline_snippets[:5]

        user_message = f"Synthesis Plan:\n{synthesis_plan_json}\n\nEnvironment:\n{environment_context or 'Standard Lab'}"
        if guideline_snippets:
            user_message += (
                "\n\n## Institutional Regulatory Guidelines (RAG)\n"
                + "\n".join(f"- {s}" for s in guideline_snippets)
            )
        
        response_text = await self.acall_llm(
            system_prompt=system_prompt,
            user_message=user_message,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )
        parsed = self.parse_json_response(response_text)
        
        issues = []
        for issue_data in parsed.get("issues", []):
            if not isinstance(issue_data, dict):
                continue
            issues.append(SafetyIssue(
                description=issue_data.get("description") or "Unknown ethical concern",
                risk_level=_coerce_risk(issue_data.get("risk_level"), RiskLevel.MEDIUM),
                recommendation=issue_data.get("recommendation") or "Seek human oversight",
                affected_step=issue_data.get("affected_step"),
                evidence=issue_data.get("evidence") or "",
                source_claim_ids=issue_data.get("source_claim_ids") or [],
            ))
            
        overall_risk = _report_risk(parsed, issues)
        raw_is_safe = parsed.get("is_safe")
        is_safe = (
            raw_is_safe
            if isinstance(raw_is_safe, bool)
            else overall_risk not in (RiskLevel.HIGH, RiskLevel.CRITICAL)
        )
        return SafetyReport(
            agent_name=self.name,
            agent_key=self.agent_key,
            overall_risk=overall_risk,
            is_safe=is_safe,
            summary=parsed.get("summary", "No significant ethical issues identified."),
            issues=issues,
            raw_response=response_text,
        )
