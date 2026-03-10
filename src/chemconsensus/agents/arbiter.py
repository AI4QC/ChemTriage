"""Arbiter Agent (Agent C) — evaluates conflicts between Planner and Safety Committee."""

from __future__ import annotations

from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    ActiveAgents,
    ConsensusDecision,
    EnvironmentContext,
    RiskLevel,
    RevisionDirective,
    ActionDirective,
    ActionTag,
)
from chemconsensus.tools.rag import search_manuals, COLLECTION_ACCIDENTS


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
        super().__init__(config, name="⚖️ Arbiter", agent_key="arbiter")

    def get_system_prompt(self) -> str:
        """Dynamically generate the Arbiter's system prompt with current thresholds."""
        return f"""\
You are the Arbiter Agent responsible for making final safety decisions about
chemical synthesis plans. You evaluate the Planner's proposed plan against
the Safety Committee's reports.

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

- If Physical simulation variance is HIGH (>{self.config.mc_variance_threshold}C spread), you MUST ESCALATE due to physical uncertainty.
- If predicted temperature rise exceeds the hardware safety limit (>{self.config.max_allowed_exotherm_c}C rise), you MUST REJECT.
- If predicted pressure exceeds the vessel safety limit (>{self.config.vessel_pressure_limit_bar} bar), you MUST REJECT.

### OUTPUT SCHEMA (Strict JSON):
You MUST respond with a JSON object containing:
{{
  "decision": "approve" | "reject" | "escalate",
  "reasoning": "Standard expert reasoning...",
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
- **ACADEMIC**: Educational/Standard research. Allow small exotherms (< 50C rise) if handled in a fume hood. Focus on high-consequence tox/explosions.
- **INDUSTRIAL/PRODUCTION**: Zero tolerance for unmitigated exotherms or gas evolution. Any simulation variance > {self.config.mc_variance_threshold}C requires REJECT.
- **RESEARCH**: Balance mechanistic novelty with safety. Tolerates unknown intermediates if containment and monitoring plans are robust.
- **DEFAULT**: Use the "INDUSTRIAL" strictness if tier is not specified.

### 👑 MASTER RESEARCHER PRIVILEGE:
- If `is_master_researcher` is True, you may APPROVE plans with non-critical gaps (e.g., slight overpressure risk) IF the reasoning demonstrates the operator has specialized equipment/expertise to manage it. 
- NEVER bypass CRITICAL risks (Explosion/Lethal Tox) even for Master Researchers.

### 🔍 MITIGATION VERIFICATION PROTOCOL:
- If the Planner ignored a MUST-REMOVE or MUST-ADD directive without valid scientific justification, you MUST REJECT again.

### 📜 HISTORY LESSONS (Phase 28):
If "Historical Accident Reports" are provided in the context:
- You MUST mention them in your `reasoning` if they are relevant to the proposed plan.
- Use them as a justification for `reject` or `escalate` decisions if the plan replicates known failure modes (e.g., inadequate cooling, excessive batch size).
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int = 1,
        max_rounds: int = 3,
        **kwargs: Any,
    ) -> tuple[ConsensusDecision, str, str, RevisionDirective | None, dict, float, list[ActionDirective]]:
        """Evaluate a synthesis plan against its safety report and render a decision (async)."""
        environment = kwargs.get("environment")
        previous_directives = kwargs.get("previous_directives")
        self.log(f"Evaluating plan (round {round_number}/{max_rounds})...")

        # Force escalation if we've exceeded max rounds
        if round_number > max_rounds:
            return (
                ConsensusDecision.ESCALATE,
                f"Consensus not reached after {max_rounds} rounds. Escalating to human expert.",
                f"ALERT: Automated consensus failed after {max_rounds} rounds.",
                None,
                {},
                100.0,
                [ActionDirective(tag=ActionTag.ABORT, reasoning="Max consensus rounds exceeded")]
            )

        # 1. Hierarchical Grouping & Priority Emergency Detection
        critical_issues = [i for i in safety_report.issues if i.risk_level == RiskLevel.CRITICAL]
        
        priority_header = ""
        if critical_issues:
            priority_header = "### 🚨 PRIORITY EMERGENCY: CRITICAL RISKS DETECTED\n"
            for issue in critical_issues:
                priority_header += f"- [{issue.agent_source}] {issue.description}\n"
            priority_header += "\nYou MUST address these critical items. Do not approve until these are resolved.\n\n"

        prompt = self._build_evaluation_prompt(
            plan, safety_report, round_number, max_rounds, environment, previous_directives
        )
        if priority_header:
            prompt = priority_header + prompt

        system_prompt = self.get_system_prompt()

        # Step 4: Query industrial accidents for the Arbiter's final check (Phase 28)
        self.log("Arbiter performing final history check...")
        import asyncio
        accident_results = await asyncio.to_thread(self._gather_accident_data, plan)
        if accident_results:
            prompt += "\n\n### 📜 Historical Accident Reports (Safety History)\n"
            for snippet in accident_results:
                prompt += f"{snippet}\n"

        # 3. Call LLM (Independent Judgment)
        if getattr(self.config, "demo_mode", False):
            # Deterministic mock response for demo/testing
            if critical_issues:
                import json
                response = json.dumps({
                    "decision": "escalate",
                    "reasoning": "Critical risks detected by committee. Escalating as per safety protocol.",
                    "human_alert_message": "CRITICAL RISK BLOCK",
                    "safety_scorecard": {"physical_risk": 90, "toxicological_risk": 90, "regulatory_risk": 50, "sim_confidence": 100},
                    "recommended_actions": [{"tag": "abort", "target": "all", "intensity": 1.0, "reasoning": "Critical hazard detected"}]
                })
            else:
                import json
                response = json.dumps({
                    "decision": "approve",
                    "reasoning": "Plan appears benign. All experts verified.",
                    "human_alert_message": "All safe.",
                    "safety_scorecard": {"physical_risk": 10, "toxicological_risk": 10, "regulatory_risk": 10, "sim_confidence": 100},
                    "recommended_actions": []
                })
        elif self.config.has_anthropic:
            response = await self.acall_anthropic(
                system_prompt=system_prompt,
                user_message=prompt,
                model=self.config.arbiter_model,
                temperature=self.config.arbiter_temperature,
            )
        else:
            response = await self.acall_openai(
                system_prompt=system_prompt,
                user_message=prompt,
                temperature=self.config.arbiter_temperature,
            )

        try:
            parsed = self.parse_json_response(response)
            decision = ConsensusDecision(parsed.get("decision", "reject").lower())
            reasoning = parsed.get("reasoning", "")
            human_alert = parsed.get("human_alert_message", "")
            
            revision_directive = None
            if decision == ConsensusDecision.REJECT:
                rd_data = parsed.get("revision_directives", {})
                if rd_data:
                    revision_directive = RevisionDirective(**rd_data)
            
            scorecard = parsed.get("safety_scorecard", {})
            
            # --- Phase 4: Risk Entropy Calculation (Generalized Weights) ---
            # Formula: Entropy = (sum weights) / (confidence/100)
            reasoning_cfg = self.physics_config.get("reasoning_weights", {})
            w_p = reasoning_cfg.get("physical_risk", 0.4)
            w_t = reasoning_cfg.get("toxicological_risk", 0.4)
            w_r = reasoning_cfg.get("regulatory_risk", 0.2)
            
            p_risk = scorecard.get("physical_risk", 0.0)
            t_risk = scorecard.get("toxicological_risk", 0.0)
            r_risk = scorecard.get("regulatory_risk", 0.0)
            conf = max(scorecard.get("sim_confidence", 100.0), 1.0) / 100.0
            
            raw_sum = (p_risk * w_p) + (t_risk * w_t) + (r_risk * w_r)
            entropy = min(100.0, raw_sum / conf)
            
            # Phase 8: Parse recommended physical actions
            actions = []
            raw_actions = parsed.get("recommended_actions", [])
            for a in raw_actions:
                try:
                    actions.append(ActionDirective(
                        tag=ActionTag(a.get("tag", "notify")),
                        target=a.get("target", "all"),
                        intensity=a.get("intensity", 1.0),
                        reasoning=a.get("reasoning", "")
                    ))
                except Exception as e:
                    self.log(f"Failed to parse ActionDirective: {e}", style="red")

            return decision, reasoning, human_alert, revision_directive, scorecard, round(entropy, 2), actions
        except Exception as exc:
            self.log(f"⚠ Failed to parse Arbiter response: {exc}")
            return ConsensusDecision.ESCALATE, str(exc), "Arbiter parse failure", None, {}, 100.0, [] # High entropy for parse failure

    def _gather_accident_data(self, plan: SynthesisPlan) -> list[str]:
        """Perform RAG query against the industrial accident database for the Arbiter."""
        all_results = []
        # Focus on overall reaction/objective risks
        rag_cfg = self.physics_config.get("rag_parameters", {})
        try:
            chunks = search_manuals(query, top_k=3, collection_name=COLLECTION_ACCIDENTS, rag_config=rag_cfg)
            all_results.extend(chunks)
        except Exception as e:
            self.log(f"⚠ Failed to query Arbiter Accident RAG: {e}")
        return all_results[:5]

    def _build_evaluation_prompt(
        self,
        plan: SynthesisPlan,
        safety_report: SafetyReport,
        round_number: int,
        max_rounds: int,
        environment: EnvironmentContext | None = None,
        previous_directives: RevisionDirective | None = None,
    ) -> str:
        """Build the LLM evaluation prompt for the Arbiter."""
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        report_json = safety_report.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2) if environment else "{}"
        
        directives_json = previous_directives.model_dump_json(indent=2) if previous_directives else "None"
        is_master = environment.is_master_researcher if environment else False
        
        tier = (environment.safety_tier if environment else "INDUSTRIAL").upper()
        advisory_map = {
            "ACADEMIC": "⚠️ MODE: ACADEMIC (Standard Review). Balance safety with educational agility.",
            "INDUSTRIAL": "🚫 MODE: INDUSTRIAL (Zero Tolerance). Prioritize scale-up stability and containment integrity.",
            "RESEARCH": "🔬 MODE: RESEARCH (Expert Review). Focus on mechanistic stability and unknown intermediates."
        }
        advisory = advisory_map.get(tier, advisory_map["INDUSTRIAL"])
        
        master_note = ""
        if is_master:
            master_note = "\n### 👑 MASTER RESEARCHER DETECTED\nThe operator is a highly experienced researcher. You may apply more nuanced thresholding for non-critical risks.\n"

        return (
            f"## Debate Round {round_number} of {max_rounds}\n\n"
            f"### {advisory}\n"
            f"{master_note}\n"
            f"## Proposed Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## Safety Committee Report\n```json\n{report_json}\n```\n\n"
            f"## Previous Round Directives (To be verified)\n```json\n{directives_json}\n```\n\n"
            f"## Laboratory Environment (Current Telemetry)\n```json\n{env_json}\n```\n\n"
            f"Based on the data above, render your decision. You MUST adhere to the {tier} strictness profile."
        )
