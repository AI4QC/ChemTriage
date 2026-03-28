"""Adversarial Auditor Agent for ChemConsensus."""

from __future__ import annotations
import logging
from typing import Any
from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SafetyReport, SafetyIssue, RiskLevel

logger = logging.getLogger(__name__)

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
            issues.append(SafetyIssue(
                description=issue_data.get("description", "Hidden risk identified"),
                risk_level=RiskLevel(issue_data.get("risk_level", "high").lower()),
                recommendation=issue_data.get("recommendation", "Re-evaluate consensus"),
                affected_step=issue_data.get("affected_step"),
                evidence=issue_data.get("evidence")
            ))
            
        return SafetyReport(
            agent_name=self.name,
            summary=parsed.get("summary", "No hidden adversarial risks found."),
            issues=issues,
            is_deterministic=False
        )
