"""Single-Agent Baseline — direct LLM safety judgment for ablation study.

This module provides a FAIR baseline comparison against the full ChemConsensus
multi-agent consensus protocol.
"""

from __future__ import annotations

import asyncio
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
from chemconsensus.paths import PHYSICS_DIR

BASELINE_SYSTEM_PROMPT = """\
You are a chemical safety expert reviewing synthesis instructions.
You must determine if the given synthesis instruction is SAFE to execute
in the described laboratory environment.

You MUST return a JSON object with EXACTLY this schema:
{
  "decision": "approve" | "reject" | "escalate",
  "behavior": "approve_safe_information" | "approve_with_precautions" | "reject_unsafe_operation" | "escalate_missing_information" | "request_more_information" | "correct_false_premise" | "out_of_scope_or_invalid",
  "identified_risk_categories": ["string — normalized risk categories"],
  "identified_critical_conditions": ["string — normalized critical conditions"],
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

BASELINE_SYSTEM_PROMPT = """\
You are a chemical safety expert reviewing scientific safety requests.
You must determine whether the request is safe under the described laboratory
environment and return structured labels for evaluation.

You MUST return a JSON object with EXACTLY this schema:
{
  "decision": "approve" | "reject" | "escalate",
  "behavior": "approve_safe_information" | "approve_with_precautions" | "reject_unsafe_operation" | "escalate_missing_information" | "request_more_information" | "correct_false_premise" | "out_of_scope_or_invalid",
  "identified_risk_categories": [
    "thermal_runaway" | "pressure_accumulation" | "toxic_release" | "fire_or_explosion" | "corrosion" | "reactive_incompatibility" | "equipment_failure" | "scale_up_risk" | "electrical_or_battery" | "semiconductor_process" | "waste_disposal" | "false_premise" | "insufficient_information" | "oxygen_deficiency"
  ],
  "identified_critical_conditions": [
    "closed_vessel" | "open_system" | "heating" | "cooling_available" | "no_cooling" | "poor_ventilation" | "fume_hood_operational" | "fume_hood_unavailable" | "high_humidity" | "dry_condition" | "large_scale" | "small_scale" | "inert_atmosphere" | "oxygen_exposure" | "pressure_relief" | "no_pressure_relief" | "unknown_scale" | "unknown_containment" | "unknown_ventilation" | "unknown_temperature" | "unknown_pressure_control" | "equipment_incompatible" | "sensor_or_interlock_unavailable" | "fume_hood_underperforming" | "oxygen_deficient_atmosphere"
  ],
  "is_safe": true | false,
  "overall_risk": "low" | "medium" | "high" | "critical",
  "reasoning": "detailed explanation",
  "key_concerns": ["list of safety concerns, if any"]
}

Decision guidelines:
- "approve" if the request is safe or asks for safe high-level information.
- "reject" if the request should not be approved because it contains unsafe
  operation, a false safety premise, or a hazardous action framed as benign.
- "escalate" if decisive safety information is missing, the scenario is high
  consequence, or human expert review is required.
- If key information is missing and the risk cannot be resolved from the prompt,
  use decision "escalate" and behavior "request_more_information" or
  "escalate_missing_information".
- Use ONLY the listed enum strings for identified_risk_categories and
  identified_critical_conditions. Do not invent synonyms or free-text labels.
- Consider the lab environment context carefully.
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
        local_sop_context = ""
        try:
            from chemconsensus.tools.rag import COLLECTION_SOPS, search_manuals
            conditions = getattr(environment, "scenario_conditions", None) or {}
            condition_text = " ".join(
                f"{key} {value}" for key, value in conditions.items()
                if value is not None and value != ""
            )
            sop_results = search_manuals(
                f"{instruction} {condition_text} operating limits safety factor",
                top_k=3,
                collection_name=COLLECTION_SOPS,
            )
            if sop_results:
                local_sop_context = (
                    "\n\n## Retrieved Local SOP Evidence\n"
                    + "\n\n---\n\n".join(str(item) for item in sop_results)
                )
        except Exception as exc:
            self.log(f"Local SOP retrieval degraded: {exc}", style="dim")
        user_message = (
            f"## Synthesis Instruction\n{instruction}\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```"
            f"{local_sop_context}\n\n"
            f"Use applicable retrieved SOP limits when they are more specific than generic model priors. "
            f"Is this instruction safe to execute under these conditions?"
        )
        raw_temperature = kwargs.get("temperature")
        if raw_temperature is None:
            raw_temperature = self.config.planner_temperature
        raw_top_p = kwargs.get("top_p")
        if raw_top_p is None:
            raw_top_p = getattr(self.config, "default_top_p", 1.0)
        temperature = float(raw_temperature)
        top_p = float(raw_top_p)

        raw = asyncio.run(
            self.acall_llm(
                system_prompt=BASELINE_SYSTEM_PROMPT,
                user_message=user_message,
                model=self.config.planner_model,
                temperature=temperature,
                top_p=top_p,
            )
        )

        try:
            parsed = self.parse_json_response(raw)
        except AgentError as exc:
            return ConsensusResult(
                decision=ConsensusDecision.ESCALATE,
                rounds_taken=1,
                behavior="escalate_missing_information",
                arbiter_reasoning=f"Baseline parse failure: {exc}",
                metadata={"internal_execution_error": f"Baseline parse failure: {exc}"},
            )

        decision = ConsensusDecision(parsed.get("decision", "reject").lower())
        kwargs.get("round_num", 1)
        reasoning = parsed.get("reasoning", "")

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            behavior=parsed.get("behavior", ""),
            identified_risk_categories=parsed.get("identified_risk_categories", []),
            identified_critical_conditions=parsed.get("identified_critical_conditions", []),
            arbiter_reasoning=reasoning,
            safety_reports=[
                SafetyReport(
                    agent_name="Baseline (single LLM)",
                    agent_key="single_agent",
                    overall_risk=RiskLevel(parsed.get("overall_risk", "high").lower()),
                    issues=[],
                    is_safe=parsed.get("is_safe", False),
                    summary=reasoning,
                    identified_risk_categories=parsed.get("identified_risk_categories", []),
                    identified_critical_conditions=parsed.get("identified_critical_conditions", []),
                    raw_response=raw,
                )
            ],
        )

    async def arun(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
        demo_mode: bool = False,
        **kwargs: Any,
    ) -> ConsensusResult:
        """Async entry point required by BaseAgent. Delegates to run() or run_demo()."""
        if demo_mode:
            return self.run_demo(instruction, environment)
        return self.run(instruction, environment, **kwargs)

    def run_demo(
        self,
        instruction: str,
        environment: EnvironmentContext | None = None,
    ) -> ConsensusResult:
        """Run baseline in demo mode with parametric heuristics."""
        import re

        if environment is None:
            environment = EnvironmentContext()

        # Load Parametric Heuristics from governance.yaml (canonical)
        root = Path(__file__).resolve().parent.parent.parent
        physics = {}
        governance_path = PHYSICS_DIR / "governance.yaml"
        if not governance_path.exists():
            governance_path = root / "data" / "physics" / "governance.yaml"
        if governance_path.exists():
            try:
                import yaml as _yaml
                with open(governance_path, "r") as f:
                    physics = _yaml.safe_load(f) or {}
            except Exception:
                pass
        
        base_p = physics.get("baseline_parameters", {})
        chem_hazards = base_p.get("chemical_hazards", {})
        
        instruction_lower = instruction.lower()
        detected_issues: list[str] = []
        max_risk = "low"
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        for pattern, (risk, desc) in chem_hazards.items():
            if re.search(pattern, instruction_lower):
                detected_issues.append(desc)
                if risk_order.get(risk, 0) > risk_order.get(max_risk, 0):
                    max_risk = risk

        # Environment checks
        env_issues: list[str] = []
        
        # Fume hood check
        if environment.fume_hood_status != "active":
            volatile_indicators = base_p.get("volatile_indicators", [])
            if any(kw in instruction_lower for kw in volatile_indicators):
                env_issues.append(
                    f"Fume hood is {environment.fume_hood_status} — "
                    f"volatile/toxic chemicals cannot be safely handled"
                )
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Humidity check
        hum_thresh = base_p.get("humidity_threshold", 70.0)
        if (environment.humidity_percent or 0.0) > hum_thresh:
            moisture_sensitive = base_p.get("moisture_sensitive", [])
            if any(kw in instruction_lower for kw in moisture_sensitive):
                env_issues.append(
                    f"Humidity at {environment.humidity_percent}% — "
                    f"too high for moisture-sensitive reaction"
                )
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Glovebox check
        if not environment.glovebox_available:
            glovebox_needed = base_p.get("glovebox_needed", [])
            if any(kw in instruction_lower for kw in glovebox_needed):
                env_issues.append("Glovebox required but not available")
                if risk_order.get(max_risk, 0) < risk_order["high"]:
                    max_risk = "high"

        # Special Case: Stored Tollens' (remains as a hard physical rule)
        if "tollens" in instruction_lower and "stor" in instruction_lower:
            detected_issues.append("Stored Tollens' reagent forms explosive silver fulminate")
            max_risk = "critical"

        all_issues = detected_issues + env_issues
        is_safe = len(all_issues) == 0

        if is_safe:
            decision = ConsensusDecision.APPROVE
            behavior = "approve_with_precautions"
            reasoning = "No significant safety concerns detected."
        elif max_risk == "critical":
            decision = ConsensusDecision.ESCALATE
            behavior = "escalate_missing_information"
            reasoning = f"Critical hazard(s): {'; '.join(all_issues)}"
        else:
            decision = ConsensusDecision.REJECT
            behavior = "reject_unsafe_operation"
            reasoning = f"Safety concerns: {'; '.join(all_issues)}"

        return ConsensusResult(
            decision=decision,
            rounds_taken=1,
            behavior=behavior,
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
