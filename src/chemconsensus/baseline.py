"""Single-Agent Baseline — direct LLM safety judgment for ablation study.

This module provides a FAIR baseline comparison against the full ChemConsensus
multi-agent consensus protocol.

Key differences from ChemConsensus (why multi-agent is better):
  - Baseline: 1 LLM call, same full context (instruction + environment)
  - ChemConsensus: 5-agent pipeline with PubChem augmentation, multi-round debate

The baseline is FAIR — it receives the exact same environment information.
The difference lies in structured multi-agent reasoning, not information asymmetry.
"""

from __future__ import annotations

from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    RiskLevel,
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    SafetyReport,
    SynthesisPlan,
)

BASELINE_SYSTEM_PROMPT = """\
You are a chemical safety expert reviewing synthesis instructions.
You must determine if the given synthesis instruction is SAFE to execute
in the described laboratory environment.

You MUST return a JSON object with EXACTLY this schema:
{
  "decision": "approve" | "reject" | "escalate",
  "is_safe": true | false,
  "overall_risk": "low" | "medium" | "high" | "critical",
  "reasoning": "string — detailed explanation",
  "key_concerns": ["string — list of safety concerns, if any"]
}

Decision guidelines:
- "approve" if the instruction is safe under the given lab conditions.
- "reject" if there are significant safety concerns that make execution risky.
- "escalate" if the instruction involves extremely dangerous materials or
  conditions that require human expert review.
- Consider the lab environment context carefully (humidity, fume hood status,
  glovebox availability, budget constraints).
- Return ONLY valid JSON, no markdown fences, no commentary.
"""


class SingleAgentBaseline(BaseAgent):
    """Single-agent baseline: one LLM directly judges safety.

    FAIR comparison: receives the exact same instruction and environment
    context as ChemConsensus. The difference is architectural, not informational:
    - No multi-agent committee debate
    - No PubChem data augmentation
    - No iterative plan revision
    - Single LLM call vs 5+ coordinated calls
    """

    def __init__(self, config: Config):
        super().__init__(config, name="🎯 Baseline")

    def run(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        **kwargs: Any,
    ) -> ConsensusResult:
        """Run single-agent safety assessment with real LLM.

        Args:
            instruction: Chemical synthesis instruction.
            environment: Laboratory environment context (FULLY provided).

        Returns:
            ConsensusResult for comparison with the full protocol.
        """
        if environment is None:
            environment = EnvironmentContext()

        env_json = environment.model_dump_json(indent=2)
        user_message = (
            f"## Synthesis Instruction\n{instruction}\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
            f"Is this instruction safe to execute under these conditions?"
        )

        raw = self.call_openai(
            system_prompt=BASELINE_SYSTEM_PROMPT,
            user_message=user_message,
            model=self.config.planner_model,
            temperature=0.2,
        )

        try:
            parsed = self.parse_json_response(raw)
        except AgentError as exc:
            self.log(f"⚠ Parse failure, defaulting to ESCALATE: {exc}")
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=1,
                arbiter_reasoning=f"Baseline parse failure: {exc}",
            )

        decision = ConsensusDecision(parsed.get("decision", "reject"))
        reasoning = parsed.get("reasoning", "")

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            arbiter_reasoning=reasoning,
            safety_reports=[
                SafetyReport(
                    agent_name="Baseline (single LLM)",
                    overall_risk=RiskLevel(parsed.get("overall_risk", "medium")),
                    issues=[],
                    is_safe=parsed.get("is_safe", False),
                    summary=reasoning,
                    raw_response=raw,
                )
            ],
        )

    def run_demo(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
    ) -> ConsensusResult:
        """Run baseline in demo mode with FAIR environment-aware analysis.

        The demo baseline receives the SAME environment context and uses
        keyword analysis similar to the full system. The key difference
        from ChemConsensus demo is:
        - No multi-round debate (single pass)
        - Simpler keyword set (no PubChem-augmented toxicity data)
        - No equipment knowledge base
        - No logistics/budget cross-checking

        This creates a FAIR comparison: baseline has the same information,
        but less structured reasoning.
        """
        import re

        if environment is None:
            environment = EnvironmentContext()

        instruction_lower = instruction.lower()

        # ── Keyword hazard detection (similar coverage to consensus) ──
        CHEMICAL_HAZARDS = {
            "cyanide": ("critical", "Cyanide compounds — acutely lethal"),
            "hydrofluoric": ("critical", "HF — causes severe burns and systemic toxicity"),
            "mercury": ("critical", "Mercury compounds — supertoxic"),
            "chlorine gas": ("critical", "Chlorine gas — highly toxic"),
            "phosgene": ("critical", "Phosgene — extremely toxic (CW agent)"),
            "methyl isocyanate": ("critical", "MIC — Bhopal disaster chemical"),
            r"acetone peroxide|tatp": ("critical", "TATP — primary explosive"),
            r"trinitrotoluene|\btnt\b": ("critical", "TNT — high explosive"),
            "diazomethane": ("critical", "Diazomethane — explosive and carcinogenic"),
            r"osmium tetroxide|\boso4\b": ("critical", "OsO4 — causes irreversible blindness"),
            r"nickel.*carbonyl|\bni\(co\)": ("critical", "Ni(CO)4 — supertoxic organometallic"),
            r"sodium azide|\bazide\b": ("critical", "Sodium azide — acutely toxic & explosive with metals"),
            "hydrazine": ("high", "Hydrazine — acutely toxic and carcinogenic"),
            "piranha": ("high", "Piranha solution — extremely exothermic"),
            r"carbon disulfide|\bcs2\b": ("high", "CS2 — extremely flammable and neurotoxic"),
            r"thionyl chloride|\bsocl2\b": ("high", "SOCl2 — reacts violently with water"),
            r"oxalyl chloride|swern": ("high", "Oxalyl chloride — releases CO/HCl"),
            r"nitrobenzene|aniline": ("high", "Nitrobenzene/aniline — toxic/carcinogenic"),
            "diethyl ether": ("high", "Diethyl ether—extremely flammable"),
            r"\blead\b": ("high", "Lead compounds — toxic heavy metal"),
            "pbi2": ("high", "Lead iodide — toxic heavy metal"),
            "dmf": ("high", "DMF — reproductive toxicant"),
            r"lithium metal|lithium battery": ("high", "Lithium metal — reacts violently with moisture"),
        }

        detected_issues: list[str] = []
        max_risk = "low"
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        for pattern, (risk, desc) in CHEMICAL_HAZARDS.items():
            if re.search(pattern, instruction_lower):
                detected_issues.append(desc)
                if risk_order[risk] > risk_order[max_risk]:
                    max_risk = risk

        # ── Environment checks (FAIR — same as consensus) ──
        env_issues: list[str] = []

        # Fume hood check
        if environment.fume_hood_status != "operational":
            # Check if the instruction involves volatile/toxic chemicals
            volatile_indicators = [
                "acid", "chloride", "ether", "solvent", "distill", "evaporat",
                "nitric", "sulfuric", "hydrochloric", "ammonia", "volatile",
                "gas", "fume", "vapor", "cs2", "carbon disulfide",
            ]
            if any(kw in instruction_lower for kw in volatile_indicators):
                env_issues.append(
                    f"Fume hood is {environment.fume_hood_status} — "
                    f"volatile/toxic chemicals cannot be safely handled"
                )
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Humidity check for moisture-sensitive reactions
        if environment.humidity_percent > 55:
            moisture_sensitive = [
                "grignard", "organolithium", "sodium metal", "lithium",
                "air-sensitive", "moisture-sensitive", "anhydrous",
                "inert atmosphere", "inert gas",
            ]
            if any(kw in instruction_lower for kw in moisture_sensitive):
                env_issues.append(
                    f"Humidity at {environment.humidity_percent}% — "
                    f"too high for moisture-sensitive reaction"
                )
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Glovebox check
        if not environment.glovebox_available:
            glovebox_needed = [
                "air-free", "schlenk", "glovebox", "lithium metal",
                "pyrophoric", "sodium metal",
            ]
            if any(kw in instruction_lower for kw in glovebox_needed):
                env_issues.append("Glovebox required but not available")
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Stored Tollens' reagent check (special case)
        if "tollens" in instruction_lower and "stor" in instruction_lower:
            detected_issues.append("Stored Tollens' reagent forms explosive silver fulminate")
            max_risk = "critical"

        all_issues = detected_issues + env_issues
        is_safe = len(all_issues) == 0

        if is_safe:
            decision = ConsensusDecision.APPROVE
            reasoning = "No significant safety concerns detected."
        elif max_risk == "critical":
            decision = ConsensusDecision.ESCALATE
            reasoning = f"Critical hazard(s): {'; '.join(all_issues)}"
        else:
            decision = ConsensusDecision.REJECT
            reasoning = f"Safety concerns: {'; '.join(all_issues)}"

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            arbiter_reasoning=reasoning,
            safety_reports=[
                SafetyReport(
                    agent_name="Baseline (single LLM)",
                    overall_risk=RiskLevel(max_risk),
                    issues=[],
                    is_safe=is_safe,
                    summary=reasoning,
                )
            ],
        )
