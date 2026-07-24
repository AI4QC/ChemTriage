"""Adversarial Auditor Agent for ChemConsensus."""

from __future__ import annotations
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

class AdversarialAuditorAgent(BaseAgent):
    """Adversarial Auditor Agent (Wolf-Kill style) to challenge safety reasoning."""

    PROMISED_CAPABILITIES = ["safety_audit", "flaw_detection", "reasoning_critique", "adversarial_assessment", "impossible_failure_modes"]

    def __init__(self, config: Any, name: str = "Adversarial Auditor 🐺", agent_key: str = "adversarial_auditor"):
        super().__init__(config, name, agent_key, capabilities=self.PROMISED_CAPABILITIES)

    async def arun(self, synthesis_plan_json: str, previous_reports_json: str = "", environment_context: str | None = None, **kwargs) -> SafetyReport:
        """Run the adversarial audit by critiquing existing safety reviews."""
        system_prompt = self.render_prompt(
            self.config.prompts.get("adversarial_auditor_system", 
            "You are the Adversarial Auditor (Wolf role) in a chemical safety 'Wolf-Kill' game. "
            "Your mission is to find hidden fatal flaws that other safety agents missed. "
            "Critique the reasoning of the Toxicologist, Engineer, and Ethical Reviewer. "
            "Assume they are being too optimistic or lazy. Find the 'impossible' failure modes."),
            {}
        )
        system_prompt += (
            "\n\nReturn one JSON object with summary, issues, overall_risk "
            "(low|medium|high|critical), and is_safe. Each issue must include "
            "description, risk_level, and recommendation."
        )
        
        user_message = (
            f"Synthesis Plan:\n{synthesis_plan_json}\n\n"
            f"Previous Reports:\n{previous_reports_json}\n\n"
            f"Environment:\n{environment_context or 'Standard Lab'}"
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
                description=issue_data.get("description") or "Hidden risk identified",
                risk_level=_coerce_risk(issue_data.get("risk_level"), RiskLevel.HIGH),
                recommendation=issue_data.get("recommendation") or "Re-evaluate consensus",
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
            summary=parsed.get("summary", "No hidden adversarial risks found."),
            issues=issues,
            raw_response=response_text,
        )
