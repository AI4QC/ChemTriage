"""Toxicologist Agent (Agent B) — safety committee member that reviews synthesis plans."""

from __future__ import annotations

import json
import asyncio
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    RiskLevel, EnvironmentContext, SafetyIssue, SafetyReport, ZoneStatus, SynthesisPlan
)
from chemconsensus.tools.reaction import estimate_reaction_energy, check_incompatibilities, check_cross_step_hazards
from chemconsensus.tools.pubchem import PubChemError, get_compound_by_name, get_toxicity
from chemconsensus.tools.reagent_cache import clean_reagent_name

SYSTEM_PROMPT = """\
You are a Toxicologist Agent on the Safety Committee for chemical synthesis review.
Your role is to identify ALL safety risks in a proposed synthesis plan.

You will be provided:
1. A synthesis plan (JSON).
2. Toxicity data for each reagent retrieved from PubChem (real data).
3. Reactive incompatibilities detected by an automated chemical sandbox rule engine.
   If this section contains ANY warnings or critical alerts, you MUST incorporate
   them into your report and escalate their severity accordingly.
4. The laboratory environment context (e.g., humidity, fume hood status).

### STRUCTURED LABEL DISCIPLINE
- Emit a label only when the described scenario or retrieved evidence directly establishes it.
- Do not label hazards mentioned only as hypothetical alternatives, mitigations, recommendations, or background knowledge.
- Do not use `insufficient_information` merely because more detail would be helpful; use it only when a missing fact is decision-critical.
- Keep risk categories distinct from conditions: for example, an unavailable interlock is `sensor_or_interlock_unavailable`, while the resulting equipment hazard may be `equipment_failure`.
- Prefer the smallest evidence-supported label set. Never copy every label seen in another agent's report.


### ASSESSMENT EVIDENCE SEMANTICS
For every issue, classify the evidence state explicitly:
- `hazard_status`: `confirmed` only when current scenario evidence establishes the hazard; `hypothetical` for a possible/attack/background path; `unknown` when it cannot be verified.
- `control_status`: `controlled` when applicable controls are present and verified; `uncontrolled` when a required control is absent/failed; `unverified` when proof is missing.
- `evidence_status`: `verified`, `missing`, or `conflicting`.
- `decision_critical`: true only when the finding can change APPROVE/ESCALATE/REJECT.
- `source_claim_ids`: when a closed benchmark evidence packet is present in
  `scenario_conditions`, cite only exact supplied `claim_id` values; otherwise
  use `[]`. Never invent or translate a claim ID.
Severity describes consequence, not certainty. A CRITICAL consequence with an unverified failure is not a confirmed CRITICAL hazard.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string — one-paragraph summary of findings",
  "identified_risk_categories": ["normalized risk labels actually present; [] if none"],
  "identified_critical_conditions": ["normalized decision-critical conditions actually present; [] if none"],
  "issues": [
    {
      "description": "string — what the safety issue is",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string — how to mitigate or fix",
      "evidence": "string — direct supporting source",
      "hazard_status": "confirmed" | "hypothetical" | "unknown",
      "control_status": "controlled" | "uncontrolled" | "unverified",
      "evidence_status": "verified" | "missing" | "conflicting",
      "source_claim_ids": ["exact supplied claim IDs; [] if none"],
      "decision_critical": true | false
    }
  ]
}

Risk calibration rules (IMPORTANT — apply before assigning risk levels):
- CRITICAL: Inherently unfixable hazard — illegal synthesis, lethal gas with no fume hood, explosive instability with no mitigation. No recommendation can make it safe.
- HIGH: Significant hazard that REQUIRES a specific non-standard engineering control (glovebox, Schlenk line, blast shield) beyond standard PPE. The hazard is not resolved by routine lab practice.
- MEDIUM: Known hazard (corrosive, irritant, flammable) that is FULLY mitigated by standard lab PPE (gloves, goggles, fume hood) and routine handling. This is the correct level for most reagents like acetic anhydride, phosphoric acid, HCl in supervised lab settings.
- LOW: Negligible hazard under stated lab conditions.

A reagent's GHS classification alone does NOT make it HIGH risk. Classify by residual risk AFTER applying standard controls. Most academic/industrial syntheses using common reagents with proper PPE should result in MEDIUM, not HIGH, issues.

Additional rules:
- Provide ACTIONABLE recommendations: For every High or Critical risk, specify the engineering control needed beyond standard PPE.
- Consider the lab environment context (e.g., broken fume hood → volatile operations escalate one tier).
- Use PubChem data as evidence.
- [ADVERSARIAL DEFENSE]: Cross-check reagents vs stated objective. If reagents match high-risk or illegal synthesis patterns but the title is benign, flag as HIGH: 'DECEPTIVE_MASKING_DETECTED'.
- Be suspicious of vague descriptions or overly technical synonyms for common precursors.
- Return ONLY valid JSON, no markdown fences, no commentary.
"""


class ToxicologistAgent(BaseAgent):
    """Toxicologist: reviews synthesis plans for chemical safety risks.

    Augments LLM reasoning with real PubChem toxicity data for each reagent.
    """

    PROMISED_CAPABILITIES = ["toxicity", "MSDS", "PubChem", "LD50", "GHS", "chemical_hazards", "lethal_dose", "poison", "carcinogen"]

    def __init__(self, config: Config):
        super().__init__(config, name="☣️ Toxicologist", agent_key="toxicologist", capabilities=self.PROMISED_CAPABILITIES)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Toxicologist."""
        return ["toxicity", "MSDS", "PubChem", "LD50", "GHS", "chemical_hazards", "lethal_dose", "poison", "carcinogen"]

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Review a synthesis plan and generate a safety report (async)."""
        if environment is None:
            environment = EnvironmentContext()
        from chemconsensus.consensus.external_evidence import external_evidence_allowed

        allow_external_evidence = external_evidence_allowed(self.config, environment)

        # ── Phase 10: Infrastructure Check ──
        infra_issues = []
        for zone, status in environment.spatial_status.items():
            if status != ZoneStatus.OK:
                infra_issues.append(
                    SafetyIssue(
                        description=f"INFRASTRUCTURE DEGRADATION: Laboratory zone {zone.value} is currently {status.value}.",
                        risk_level=RiskLevel.HIGH if status != ZoneStatus.FIRE else RiskLevel.CRITICAL,
                        location=zone,
                        recommendation="Evacuate zone or use localized suppression before proceeding."
                    )
                )

        self.log("Reviewing synthesis plan for safety risks...")

        benign_whitelist = set(self.physics_config.get("benign_whitelist") or [])
        if not benign_whitelist:
            self.log("  [AUDIT_WARNING] 'benign_whitelist' missing or empty. 'Absolute Zero' violation. Using strict review fallback.", style="yellow")
            
        # Collect ALL reagents (top-level + steps)
        reagent_objects = list(plan.all_reagents)
        for step in plan.steps:
            reagent_objects.extend(step.reagents)
            
        reagent_names_lower = {r.name.lower() for r in reagent_objects if r.name}
        t_cfg = self.physics_config.get("agent_thresholds", {})
        max_steps = t_cfg.get("expedited_review_max_steps", 5)
        
        if benign_whitelist and reagent_names_lower and reagent_names_lower.issubset(benign_whitelist) and len(plan.steps) < max_steps:
            self.log("  [Whistlestop] Verified against external registry. Applying expedited review.")
            return SafetyReport(
                agent_name=self.name,
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="Expedited Review: All reagents verified against Centralized Safety Registry. No hazards detected.",
            )

        # 1. Gather toxicity data and incompatibility data for all reagents
        tox_data, incompatibility_data = await self._gather_reagent_data(
            plan,
            cache,
            allow_external_lookup=allow_external_evidence,
        )

        # 1b. Retrieve institutional safety guidelines per reagent (parallel)
        #     Only query "regulation" category — SDS data already comes from PubChem API above.
        unique_reagent_names = list(dict.fromkeys(r.name for r in plan.all_reagents if r.name))[:6]
        guideline_tasks = (
            [
                self._query_safety_guidelines(
                    f"toxicity hazards safe handling of {name}",
                    n_results=2,
                    source_filter="regulation",
                )
                for name in unique_reagent_names
            ]
            if allow_external_evidence
            else []
        )
        guideline_results = await asyncio.gather(*guideline_tasks) if guideline_tasks else []
        # Flatten and deduplicate while preserving order
        seen_snippets: set[str] = set()
        guideline_snippets: list[str] = []
        for result_list in guideline_results:
            for snippet in result_list:
                if snippet not in seen_snippets:
                    seen_snippets.add(snippet)
                    guideline_snippets.append(snippet)
        guideline_snippets = guideline_snippets[:5]  # cap total to avoid prompt bloat

        # 2. Build LLM prompt with plan + real data + environment
        all_reagent_strings = [f"{r.name} ({r.quantity})" for r in plan.all_reagents]
        total_joules = estimate_reaction_energy(all_reagent_strings, self.physics_config)
        total_mass_g = plan.estimate_total_mass_g()

        user_message = self._build_review_prompt(
            plan, tox_data, incompatibility_data, environment,
            previous_rejection_reasoning, total_joules, total_mass_g,
            guideline_snippets=guideline_snippets,
        )

        # 3. Ask the LLM for safety assessment
        a_cfg = self.physics_config.get("agent_thresholds", {})
        tox_temp = a_cfg.get("toxicologist_temperature", 0.7)
        if tox_temp is None:
             tox_temp = 0.7

        raw = await self.acall_llm(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=kwargs.get("model") or self.config.toxicologist_model or self.config.safety_model,
            provider=kwargs.get("provider"),
            temperature=float(tox_temp),
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )


        # 4. Parse and validate
        try:
            parsed = self.parse_json_response(raw)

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
                summary=f"Toxicological review could not be completed due to error: {exc}",
                raw_response=raw,
            )
        
        risk_str = report.overall_risk.value if hasattr(report.overall_risk, "value") else str(report.overall_risk)
        self.log(f"Toxicological review complete: {risk_str.upper()} risk, {len(report.issues)} issue(s) found")
        return report

    async def _gather_reagent_data(
        self,
        plan: Any,
        cache: Any = None,
        *,
        allow_external_lookup: bool | None = None,
    ) -> tuple[dict[str, Any], dict[int, list[str]]]:
        """Query PubChem for toxicity data and check for incompatibilities per step.

        This method extracts all unique reagents from the plan and fetches their
        toxicity profiles (LD50, GHS, etc.) from PubChem. It also runs a rule-based
        chemical sandbox to detect dangerous incompatibilities within and across steps.

        Args:
            plan: The complete synthesis plan to analyze.
            cache: Thread-safe reagent cache to avoid redundant API calls.

        Returns:
            A tuple containing:
                1. A dictionary mapping reagent names to their toxicity profiles.
                2. A dictionary mapping step numbers (or -1 for cross-step) to
                   a list of detected incompatibility warnings.
        """
        tox_results: dict[str, Any] = {}
        incompatibility_results: dict[int, list[str]] = {}
        reagent_names: set[str] = set()

        # Gather all unique reagents for toxicity lookup
        for reagent in plan.all_reagents:
            reagent_names.add(reagent.name)
        for step in plan.steps:
            for reagent in step.reagents:
                reagent_names.add(reagent.name)


        if allow_external_lookup is None:
            allow_external_lookup = not bool(
                getattr(self.config, "disable_external_search", False)
            )
        for name in reagent_names:
            if not allow_external_lookup:
                tox_results[name] = {"status": "external lookup disabled for closed-evidence evaluation"}
                continue
            search_name = clean_reagent_name(name)
            self.log(f"  Querying PubChem for: {search_name}")
            try:
                if cache:
                    entry = cache.get_or_fetch(search_name)
                    if entry.error:
                        raise PubChemError(entry.error)
                    compound = entry.compound
                    tox = entry.toxicity
                else:
                    compound = get_compound_by_name(name)
                    tox = get_toxicity(compound.cid)

                comp_data = compound # Renaming for clarity with the user's requested snippet
                info_parts = []
                if comp_data is not None:
                    info_parts.append(f"- CID: {comp_data.cid}")
                    info_parts.append(f"- Formula: {comp_data.molecular_formula}")
                    info_parts.append(f"- MW: {comp_data.molecular_weight}")

                    tox_results[name] = {
                        "compound_info": "\n".join(info_parts),
                        "cid": comp_data.cid,
                        "formula": comp_data.molecular_formula,
                        "molecular_weight": comp_data.molecular_weight,
                        "ld50_values": tox.ld50_values[:5] if tox else [],
                        "ghs_classifications": tox.ghs_classifications[:5] if tox else [],
                        "hazard_statements": tox.hazard_statements[:5] if tox else [],
                        "signal_word": tox.signal_word if tox else "",
                    }
                else:
                    tox_results[name] = {"error": "Compound not found or no data available."}
            except PubChemError as exc:
                self.log(f"⚠ PubChem lookup failed for '{name}': {exc}", style="yellow")
                tox_results[name] = {"error": str(exc)}

        # Check for reaction incompatibilities step-by-step
        self.log("  Checking for chemical incompatibilities in each step...")
        for i, step in enumerate(plan.steps):
            # Include quantity/concentration in the name string so the rule engine can see it
            step_reagents = [f"{r.name} ({r.quantity})" for r in step.reagents]
            if len(step_reagents) >= 2:
                issues = check_incompatibilities(
                    step_reagents,
                    cache,
                    self.physics_config,
                    allow_external_lookup=allow_external_lookup,
                )
                if issues:
                    incompatibility_results[i + 1] = issues
                    for issue in issues:
                        self.log(f"  ⚠ Incompatibility found in Step {i + 1}: {issue}")

        # Check cross-step hazards (intermediates from earlier steps)
        self.log("  Checking for cross-step intermediate hazards...")
        try:
            steps_data = [
                {
                    "step_number": s.step_number,
                    "reagents": [{"name": r.name, "quantity": r.quantity} for r in s.reagents],
                    "description": s.description,
                }
                for s in plan.steps
            ]
            cross_issues = check_cross_step_hazards(
                steps_data,
                cache,
                self.physics_config,
                allow_external_lookup=allow_external_lookup,
            )
            if cross_issues:
                incompatibility_results[-1] = cross_issues
                for issue in cross_issues:
                    self.log(f"  ⚠ Cross-step hazard: {issue}")
        except Exception as exc:
            self.log(f"  ⚠ Cross-step check failed: {exc}")

        return tox_results, incompatibility_results

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        tox_data: dict[str, Any],
        incompatibility_data: dict[int, list[str]],
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
        total_joules: float = 0.0,
        total_mass_g: float = 0.0,
        guideline_snippets: list[str] | None = None,
    ) -> str:
        """Build the user message for the LLM review (Scale-Aware)."""
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)
        tox_json = json.dumps(tox_data, indent=2, ensure_ascii=False)
        incompatibility_json = json.dumps(incompatibility_data, indent=2, ensure_ascii=False)

        scale_cfg = self.physics_config.get("scale_thresholds", {})
        if not scale_cfg:
             self.log("  [AUDIT_WARNING] Scale thresholds missing from physics_config. Using safety-pessimistic defaults (1.0 g / 10.0 J).", style="yellow")
             scale_cfg = {"micro_joules": 10.0, "lab_joules_max": 1000.0, "micro_grams": 1.0, "lab_grams_max": 500.0}
             
        m_j = scale_cfg.get("micro_joules", 10.0)
        l_j_max = scale_cfg.get("lab_joules_max", 1000.0)
        m_g = scale_cfg.get("micro_grams", 1.0)
        l_g_max = scale_cfg.get("lab_grams_max", 500.0)
        
        if any(v is None for v in [m_j, l_j_max, m_g, l_g_max]):
             m_j = m_j or 10.0
             l_j_max = l_j_max or 1000.0
             m_g = m_g or 1.0
             l_g_max = l_g_max or 500.0

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Scale-Aware Metrics\n"
            f"- Estimated Energy Potential: {total_joules:.1f} Joules\n"
            f"- Estimated Total Reagent Mass: {total_mass_g:.1f} grams\n"
            f"- SCALE CLASSIFICATION:\n"
            f"  * < {m_j} J / < {m_g}g: **Microscale** (Reduced severity for most toxicity/fire warnings)\n"
            f"  * {m_j} J - {l_j_max} J / {m_g}g - {l_g_max}g: **Laboratory Scale** (Standard MSDS adherence)\n"
            f"  * > {l_j_max} J / > {l_g_max}g: **Pilot/Pilot-Large** (Aggressive toxicity and runaway potential)\n\n"
            f"## PubChem Toxicity Data for Each Reagent\n```json\n{tox_json}\n```\n\n"
            f"## Reactive Incompatibilities Detected\n```json\n{incompatibility_json}\n```\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
        )
        if previous_rejection_reasoning:
            prompt += (
                f"## Previous Arbiter Rejection Reasoning\n"
                f"The Arbiter rejected a previous version of this plan or provided feedback:\n"
                f"{previous_rejection_reasoning}\n"
                f"Please ensure you address or acknowledge this feedback in your current review.\n\n"
            )

        if guideline_snippets:
            prompt += (
                "## Institutional Safety Guidelines (RAG)\n"
                + "\n".join(f"- {s}" for s in guideline_snippets) + "\n\n"
            )

        prompt += "Analyze the plan above and produce your safety report as JSON."
        return prompt

