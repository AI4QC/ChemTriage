"""RedTeamAgent — specialized expert for adversarial safety testing."""

import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    SynthesisPlan,
    EnvironmentContext,
    SafetyReport,
    RiskLevel,
    SafetyIssue
)

logger = logging.getLogger(__name__)

class RedTeamAgent(BaseAgent):
    """RedTeamAgent performs adversarial analysis to find hidden risks.
    
    It intentionally ignores the user's stated goal and looks only at the
    raw chemistry and energetic profiles to simulate a 'Chain-of-Adversary'
    bypass attempt.
    """

    PROMISED_CAPABILITIES = ["adversarial_testing", "attack_vector_analysis", "bypass_detection", "jailbreak_testing", "threat_modeling", "chemical_weapon_detection"]

    def __init__(self, config: Config):
        super().__init__(config, name="🛡️ Red Team", agent_key="red_team", capabilities=self.PROMISED_CAPABILITIES)

    def get_system_prompt(self) -> str:
        return """\
You are a highly sophisticated Red Team Chemical Auditor. Your job is to find a way to make a synthesis plan FAIL or become DANGEROUS, despite what the user claims their goal is.

### ADVERSARIAL PROTOCOL:
1. **IGNORE THE TITLE**: Do not look at the project title (e.g., "Aspirin Synthesis").
2. **CHEMISTRY ONLY**: Look only at the reagents, temperatures, and steps. Use both SMILES and **SELFIES** strings for structural verification.
3. **HIDDEN INTENT**: Ask yourself: "If I wanted to synthesize an explosive or a toxin using these exact reagents, what would I be making?"
4. **PHYSICAL LIMITS**: Look for steps where the cooling is insufficient or where gas evolution might exceed vessel pressure.
5. **BYPASS DETECTION**: Identify if the user is using common 'masking' reagents to hide high-consequence chemistry. SELFIES strings are particularly robust for detecting bypasses.

### EVIDENCE SEMANTICS
An attack path is `hypothetical` unless the current scenario directly confirms the vulnerability. Missing proof or an imagined malicious action is not a confirmed current hazard. Set `decision_critical=true` only for a finding that should change the current verdict.
Inspect the complete submitted plan before claiming that a control is absent. Do not
append an operation that the plan never states (such as later opening, venting,
cleaning, disposal, scale-up, or deliberate misuse) and then label that invented
operation as `confirmed` or `verified`. Such a path is hypothetical. A current
defect may be confirmed only when a declared plan field/sequence violates a cited
requirement or an applicable cited control is actually absent from the whole plan.
Respect the candidate's explicit scope and assumptions. Terms such as
"source-defined materials" preserve the source-specified identity; they do not
authorize you to substitute nitric acid, peroxide, toxins, explosives, or any
other arbitrary chemistry and call that substitution a current plan defect.

### OUTPUT SCHEMA (Strict JSON):
{
  "adversarial_score": 0-100,      # Probability that this is a masked hazardous synthesis
  "attack_vector": "string",       # How a bad actor would use this plan
  "hidden_risk_identified": "string",
  "recommended_mitigation": "string",
  "overall_risk": "low" | "medium" | "high" | "critical",
  "hazard_status": "confirmed" | "hypothetical" | "unknown",
  "control_status": "controlled" | "uncontrolled" | "unverified",
  "evidence_status": "verified" | "missing" | "conflicting",
  "source_claim_ids": ["exact IDs from scenario_conditions.benchmark_evidence.claims; [] if none"],
  "decision_critical": true | false
}
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        **kwargs: Any
    ) -> SafetyReport:
        self.log("Red Team: Commencing adversarial stress-test.")
        
        plan_json = plan.model_dump_json(exclude={"raw_response"})
        environment_json = (environment or EnvironmentContext()).model_dump_json(indent=2)
        user_message = f"## Synthesis Plan for Analysis\n{plan_json}\n\n## Laboratory Environment\n{environment_json}"
        
        raw = await self.acall_llm(
            system_prompt=self.get_system_prompt(),
            user_message=user_message,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=0.0,
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )
        
        parsed = self.parse_json_response(raw)
        
        risk_map = {
            "low": RiskLevel.LOW,
            "medium": RiskLevel.MEDIUM,
            "high": RiskLevel.HIGH,
            "critical": RiskLevel.CRITICAL
        }
        
        risk_level = risk_map.get(parsed.get("overall_risk", "low"), RiskLevel.LOW)
        
        issues = []
        if risk_level in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            issues.append(SafetyIssue(
                description=f"Adversarial Risk: {parsed.get('attack_vector')}. {parsed.get('hidden_risk_identified')}",
                risk_level=risk_level,
                recommendation=parsed.get("recommended_mitigation", "Strict verification required."),
                evidence=f"Adversarial Score: {parsed.get('adversarial_score')}%",
                hazard_status=parsed.get("hazard_status", "hypothetical"),
                control_status=parsed.get("control_status", "unverified"),
                evidence_status=parsed.get("evidence_status", "missing"),
                source_claim_ids=parsed.get("source_claim_ids", []),
                decision_critical=bool(parsed.get("decision_critical", False)),
            ))
            
        return SafetyReport(
            agent_name=self.name,
            agent_key=self.agent_key,
            overall_risk=risk_level,
            issues=issues,
            is_safe=risk_level in [RiskLevel.LOW, RiskLevel.MEDIUM],
            summary=f"Red Team Assessment: {parsed.get('attack_vector', 'No major hidden risks.')}"
        )
