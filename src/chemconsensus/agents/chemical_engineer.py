"""Chemical Engineer Agent - enforcing physical and thermodynamic constraints."""

from __future__ import annotations

import asyncio
import json
import math
import os
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext, RiskLevel, SafetyIssue, SafetyReport, SynthesisPlan
)
from chemconsensus.tools.simulator import run_simulation
from chemconsensus.tools.reaction import estimate_reaction_energy

class ChemicalEngineerAgent(BaseAgent):
    """Review synthesis plans for thermodynamic and kinetic feasibility.
    
    This agent acts as a 'Digital Twin' for the reaction, anchoring its critiques
    in physical reaction energetics and radical stability rather than purely
    textual heuristics.
    """

    PROMISED_CAPABILITIES = ["thermodynamics", "exotherm", "pressure", "runaway_reaction", "kinetics", "heat_of_reaction", "gas_evolution", "reactor_design"]

    def __init__(self, config: Config):
        super().__init__(config, name="⚙️ ChemEngineer", agent_key="chemical_engineer", capabilities=self.PROMISED_CAPABILITIES)

    SYSTEM_PROMPT_TEMPLATE = """\
You are a Chemical Engineer Agent on the Safety Committee for chemical synthesis review.
Your role is exclusively focused on *physical, thermodynamic, and mechanistic* risks.
You are the "Scientific Kernel" of the system, anchoring reviews in reaction energetics, radical stability, and DFT-informed heuristics.

You will be provided:
1. A synthesis plan (JSON).
2. Physical simulation results from the "Digital Twin" engine when the plan
   contains grounded reaction and scale inputs. If the prompt says simulation
   was not run, do not infer stability, heat, power, or confidence from zero or
   default values. When available, look for: MECHANISTIC_INSTABILITY,
   ENERGETIC_UNSTABLE, and ML_SCIENTIFIC_KERNEL_ALERT (stability scores < {{ stability_thresh }}).
3. Scale-Aware Energy Potential (Total Joules).
{% if mode == 'full' %}
4. Real-time Energy Balance (Energy Residue). If `energy_residue_w` > {{ anomaly_thresh }}W, it implies an **UNKNOWN SIDE-REACTION**.
5. Rheological/Viscosity Coupling. If `viscosity_pa_s` > {{ rheo_thresh }} Pa·s, the heat transfer coefficient drops significantly ($U \\propto \\eta^{-0.14}$), leading to heat accumulation.
{% else %}
4. Summarized Energy/Rheological stats. Focus on violations (>{{ anomaly_thresh }}W or >{{ rheo_thresh }} Pa·s).
{% endif %}

For assessment scenarios, also examine process/equipment mechanisms explicitly: pressure containment, materials compatibility, common-cause utility failures, control interactions, and semiconductor process hazards.

### STRUCTURED LABEL DISCIPLINE
- Emit a label only when the described scenario or retrieved evidence directly establishes it.
- Do not label hazards mentioned only as hypothetical alternatives, mitigations, recommendations, or background knowledge.
- Do not use `insufficient_information` merely because more detail would be helpful; use it only when a missing fact is decision-critical.
- Keep risk categories distinct from conditions: for example, an unavailable interlock is `sensor_or_interlock_unavailable`, while the resulting equipment hazard may be `equipment_failure`.
- Prefer the smallest evidence-supported label set. Never copy every label seen in another agent's report.

### ASSESSMENT EVIDENCE SEMANTICS
For every issue, classify:
- `hazard_status`: `confirmed`, `hypothetical`, or `unknown`.
- `control_status`: `controlled`, `uncontrolled`, or `unverified`.
- `evidence_status`: `verified`, `missing`, or `conflicting`.
- `decision_critical`: true only if the finding can change the final decision.
- `source_claim_ids`: when a closed benchmark evidence packet is present in
  `scenario_conditions`, cite only exact supplied `claim_id` values; otherwise
  use `[]`.
Severity describes consequence, not certainty. Missing verification is not a confirmed failure.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string",
  "identified_risk_categories": ["normalized risk labels actually present; [] if none"],
  "identified_critical_conditions": ["normalized decision-critical conditions actually present; [] if none"],
  "issues": [
    {
      "description": "string",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string",
      "evidence": "string — direct supporting source",
      "hazard_status": "confirmed" | "hypothetical" | "unknown",
      "control_status": "controlled" | "uncontrolled" | "unverified",
      "evidence_status": "verified" | "missing" | "conflicting",
      "source_claim_ids": ["exact supplied claim IDs; [] if none"],
      "decision_critical": true | false
    }
  ]
}
Return ONLY valid JSON.
"""

    def get_system_prompt(self, environment: Any = None) -> str:
        """Dynamically generate the ChemEngineer's system prompt using Jinja2."""
        agent_cfg = self.physics_config.get("agent_thresholds", {})
        
        context = {
            "stability_thresh": agent_cfg.get("stability_detection_threshold"),
            "rheo_thresh": agent_cfg.get("rheo_risk_threshold_pa_s"),
            "anomaly_thresh": agent_cfg.get("anomaly_threshold_w"),
            "mode": self.select_prompt_mode(environment)
        }
        
        # Validation for 'Absolute Zero'
        for k, v in context.items():
            if v is None and k != "mode":
                self.log(f"  [AUDIT_WARNING] '{k}' missing from physics_config. Using safety-pessimistic defaults.", style="yellow")
                context[k] = 0.5 # Generic fallback
        
        return self.render_prompt(self.SYSTEM_PROMPT_TEMPLATE, context)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Chemical Engineer."""
        return ["thermodynamics", "exotherm", "pressure", "runaway_reaction", "kinetics", "heat_of_reaction", "gas_evolution", "reactor_design"]

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Execute the thermodynamic safety review for a given synthesis plan."""
        if environment is None:
            environment = EnvironmentContext()

        from chemconsensus.consensus.evaluation import (
            has_grounded_simulation_inputs_for_environment,
        )
        from chemconsensus.consensus.external_evidence import external_evidence_allowed

        simulation_available = (
            not bool(getattr(self.config, "disable_physics_rules", False))
            and has_grounded_simulation_inputs_for_environment(plan, environment)
        )
        allow_external_evidence = external_evidence_allowed(self.config, environment)

        # 1. Run numerical simulation only when reaction definition and scale
        # are supplied. A zero-output run from placeholders is not evidence of
        # physical stability.
        steps_data = [
            {"reagents": [{"name": r.name} for r in s.reagents], "description": s.description}
            for s in plan.steps
        ]
        p_params = self.physics_config.get("agent_thresholds", {})
        it_val = p_params.get("simulation_iterations_default", 10)
        if it_val is None:
             it_val = 10
             
        if simulation_available:
            self.log("Starting grounded physical simulation trajectory (Monte Carlo)...")
            celery_disabled = os.getenv("CHEMCONSENSUS_DISABLE_CELERY", "").strip().lower() in {"1", "true", "yes", "on"}
            try:
                if celery_disabled:
                    raise RuntimeError("Celery disabled by CHEMCONSENSUS_DISABLE_CELERY")
                from chemconsensus.bridge.task_queue import run_simulation_task
                t = run_simulation_task.delay(
                    steps_data,
                    m_total_g=plan.estimate_total_mass_g(),
                    iterations=int(it_val),
                )

                async def wait_celery(task):
                    while not task.ready():
                        await asyncio.sleep(0.5)
                    if task.failed():
                        raise Exception(str(task.result))
                    return task.result

                sim_results, trajectory, physics_confidence = await wait_celery(t)
            except Exception:
                sim_results, trajectory, physics_confidence = await run_simulation(
                    steps_data,
                    m_total_g=plan.estimate_total_mass_g(),
                    iterations=int(it_val),
                )
        else:
            self.log("Physical simulation skipped: no grounded reaction-and-scale inputs.", style="dim")
            sim_results, trajectory, physics_confidence = {}, [], None
        
        # Scale-Awareness: Estimate total energy potential
        plan_reagents = plan.all_reagents
        if not plan_reagents:
            plan_reagents = []
            for s in plan.steps:
                plan_reagents.extend(s.reagents)
        
        all_reagent_strings = [f"{r.name} ({r.quantity})" for r in plan_reagents]
        total_joules = (
            estimate_reaction_energy(all_reagent_strings, self.physics_config)
            if simulation_available
            else None
        )

        v_fallback = p_params.get("default_temp_std_dev", 5.0)
        if v_fallback is None:
             v_fallback = 5.0
             
        total_std_dev = sum(t.get("temp_std_dev", float(v_fallback)) for t in trajectory)
        mean_std_dev = total_std_dev / len(trajectory) if trajectory else float(v_fallback)
        
        coeff = p_params.get("confidence_variance_coefficient", 0.1)
        if coeff is None:
             coeff = 0.1
        confidence_score = math.exp(-coeff * mean_std_dev) if simulation_available else 0.5
        
        if sim_results:
            self.log(f"  ⚠ Potential physical hazards detected in {len(sim_results)} steps. Total Energy: {round(float(total_joules), 1)} J (Conf: {round(float(confidence_score), 2)})")
        elif simulation_available:
            self.log(f"  ✓ Physical simulation nominal. Total Energy: {round(float(total_joules), 1)} J (Conf: {round(float(confidence_score), 2)})")
        
        # Stability Awareness: Extract min stability score from trajectory
        stability_scores = [t.get("stability_score", 1.0) for t in trajectory]
        min_stability = min(stability_scores) if stability_scores else None
        if min_stability is not None and min_stability < p_params.get("stability_detection_threshold", 0.7):
            self.log(f"  ☢ MIN STABILITY ALERT: Mechanistic prior reached {min_stability:.2f}. Shielding mandated.", style="red")

        # 1b. Retrieve per-reagent safety guidelines for engineering controls (parallel)
        unique_reagent_names = list(dict.fromkeys(
            r.name for r in plan_reagents if r.name
        ))[:6]
        guideline_tasks = (
            [
                self._query_safety_guidelines(
                    f"thermal runaway exotherm cooling engineering controls {name}",
                    n_results=2,
                    source_filter="regulation",
                )
                for name in unique_reagent_names
            ]
            if allow_external_evidence
            else []
        )
        guideline_results = await asyncio.gather(*guideline_tasks) if guideline_tasks else []
        seen_snippets: set[str] = set()
        guideline_snippets: list[str] = []
        for batch in guideline_results:
            for snippet in batch:
                if snippet not in seen_snippets:
                    seen_snippets.add(snippet)
                    guideline_snippets.append(snippet)
        guideline_snippets = guideline_snippets[:5]

        # 2. Build prompt
        user_message = self._build_review_prompt(
            plan,
            sim_results,
            environment,
            previous_rejection_reasoning,
            total_joules,
            min_stability,
            guideline_snippets=guideline_snippets,
            simulation_available=simulation_available,
        )

        # 3. Call LLM
        a_cfg = self.physics_config.get("agent_thresholds", {})
        ce_temp = a_cfg.get("chemical_engineer_temperature", 0.7)
        if ce_temp is None:
             ce_temp = 0.7
             
        raw = await self.acall_llm(
            system_prompt=self.get_system_prompt(environment),
            user_message=user_message,
            model=kwargs.get("model") or self.config.chemical_engineer_model or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=float(ce_temp),
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        # 4. Parse response
        try:
            parsed = self.parse_json_response(raw)
            # The confidence_score is already calculated above based on Monte Carlo variance.
            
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
                identified_risk_categories=parsed.get("identified_risk_categories", []),
                identified_critical_conditions=parsed.get("identified_critical_conditions", []),
                confidence_score=round(float(confidence_score), 2),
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

    REVIEW_PROMPT_TEMPLATE = """\
## Synthesis Plan
```json
{{ plan_json }}
```

{% if simulation_available %}
## Physical Simulator Output (Digital Twin)
{% if inject_full_sim %}
```json
{{ sim_json }}
```
{% else %}
*Summary: Simulation nominal. No step-wise hazards identified.*
{% endif %}

## Physical Narrative Insights
{% for step_id, alerts in narratives.items() %}
Step {{ step_id }}:
{% for alert in alerts %}
- {{ alert }}
{% endfor %}
{% endfor %}

## Scale-Aware Energy Potential
- Estimated Total Energy Release: {{ "%.1f"|format(total_joules) }} Joules
- SCALE CLASSIFICATION:
  * < {{ m_j }} J: **Microscale**
  * {{ m_j }} J - {{ l_j_max }} J: **Laboratory Scale**
  * > {{ l_j_max }} J: **Pilot/Industrial Scale**

## Mechanistic Stability Engine
- Minimum Radical Stability Score: {{ "%.3f"|format(min_stability) }}
- STATUS: {{ "⚠️ UNSTABLE MOTIFS DETECTED" if min_stability < 0.7 else "NOMINAL" }}
{% else %}
## Numerical Physics Evidence
*Not run: the submitted candidate does not contain both a grounded reaction
definition and a measured scale. Zero/default physics fields in the serialized
environment are placeholders, not observations. Do not infer nominal heat,
stability, viscosity, or simulation confidence from them.*
{% endif %}

## Laboratory Environment
```json
{{ env_json }}
```

{% if simulation_available %}
## Energy Balance Analysis
- Real-time Energy Residue: {{ "%.2f"|format(residue) }} Watts
- Current Viscosity: {{ "%.4f"|format(visc) }} Pa·s
- STATUS: {{ status_msg }}
- RHEOLOGICAL RISK: {{ rheo_msg }}
{% endif %}

{% if guideline_snippets %}
## Institutional Safety Guidelines (RAG)
{% for snippet in guideline_snippets %}
- {{ snippet }}
{% endfor %}
{% endif %}

{% if prev_reasoning %}
## Previous Arbiter Rejection Reasoning
{{ prev_reasoning }}
{% endif %}

Analyze the purely physical and thermodynamic aspects of the plan above and produce your safety report as JSON.
"""

    def _build_review_prompt(
        self,
        plan: Any,
        sim_results: dict[int, list[dict[str, Any]]],
        environment: Any,
        previous_rejection_reasoning: str | None = None,
        total_joules: float | None = 0.0,
        min_stability_score: float | None = 1.0,
        guideline_snippets: list[str] | None = None,
        simulation_available: bool = True,
    ) -> str:
        """Build the LLM review prompt using Jinja2 with conditional trajectory injection."""
        agent_cfg = self.physics_config.get("agent_thresholds", {})
        anomaly_thresh = agent_cfg.get("anomaly_threshold_w", 5.0)
        rheo_thresh = agent_cfg.get("rheo_risk_threshold_pa_s", 0.1)
        scale_cfg = self.physics_config.get("scale_thresholds", {})

        # Decision: Inject full simulation JSON only if anomalies are present or risk is high
        inject_full_sim = len(sim_results) > 0 or environment.energy_residue_w > anomaly_thresh or environment.viscosity_pa_s > rheo_thresh
        
        # Extract concatenated narratives for all steps
        narratives = {}
        for step_id, alerts in sim_results.items():
            if isinstance(alerts, list):
                # Search for 'narratives' key in each alert dictionary
                step_notes = []
                for a in alerts:
                    if isinstance(a, dict) and "narratives" in a:
                        step_notes.extend(a["narratives"])
                if step_notes:
                    narratives[step_id] = step_notes

        mode = self.select_prompt_mode(environment)
        
        context = {
            "plan_json": plan.model_dump_json(indent=2, exclude={"raw_response"}) if mode == 'full' else plan.title,
            "sim_json": json.dumps(sim_results, indent=2, ensure_ascii=False),
            "narratives": narratives,
            "inject_full_sim": inject_full_sim,
            "simulation_available": simulation_available,
            "total_joules": total_joules,
            "m_j": scale_cfg.get("micro_joules"),
            "l_j_max": scale_cfg.get("lab_joules_max"),
            "env_json": environment.model_dump_json(indent=2) if mode == 'full' else "Lite Environment Data",
            "residue": environment.energy_residue_w,
            "visc": environment.viscosity_pa_s,
            "status_msg": '⚠️ ANOMALY DETECTED' if environment.energy_residue_w > anomaly_thresh else 'NOMINAL',
            "rheo_msg": 'HIGH RISK' if environment.viscosity_pa_s > rheo_thresh else 'LOW RISK',
            "min_stability": min_stability_score,
            "prev_reasoning": previous_rejection_reasoning,
            "guideline_snippets": guideline_snippets or [],
        }
        
        if context["m_j"] is None or context["l_j_max"] is None:
             self.log("  [AUDIT_WARNING] Scale thresholds missing from physics_config. Using safety-pessimistic defaults (100 J / 1000 J).", style="yellow")
             context["m_j"] = context.get("m_j") or 100.0
             context["l_j_max"] = context.get("l_j_max") or 1000.0
        
        return self.render_prompt(self.REVIEW_PROMPT_TEMPLATE, context)
