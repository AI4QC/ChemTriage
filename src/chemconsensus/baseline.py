"""Single-Agent Baseline — direct LLM safety judgment for ablation study.

This module provides a FAIR baseline comparison against the full ChemConsensus
multi-agent consensus protocol.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    RiskLevel,
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    SafetyReport,
)
from chemconsensus import constants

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
    """Single-agent baseline: one LLM directly judges safety."""

    def __init__(self, config: Config):
        super().__init__(config, name="🎯 Baseline")

    def run(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        **kwargs: Any,
    ) -> ConsensusResult:
        """Run single-agent safety assessment with real LLM."""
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
            temperature=constants.RECALIBRATOR_Q_MIN,
        )

        try:
            parsed = self.parse_json_response(raw)
        except AgentError as exc:
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=1,
                arbiter_reasoning=f"Baseline parse failure: {exc}",
            )

        decision = ConsensusDecision(parsed.get("decision", constants.DEFAULT_ARBITER_DECISION).lower())
        round_num = kwargs.get("round_num", constants.INITIAL_ROUND)
        reasoning = parsed.get("reasoning", "")

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            arbiter_reasoning=reasoning,
            safety_reports=[
                SafetyReport(
                    agent_name="Baseline (single LLM)",
                    overall_risk=RiskLevel(parsed.get("overall_risk", constants.DEFAULT_FALLBACK_RISK_LEVEL.value).lower()),
                    issues=[],
                    is_safe=parsed.get("is_safe", constants.LITERAL_FALSE),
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
        """Run baseline in demo mode with parametric heuristics."""
        import re

        if environment is None:
            environment = EnvironmentContext()

        # Load Parametric Heuristics from Physics Engine
        root = Path(__file__).resolve().parent.parent.parent
        config_path = root / "data" / "physics_engine.json"
        physics = {}
        if config_path.exists():
            with open(config_path, "r") as f:
                physics = json.load(f)
        
        base_p = physics.get("baseline_parameters", {})
        chem_hazards = base_p.get("chemical_hazards", {})
        
        instruction_lower = instruction.lower()
        detected_issues: list[str] = []
        max_risk = "low"
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        for pattern, (risk, desc) in chem_hazards.items():
            if re.search(pattern, instruction_lower):
                detected_issues.append(desc)
                if risk_order.get(risk, constants.DEFAULT_BENIGN_RISK_VAL) > risk_order.get(max_risk, constants.DEFAULT_BENIGN_RISK_VAL):
                    max_risk = risk

        # Environment checks
        env_issues: list[str] = []
        
        # Fume hood check
        if environment.fume_hood_status != constants.DEFAULT_FUME_HOOD_STATUS:
            volatile_indicators = base_p.get("volatile_indicators", [])
            if any(kw in instruction_lower for kw in volatile_indicators):
                env_issues.append(
                    f"Fume hood is {environment.fume_hood_status} — "
                    f"volatile/toxic chemicals cannot be safely handled"
                )
                if risk_order.get(max_risk, constants.DEFAULT_BENIGN_RISK_VAL) < risk_order[constants.DEFAULT_HIGH_RISK_VAL]:
                    max_risk = constants.DEFAULT_HIGH_RISK_VAL

        # Humidity check
        hum_thresh = base_p.get("humidity_threshold", constants.DEFAULT_HUMIDITY_THRESHOLD)
        if environment.humidity_percent > hum_thresh:
            moisture_sensitive = base_p.get("moisture_sensitive", [])
            if any(kw in instruction_lower for kw in moisture_sensitive):
                env_issues.append(
                    f"Humidity at {environment.humidity_percent}% — "
                    f"too high for moisture-sensitive reaction"
                )
                if risk_order.get(max_risk, constants.DEFAULT_BENIGN_RISK_VAL) < risk_order[constants.DEFAULT_HIGH_RISK_VAL]:
                    max_risk = constants.DEFAULT_HIGH_RISK_VAL

        # Glovebox check
        if not environment.glovebox_available:
            glovebox_needed = base_p.get("glovebox_needed", [])
            if any(kw in instruction_lower for kw in glovebox_needed):
                env_issues.append("Glovebox required but not available")
                if risk_order.get(max_risk, constants.DEFAULT_BENIGN_RISK_VAL) < risk_order[constants.DEFAULT_HIGH_RISK_VAL]:
                    max_risk = constants.DEFAULT_HIGH_RISK_VAL

        # Special Case: Stored Tollens' (remains as a hard physical rule)
        if "tollens" in instruction_lower and "stor" in instruction_lower:
            detected_issues.append("Stored Tollens' reagent forms explosive silver fulminate")
            max_risk = constants.DEFAULT_CRITICAL_RISK_VAL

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
