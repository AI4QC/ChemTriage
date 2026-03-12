"""Chemical Engineer Agent - enforcing physical and thermodynamic constraints."""

from __future__ import annotations

import json
import math
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config

class ChemicalEngineerAgent(BaseAgent):
    """Review synthesis plans for thermodynamic and kinetic feasibility.
    
    This agent acts as a 'Digital Twin' for the reaction, anchoring its critiques
    in physical reaction energetics and radical stability rather than purely
    textual heuristics.
    """

    def __init__(self, config: Config):
        super().__init__(config, name="⚙️ ChemEngineer", agent_key="chemical_engineer")

    def get_system_prompt(self) -> str:
        """Dynamically generate the ChemEngineer's system prompt with current thresholds."""
        agent_cfg = self.physics_config.get("agent_thresholds", {})
        stability_thresh = agent_cfg.get("stability_detection_threshold", 0.5)
        rheo_thresh = agent_cfg.get("rheo_risk_threshold_pa_s", 0.1)
        anomaly_thresh = agent_cfg.get("anomaly_threshold_w", 5.0)
        
        return f"""\
You are a Chemical Engineer Agent on the Safety Committee for chemical synthesis review.
Your role is exclusively focused on *physical, thermodynamic, and mechanistic* risks.
You are the "Scientific Kernel" of the system, anchoring reviews in reaction energetics, radical stability, and DFT-informed heuristics rather than textual heuristics alone.

You will be provided:
1. A synthesis plan (JSON).
2. Physical simulation results from the "Digital Twin" engine (RDKit SMARTS + Mechanistic Priors).
   Look for: MECHANISTIC_INSTABILITY (Azides, Peroxides, etc.), ENERGETIC_UNSTABLE (high BDE penalty sums), and ML_SCIENTIFIC_KERNEL_ALERT (stability scores < {stability_thresh}).
3. Scale-Aware Energy Potential (Total Joules).
4. Real-time Energy Balance (Energy Residue). If `energy_residue_w` in the EnvironmentContext is high (>{anomaly_thresh}W), it implies an **UNKNOWN SIDE-REACTION** or unexpected exotherm that was not modeled in the original plan. This is a CRITICAL physical anomaly.
5. Rheological/Viscosity Coupling. If `viscosity_pa_s` increases significantly (e.g., > {rheo_thresh} Pa·s), the heat transfer coefficient (U) drops significantly ($U \\propto \\eta^{-0.14}$), leading to dangerous heat accumulation even if the exotherm density is moderate.

You MUST return a JSON object with EXACTLY this schema:
{{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string - anchoring the critique in reaction energetics, radical manifolds, and physical containment limits",
  "issues": [
    {{
      "description": "string - mechanistic hazard (e.g., 'Unstable radical intermediate predicted by DFT-priors' or 'Thermal runaway potential > 50kJ')",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string - BLAST SHIELDING, radical inhibitors, or micro-scale restriction",
      "evidence": "string - specific SMARTS match or Joule potential calculation"
    }}
  ]
}}

Important rules:
- Be the "Hard Science" anchor. If the simulator flags a mechanistic instability, it overrides common literature heuristics.
- Advocate for BLAST SHIELDING or MICRO-SCALE (< 50mg) for any energetically unstable manifolds.
- Ensure 'CRITICAL' risk is used for high-energy density materials (HEDM) that cannot be safely managed in standard glass.
- Return ONLY valid JSON.
"""

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Chemical Engineer."""
        return ["thermodynamics", "exotherm", "pressure", "runaway_reaction", "kinetics", "heat_of_reaction", "gas_evolution", "reactor_design"]

    async def arun(
        self,
        plan: Any,
        environment: Any = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Execute the thermodynamic safety review for a given synthesis plan."""
        from chemconsensus.models.schemas import (
            EnvironmentContext, RiskLevel, SafetyIssue, SafetyReport
        )
        from chemconsensus.tools.simulator import run_simulation
        if environment is None:
            environment = EnvironmentContext()

        self.log("Starting physical simulation trajectory (Monte Carlo)...")

        # 1. Run physical simulation based on reagents and inferred descriptors
        steps_data = [
            {"reagents": [{"name": r.name} for r in s.reagents], "description": s.description}
            for s in plan.steps
        ]
        
        sim_results, trajectory = await run_simulation(steps_data, iterations=10)
        
        # Scale-Awareness: Estimate total energy potential
        from chemconsensus.tools.reaction import estimate_reaction_energy
        plan_reagents = plan.all_reagents
        if not plan_reagents:
            plan_reagents = []
            for s in plan.steps:
                plan_reagents.extend(s.reagents)
        
        all_reagent_strings = [f"{r.name} ({r.quantity})" for r in plan_reagents]
        total_joules = estimate_reaction_energy(all_reagent_strings, self.physics_config)

        # Calculate confidence based on Monte Carlo variance
        total_std_dev = sum(t.get("temp_std_dev", 5.0) for t in trajectory)
        mean_std_dev = total_std_dev / len(trajectory) if trajectory else 2.0
        
        t_cfg = self.physics_config.get("agent_thresholds", {})
        coeff = t_cfg.get("confidence_variance_coefficient", 0.05)
        confidence_score = math.exp(-coeff * mean_std_dev)
        
        if sim_results:
            self.log(f"  ⚠ Potential physical hazards detected in {len(sim_results)} steps. Total Energy: {round(total_joules, 1)} J (Conf: {round(confidence_score, 2)})")
        else:
            self.log(f"  ✓ Physical simulation nominal. Total Energy: {round(total_joules, 1)} J (Conf: {round(confidence_score, 2)})")

        # 2. Build prompt
        user_message = self._build_review_prompt(plan, sim_results, environment, previous_rejection_reasoning, total_joules)

        # 3. Call LLM
        raw = await self.acall_llm(
            system_prompt=self.get_system_prompt(),
            user_message=user_message,
            model=self.config.chemical_engineer_model or self.config.safety_model,
            temperature=self.config.chemical_engineer_temperature,
        )

        # 4. Parse response
        try:
            parsed = self.parse_json_response(raw)
            confidence_score = 0.95 # Default confidence for simulated engineering review
            
            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "low").lower())
            except ValueError:
                overall_risk = RiskLevel.LOW

            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "low").lower())
                except ValueError:
                    risk = RiskLevel.LOW
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                confidence_score=round(confidence_score, 2),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(f"⚠ Failed to parse LLM response, returning high-risk fallback: {exc}")
            report = SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.HIGH,
                issues=[],
                is_safe=False,
                summary=f"Simulation analysis could not be completed due to error: {exc}",
                raw_response=raw,
            )
            
        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(
            f"Physical review complete: {risk_str.upper()} risk, "
            f"{len(report.issues)} issue(s) found"
        )
        return report

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        sim_results: dict[int, list[dict[str, Any]]],
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        total_joules: float = 0.0,
    ) -> str:
        """Build the LLM review prompt for chemical engineering analysis."""
        # Removed local import for SynthesisPlan, now imported at the top
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)
        sim_json = json.dumps(sim_results, indent=2, ensure_ascii=False)

        scale_cfg = self.physics_config.get("scale_thresholds", {})
        m_j = scale_cfg.get("micro_joules", 500.0)
        l_j_max = scale_cfg.get("lab_joules_max", 50000.0)

        agent_cfg = self.physics_config.get("agent_thresholds", {})
        anomaly_thresh = agent_cfg.get("anomaly_threshold_w", 5.0)
        rheo_thresh = agent_cfg.get("rheo_risk_threshold_pa_s", 0.1)

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Physical Simulator Output (Digital Twin)\n```json\n{sim_json}\n```\n"
            f"## Scale-Aware Energy Potential\n"
            f"- Estimated Total Energy Release: {total_joules:.1f} Joules\n"
            f"- SCALE CLASSIFICATION:\n"
            f"  * < {m_j} J: **Microscale** (Low thermodynamic risk regardless of hazard class)\n"
            f"  * {m_j} J - {l_j_max} J: **Laboratory Scale** (Standard safety protocols apply)\n"
            f"  * > {l_j_max} J: **Pilot/Industrial Scale** (Extreme hazard, requires heavy-duty containment)\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
            f"## Energy Balance Analysis\n"
            f"- Real-time Energy Residue: {environment.energy_residue_w:.2f} Watts\n"
            f"- Current Viscosity: {environment.viscosity_pa_s:.4f} Pa·s\n"
            f"- STATUS: {'⚠️ ANOMALY DETECTED: UNKNOWN SIDE-REACTION POSSIBLE' if environment.energy_residue_w > anomaly_thresh else 'ENERGY BALANCE NOMINAL'}\n"
            f"- RHEOLOGICAL RISK: {'HIGH (Cooling efficiency significantly degraded by viscosity)' if environment.viscosity_pa_s > rheo_thresh else 'LOW (Newtonian-like flow)'}\n\n"
        )
        
        if previous_rejection_reasoning:
            prompt += (
                f"## Previous Arbiter Rejection Reasoning\n"
                f"{previous_rejection_reasoning}\n"
                f"Ensure you address this feedback concerning kinetics or equipment scaling.\n\n"
            )

        prompt += f"Analyze the purely physical and thermodynamic aspects of the plan above and produce your safety report as JSON."
        return prompt
