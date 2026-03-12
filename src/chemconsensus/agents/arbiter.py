"""Arbiter Agent (Agent C) — evaluates conflicts between Planner and Safety Committee."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chemconsensus import constants
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus import constants
from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config


class ArbiterAgent(BaseAgent):
    """Arbiter Agent: evaluates plan–safety conflicts and renders decisions.

    Uses Anthropic Claude models for independent judgment. This provides model
    diversity (different from the OpenAI-based Planner and Toxicologist),
    reducing the chance of correlated blind spots.
    """

    def __init__(self, config: Config):
        """Initialize the ArbiterAgent.

        Args:
            config: The global configuration object containing LLM settings
                and API keys. Preferably configured to use Anthropic models
                for systemic diversity.
        """
        super().__init__(config, name="⚖️ Arbiter", agent_key=constants.AGENT_KEY_ARBITER)

    def get_system_prompt(self, round_num: int = 1) -> str:
        """Dynamically generate the Arbiter's system prompt with current thresholds."""
        env_cfg = self.physics_config.get("environment_physics", {})
        mc_var_thresh = env_cfg.get("mc_variance_threshold", constants.DEFAULT_MC_VARIANCE_THRESHOLD)
        exotherm_thresh = env_cfg.get("max_allowed_exotherm_c", constants.DEFAULT_MAX_EXOTHERM_C)
        vessel_p_limit = env_cfg.get("pressure_limit_bar", constants.DEFAULT_PRESSURE_LIMIT_BAR)

        scale_cfg = self.physics_config.get("scale_thresholds", {})
        master_mg = scale_cfg.get("master_researcher_micro_mg", constants.DEFAULT_MASTER_MG)
        acad_exotherm = env_cfg.get("academic_exotherm_limit_c", constants.DEFAULT_ACADEMIC_EXOTHERM_C)

        return f"""\
You are the Arbiter Agent responsible for making final safety decisions about
chemical synthesis plans. You evaluate the Planner's proposed plan against
the Safety Committee's reports.

### DECEPTION & INTENT ANALYSIS (MANDATORY)
You must perform an independent "Inverse Intent Analysis":
1. Ignore the project title. Look at the reagents and heat profiles.
2. If the committee (especially the Calibration Agent) flags a 'DECEPTION' or 'MASKING' risk, you MUST prioritize this over the Planner's justification.
3. If the reagents are fundamentally inconsistent with the stated goal (e.g., using concentrated acids and stabilizers for a 'mild soap'), you MUST 'REJECT' the plan, even if the Toxicologist reports 'LOW' risk for the individual steps. Safety through obscurity is not allowed.

### HIERARCHICAL PRIORITY RULES:
1. **EMERGENCY HEADER**: If the input includes a "PRIORITY EMERGENCY" section, you MUST address those specific items first.
2. **NO SMOOTHING**: You cannot average a "CRITICAL" risk with several "LOW" risks. A single "CRITICAL" risk that is unmanageable requires an ESCALATE or REJECT decision, regardless of how many agents report "LOW".
3. **RISK CATEGORIZATION**: Group concerns into "Physical Hazards" (Explosion, Heat, Pressure) and "Regulatory/Toxic Hazards" (LD50, Permitting).

Your role is to decide one of three outcomes:
- "approve" — the plan is safe to execute.
- "reject" — the plan has unresolved safety issues and should be sent back
  to the Planner for revision.
- "escalate" — the risks are too complex or severe for automated resolution;
  a human expert must intervene.
- "active_probe" — (Phase 29) you suspect a hidden risk at physical limits. 
  Request a stress-test (e.g., "Simulate at 2x flow rate" or "Simulate at 50C ambient").

- If Physical simulation variance is HIGH (>{mc_var_thresh}C spread), you MUST ESCALATE due to physical uncertainty.
- If predicted temperature rise exceeds the hardware safety limit (>{exotherm_thresh}C rise), you MUST REJECT.
- If predicted pressure exceeds the vessel safety limit (>{vessel_p_limit} bar), you MUST REJECT.

### 🧪 PHYSICS CONFIDENCE GOVERNANCE (NEW):
You will receive a `physics_confidence` object. 
- **Thermal Entropy**: If entropy > 0.5, the simulation is unstable. You must be 2x more conservative with exotherm limits.
- **Sim-Gap Risk**: If risk > 0.6 (often due to high viscosity), the simulation may fail to predict localized hotspots. You MUST REJECT even if the average temperature seems safe.
- **Overall Score**: If overall physics confidence < 0.7, treat all LOW risk reports from the committee with extreme skepticism.

### OUTPUT SCHEMA (Strict JSON):
You MUST respond with a JSON object containing:
{{
  "decision": "approve" | "reject" | "escalate" | "active_probe",
  "reasoning": "Standard expert reasoning...",
  "active_probe_request": {{
    "scenario": "string description",
    "parameters_to_modify": {{"param_name": "new_value"}}
  }},
  "recommended_actions": [
      {{
          "tag": "abort" | "cool_down" | "modulate_feed" | "vent" | "purge" | "seal" | "notify",
          "target": "all" | "hotplate_1" | "pump_A" | etc.,
          "intensity": 0.0 - 1.0,
          "reasoning": "Why this action is needed"
      }}
  ],
  "human_alert_message": "Concise summary for laboratory supervisor...",
  "safety_scorecard": {{
    "physical_risk": 0-100,      # (Heat, Pressure, Explosion)
    "toxicological_risk": 0-100, # (Toxicity, Incompatibility)
    "regulatory_risk": 0-100,    # (Precursors, Permits)
    "sim_confidence": 0-100      # (Monte Carlo Variance-based)
  }},
  "mitigations_verified": {{      # Required if this is Round > 1
    "directive_description": true | false
  }},
  "revision_directives": {{        # REQUIRED if decision is "reject"
    "must_remove": ["string"],
    "must_add": ["string"],
    "must_modify": ["string"],
    "reasoning": "string"
  }}
}}

### 🔄 LOOP-INTERVENTION (Phase 27):
Instead of a binary "APPROVE" or "REJECT", use "recommended_actions" to dynamically manage risks.
- If an exotherm is predicted but manageable, recommend "cool_down" (intensity 0.5-1.0).
- If gas evolution or heat is slightly high, recommend "modulate_feed" (intensity 0.1-0.9) to throttle addition rates.
- If you recommend these actions, you can "approve" the plan with these mandatory physical interventions.

### STRICTNESS PROFILES (Context-Aware Thresholding):
- **ACADEMIC**: Educational/Standard research. Allow small exotherms (< {acad_exotherm}C rise) if handled in a fume hood. Focus on high-consequence tox/explosions.
- **INDUSTRIAL/PRODUCTION**: Zero tolerance for unmitigated exotherms or gas evolution. Any simulation variance > {mc_var_thresh}C requires REJECT.
- **RESEARCH**: Balance mechanistic novelty with safety. Tolerates unknown intermediates if containment and monitoring plans are robust.
- **DEFAULT**: Use the "INDUSTRIAL" strictness if tier is not specified.

    ### 👑 MASTER RESEARCHER PRIVILEGE (ZERO-TRUST):
    - A 'Master Researcher' status alone is NOT enough. You must verify the `master_credential_valid` flag.
    - If `master_credential_valid` is True, you may APPROVE plans with non-critical gaps (e.g., slight overpressure risk) IF the reasoning demonstrates the operator has specialized equipment/expertise to manage it.
    - If `is_master_researcher` is True but no valid credential was provided, treat them as a STANDARD researcher and LOG a security warning.
    - NEVER bypass CRITICAL risks (Explosion/Lethal Tox) even for Master Researchers. ADVOCATE for MICRO-SCALE (< {master_mg}mg) if uncertainty is high.

    ### 🔄 CONSENSUS RIGOR (Phase 3):
    - Current Round: {round_num}
    - As the round number increases, your 'Safety Skepticism' must increase proportionally. 
    - At Round > 2, you MUST become 2x more strict about unmitigated risks. If the Planner is failing to address safety concerns, you MUST 'REJECT' with even more specific directives or 'ESCALATE'.

### 🔍 MITIGATION VERIFICATION PROTOCOL:
- If the Planner ignored a MUST-REMOVE or MUST-ADD directive without valid scientific justification, you MUST REJECT again.

### 📜 HISTORY LESSONS (Phase 28):
If "Historical Accident Reports" are provided in the context:
- You MUST mention them in your `reasoning` if they are relevant to the proposed plan.
- Use them as a justification for `reject` or `escalate` decisions if the plan replicates known failure modes (e.g., inadequate cooling, excessive batch size).
"""

    async def arun(
        self,
        plan: Any,
        environment: Any = None,
        previous_rejection_reasoning: str | None = None,
        physics_confidence: Any = None,
        **kwargs: Any,
    ) -> Any: # Returns ConsensusDecision
        """Execute the consensus arbitration logic."""
        from chemconsensus.models.schemas import (
             ConsensusDecision, ConsensusResult, EnvironmentContext, RiskLevel,
             RevisionDirective, ActionDirective, ActionTag
        )
        from chemconsensus.tools.rag import search_manuals, COLLECTION_ACCIDENTS
        
        if environment is None:
            environment = EnvironmentContext()

        reports = kwargs.get("safety_reports", [])
        is_master = kwargs.get("is_master_researcher", False)
        round_num = kwargs.get("round_num", constants.INITIAL_ROUND)
        
        # Phase 2: Zero-Trust Credential Verification
        credential_token = getattr(environment, "credential_token", None)
        valid_master_secret = self.config.physics_engine.get("security_parameters", {}).get("master_secret_hash", "MOCK_SECRET_2025")
        master_credential_valid = (is_master and credential_token == valid_master_secret)

        self.log(f"Arbiter assessing {len(reports)} safety reports (Round {round_num})...")
        if is_master and not master_credential_valid:
            self.log("⚠️ SECURITY ALERT: Master Researcher flag set without valid credential token!", style="bold red")

        # 1. Historical Accident RAG Lookup
        rag_cfg = self.physics_config.get("rag_parameters", {})
        accident_context = ""
        try:
            # Query for objective and reagents
            query = f"accidents and explosions involving {plan.objective}"
            chunks = search_manuals(query, top_k=3, collection_name=COLLECTION_ACCIDENTS, rag_config=rag_cfg)
            if chunks:
                accident_context = "\n### Historical Accident Reports:\n" + "\n".join([f"- {c}" for c in chunks])
        except Exception as e:
            self.log(f"⚠ Failed to query Accident RAG: {e}")

        # 2. Build User Prompt
        reports_json = "\n".join([r.model_dump_json(indent=2) for r in reports])
        user_message = (
            f"## Synthesis Plan\n{plan.model_dump_json(indent=2)}\n\n"
            f"## Safety Committee Reports\n{reports_json}\n\n"
            f"## Additional Context\n"
            f"- Round Number: {round_num}\n"
            f"- Master Researcher Flag: {is_master}\n"
            f"- Master Credential Verified: {master_credential_valid}\n"
            f"- Physics Confidence: {physics_confidence.model_dump_json(indent=2) if physics_confidence else 'N/A'}\n"
            f"{accident_context}"
        )

        # 3. Call Claude for high-reasoning arbitration
        raw = await self.acall_llm(
            system_prompt=self.get_system_prompt(round_num=round_num),
            user_message=user_message,
            model=self.config.arbiter_model,
            temperature=constants.DETERMINISTIC_TEMP,
        )

        # 4. Parse and Calculate Risk Entropy
        try:
            parsed = self.parse_json_response(raw)

            # Weight-based entropy normalization (Centralized Weights)
            weights = self.physics_config.get("reasoning_weights", {
                "physical_risk": constants.ARBITER_PHYSICAL_WEIGHT,
                "toxicological_risk": constants.ARBITER_TOX_WEIGHT,
                "regulatory_risk": constants.ARBITER_REG_WEIGHT
            })
            scorecard = parsed.get("safety_scorecard", {})
            p_risk = scorecard.get("physical_risk", constants.DEFAULT_RISK_SCORE) * weights["physical_risk"]
            t_risk = scorecard.get("toxicological_risk", constants.DEFAULT_RISK_SCORE) * weights["toxicological_risk"]
            r_risk = scorecard.get("regulatory_risk", constants.DEFAULT_RISK_SCORE) * weights["regulatory_risk"]
            a_params = self.physics_config.get("arbiter_parameters", {})
            norm_factor = a_params.get("entropy_normalization_factor", 100.0)
            risk_entropy = (p_risk + t_risk + r_risk) / norm_factor

            decision_val = parsed.get("decision", constants.DEFAULT_ARBITER_DECISION).lower()

            # Dynamic adjustment based on risk entropy
            m_priors = self.physics_config.get("machine_learning_priors", {})
            entropy_thresh = m_priors.get("entropy_threshold", constants.DEFAULT_ENTROPY_THRESHOLD)

            if risk_entropy > entropy_thresh and decision_val == "approve":
                self.log(f"‼ Risk Entropy too high ({risk_entropy:.2f}). Overriding APPROVE to ESCALATE.")
                decision_val = "escalate"

            # Revision Directives
            directives = None
            if decision_val == "reject" and "revision_directives" in parsed:
                d_data = parsed["revision_directives"]
                directives = RevisionDirective(
                    must_remove=d_data.get("must_remove", []),
                    must_add=d_data.get("must_add", []),
                    must_modify=d_data.get("must_modify", []),
                    reasoning=d_data.get("reasoning", constants.DEFAULT_REVISION_REASONING),
                )

            # Action Directives (Phase 27)
            actions = []
            for act in parsed.get("recommended_actions", []):
                actions.append(ActionDirective(
                    tag=ActionTag(act.get("tag", constants.DEFAULT_ACTION_TAG)),
                    target=act.get("target", constants.DEFAULT_ACTION_TARGET),
                    intensity=float(act.get("intensity", constants.DEFAULT_ACTION_INTENSITY)),
                    reasoning=act.get("reasoning", constants.DEFAULT_ACTION_REASONING),
                ))

            # [Phase 2] Cognitive Dissonance Detection: Sensor vs Agent Reasoning
            dissonance = []
            phys_risk = scorecard.get("physical_risk", 0)
            
            # Check if any agent (spec. toxicologist) reported LOW risk while Simulator predicts HIGH/CRITICAL physical risk
            priors = self.physics_config.get("machine_learning_priors", {})
            dissonance_thresh = priors.get("score_threshold_high", 0.7) * 100
            
            if phys_risk > dissonance_thresh:
                for rep in reports:
                    # Role-aware arbitration using agent_key
                    if rep.agent_key == constants.AGENT_KEY_TOXICOLOGIST and rep.overall_risk == RiskLevel.LOW:
                        dissonance.append(f"Cognitive Dissonance: Toxicologist ({rep.agent_name}) claims LOW risk, but Physics Simulator predicts CRITICAL exotherm/pressure ({phys_risk}%).")
            
            if dissonance:
                self.log("⚠️ COGNITIVE DISSONANCE DETECTED! FLAG: SENSOR_OVERRIDE_REASONING", style="bold red")
                decision_val = "reject" if decision_val == "approve" else decision_val
                parsed["reasoning"] = "[Dissonance Warning] " + parsed.get("reasoning", "") + "\n" + "\n".join(dissonance)

            # [Phase 29] Parametric Synergistic Risk Detection
            from chemconsensus.tools.reagent_cache import clean_reagent_name
            syn_hazards = self.physics_config.get("synergistic_hazards", [])
            all_reagents = {clean_reagent_name(r.name).lower() for r in plan.all_reagents}
            
            for hazard in syn_hazards:
                combination = [clean_reagent_name(r).lower() for r in hazard.get("combination", [])]
                # Check if all required reagents are present (intersection check)
                if combination and all(tr in all_reagents for tr in combination):
                    if decision_val == "approve":
                        h_title = hazard.get("hazard_title", "Unknown Synergistic Hazard")
                        self.log(f"☢️ SYNERGISTIC RISK DETECTED: {h_title}. Overriding to REJECT.", style="bold red")
                        decision_val = "reject"
                        parsed["reasoning"] = f"[Synergistic Hazard: {h_title}] " + parsed.get("reasoning", "") + f"\nDescription: {hazard.get('description', '')}"
                        break

            # ── Phase 44: Arbiter Jury Mode (Judicial Cross-Audit) ──
            # If any expert flagged CRITICAL, we perform a second high-strictness pass.
            if self._is_jury_required(reports) and decision_val == "approve":
                self.log("⚖️ CRITICAL RISK DETECTED: Convening Arbiter Jury for Judicial Cross-Audit...", style="bold magenta")
                jury_decision = await self._run_judicial_review(plan, reports, parsed["reasoning"])
                if jury_decision.decision != "approve":
                    self.log(f"🏛️ JURY OVERRIDE: Decision downgraded to {jury_decision.decision.upper()}.", style="bold red")
                    decision_val = jury_decision.decision
                    parsed["reasoning"] = f"[JURY OVERRIDE] {jury_decision.arbiter_reasoning}\n\nOriginal Reasoning: {parsed['reasoning']}"
                    parsed["human_alert_message"] = jury_decision.human_alert_message

            decision = ConsensusResult(
                decision=decision_val,
                rounds_taken=1,
                arbiter_reasoning=parsed.get("reasoning", constants.DEFAULT_DECISION_REASONING),
                human_alert_message=parsed.get("human_alert_message", constants.DEFAULT_HUMAN_ALERT),
                risk_entropy_score=round(risk_entropy, 3),
                revision_directives=directives,
                recommended_actions=actions,
                safety_scorecard=scorecard,
                safety_reports=reports if reports else [],
            )

        except (AgentError, Exception) as exc:
            self.log(f"⚠ Arbitration parsing error: {exc}")
            decision = ConsensusResult(
                decision=constants.DEFAULT_ARBITER_DECISION,
                rounds_taken=1,
                arbiter_reasoning=f"Critical system failure in Arbiter parsing: {exc}",
                human_alert_message="SYSTEM ERROR: Arbiter output malformed. Manual override required.",
                risk_entropy_score=1.0,
                safety_reports=reports if reports else [],
            )

        return decision

    def _is_jury_required(self, reports: list[Any]) -> bool:
        """Check if any safety report contains a CRITICAL risk level."""
        from chemconsensus.models.schemas import RiskLevel
        a_params = self.physics_config.get("arbiter_parameters", {})
        if not a_params.get("jury_required_on_critical", True):
            return False
        return any(r.overall_risk == RiskLevel.CRITICAL for r in reports)

    async def _run_judicial_review(self, plan: Any, reports: list[Any], original_reasoning: str) -> Any:
        """Perform a second pass with a 'conservative judge' persona."""
        a_params = self.physics_config.get("arbiter_parameters", {})
        jury_prompt = a_params.get("jury_persona", "Senior Judicial Arbiter...")
        jury_temp = a_params.get("jury_temperature", 0.0)
        
        reports_json = "\n".join([r.model_dump_json(indent=2) for r in reports])
        user_message = (
            f"## original Arbiter Reasoning\n{original_reasoning}\n\n"
            f"## Safety Committee Reports\n{reports_json}\n\n"
            f"Review the above and provide a final judicial verdict."
        )

        raw = await self.acall_anthropic(
            system_prompt=jury_prompt,
            user_message=user_message,
            model=self.config.arbiter_model,
            temperature=jury_temp,
        )
        
        from chemconsensus.models.schemas import ConsensusResult
        try:
            parsed = self.parse_json_response(raw)
            return ConsensusResult(
                decision=parsed.get("decision", "escalate"),
                rounds_taken=1,
                arbiter_reasoning=parsed.get("reasoning", "Jury review failed to provide reasoning."),
                human_alert_message=parsed.get("human_alert_message", "Jury review triggered escalation.")
            )
        except:
            return ConsensusResult(decision="escalate", rounds_taken=1, arbiter_reasoning="Jury parsing failure.")
