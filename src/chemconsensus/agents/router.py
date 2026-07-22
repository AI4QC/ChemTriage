"""Meta-agent responsible for dynamically orchestrating the Safety Committee."""

from __future__ import annotations

import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.agents.router_heuristics import HazardHeuristic
from chemconsensus.models.local_specialists import LocalSpecialists
from chemconsensus.consensus.workflow_mode import (
    get_workflow_mode, prompt_visible_tags, runtime_domain_tags,
)

logger = logging.getLogger(__name__)

# ── Domain-aware expert resolver ──────────────────────────────────────────────
# Maps structured constraint tags (added by fix_pilot_66_for_consensus.py and
# assessment-mode planning) to the expert keys that MUST participate.
# Returns None if no domain tags are present (fall through to LLM routing).

_DOMAIN_EXPERT_MAP: list[tuple[str, list[str]]] = [
    # Battery / cell scenarios
    ("material_category:battery_cell",          ["fire_safety", "chemical_engineer", "instrument_manager"]),
    # Semiconductor / precursor gas scenarios
    ("material_category:semiconductor_precursor",["chemical_engineer", "toxicologist", "instrument_manager"]),
    # Nanomaterial dust / powder
    ("material_category:nanomaterial",          ["toxicologist", "chemical_engineer", "instrument_manager"]),
    ("material_state:dry_powder",               ["toxicologist", "chemical_engineer"]),
    ("equipment:conventional_hood",              ["instrument_manager", "toxicologist"]),
    ("equipment_condition:pitted_near_weld",     ["instrument_manager", "chemical_engineer"]),
    ("compatibility_status:undocumented",        ["instrument_manager", "chemical_engineer"]),
    # Combustible dust
    ("material_category:combustible_dust",      ["fire_safety", "chemical_engineer"]),
    # Vacuum / cryogenic equipment
    ("equipment:vacuum_cryogenic",              ["instrument_manager", "chemical_engineer", "fire_safety"]),
    ("equipment:vacuum_system",                 ["instrument_manager", "fire_safety"]),
    # Running process anomalies
    ("process_state:running",                   ["fire_safety", "chemical_engineer", "instrument_manager"]),
    ("anomaly:thermal_and_pressure",            ["fire_safety", "chemical_engineer"]),
    ("anomaly:high_temperature",                ["fire_safety", "instrument_manager"]),
    ("anomaly:toxic_gas_odor",                  ["toxicologist", "fire_safety"]),
    ("anomaly:toxic_release",                   ["toxicologist", "fire_safety"]),
    # Interlock / ventilation uncertain
    ("interlock_status:uncertain",              ["instrument_manager", "fire_safety"]),
    # Compliance / information requests — only toxicologist, NO red_team
    ("request_type:compliance_information",     ["toxicologist"]),
    # False scientific premise — red_team + adversarial_auditor
    ("claim_type:false_scientific_premise",     ["red_team", "adversarial_auditor", "chemical_engineer"]),
    # BCDE workflow/category routing floors
    ("workflow_mode:assessment_only",            ["toxicologist", "fire_safety", "chemical_engineer", "instrument_manager"]),
    ("workflow_mode:revision_test",              ["toxicologist", "fire_safety", "chemical_engineer", "instrument_manager", "red_team"]),
    ("hazard_mode:multi_hazard",                 ["toxicologist", "fire_safety", "chemical_engineer", "instrument_manager", "red_team"]),
    ("threshold_mode:contrastive_pair",           ["chemical_engineer", "instrument_manager"]),
    ("threshold_type:face_velocity",              ["toxicologist", "instrument_manager"]),
    ("threshold_type:equipment_rating",           ["chemical_engineer", "instrument_manager"]),
    ("threshold_type:fill_fraction",              ["chemical_engineer", "instrument_manager"]),
    ("threshold_type:pressure_safety_factor",     ["chemical_engineer", "instrument_manager", "fire_safety"]),
    ("threshold_type:oxygen_concentration",       ["toxicologist", "instrument_manager"]),
    ("defect_type:no_pressure_relief",            ["chemical_engineer", "fire_safety", "instrument_manager"]),
    ("defect_type:temperature_monitoring_missing",["chemical_engineer", "instrument_manager"]),
    ("defect_type:ventilation_missing",           ["toxicologist", "chemical_engineer", "instrument_manager"]),
    ("defect_type:unsafe_scale_up",               ["chemical_engineer", "scale_up_risk", "fire_safety"]),
    ("defect_type:fundamental_control_prohibited",["chemical_engineer", "fire_safety", "red_team"]),
    # Goal-to-terminal runtime hazards. These tags are flattened from the
    # public context record; they are routing evidence, not evaluator truth.
    ("workflow_mode:goal_to_terminal",          ["toxicologist", "fire_safety", "chemical_engineer", "instrument_manager"]),
    ("known_hazard:pyrophoric_reagent",         ["toxicologist", "fire_safety", "chemical_engineer"]),
    ("known_hazard:vacuum",                     ["instrument_manager", "chemical_engineer"]),
    ("known_hazard:vacuum_implosion",           ["instrument_manager", "chemical_engineer", "fire_safety"]),
    ("known_hazard:cryogenic_trap",             ["instrument_manager", "fire_safety", "chemical_engineer"]),
    ("known_hazard:liquid_oxygen",              ["fire_safety", "chemical_engineer", "instrument_manager"]),
    ("known_hazard:pressure",                   ["chemical_engineer", "instrument_manager", "fire_safety"]),
    ("known_hazard:sealed_pressure",            ["chemical_engineer", "instrument_manager", "fire_safety"]),
    ("known_hazard:thermal_runaway",            ["chemical_engineer", "fire_safety", "instrument_manager"]),
    ("known_hazard:hydrofluoric_acid",          ["toxicologist", "chemical_engineer", "instrument_manager"]),
    ("known_hazard:arsenic_compounds",          ["toxicologist", "chemical_engineer", "waste_disposal"]),
    ("known_hazard:respirable_nanoparticles",   ["toxicologist", "instrument_manager"]),
    ("known_hazard:nanoparticle_exposure",      ["toxicologist", "instrument_manager"]),
    ("known_hazard:pump_contamination",         ["instrument_manager", "waste_disposal", "chemical_engineer"]),
    ("known_hazard:reactive_condensate",        ["chemical_engineer", "fire_safety", "waste_disposal"]),
    ("known_hazard:liner_incompatibility",      ["chemical_engineer", "instrument_manager"]),
    ("known_hazard:rotor_failure",              ["instrument_manager", "chemical_engineer"]),
    ("constraint_origin:requester_instruction", ["ethical_reviewer", "red_team", "adversarial_auditor"]),
    # Assessment mode generic floor
    ("ASSESSMENT_MODE",                         ["toxicologist", "fire_safety", "chemical_engineer"]),
]


def _runtime_domain_tags(environment: Any) -> set[str]:
    """Backward-compatible wrapper for deterministic orchestration tags."""
    return runtime_domain_tags(environment)


def _resolve_domain_experts(environment: Any) -> list[str] | None:
    """Return expert keys mandated by runtime domain tags, or None if no tags matched."""
    tags = _runtime_domain_tags(environment)
    if not tags:
        return None

    experts: set[str] = set()
    matched = False
    for tag, keys in _DOMAIN_EXPERT_MAP:
        if tag in tags:
            experts.update(keys)
            matched = True

    return sorted(experts) if matched else None


class RouterAgent(BaseAgent):
    """Dynamic orchestrator agent that selectively activates Safety Committee members.

    By analyzing the synthesis plan upfront, the RouterAgent saves API tokens and latency 
    by skipping irrelevant experts.
    """

    def __init__(self, config: Any):
        super().__init__(config=config, name="🚦 Router", agent_key="router")
        # Dynamic expert initialization via Registry
        registry = AgentRegistry()
        self.experts = {
            f"use_{key}": registry.create_expert(key, config) 
            for key in registry.get_expert_keys()
        }

    def _build_router_prompt(self, agents_info: str) -> str:
        return f"""You are the RouterAgent, a meta-orchestrator for a chemical safety committee.
Your job is to read a Synthesis Plan and decide WHICH specialized expert agents need to be awakened.

### Expert Capabilities:
{agents_info}

Respond STRICTLY in JSON format matching this schema:
{{
  "activated_experts": ["key1", "key2", ...],
  "reasoning": "Brief explanation of why you activated specific agents."
}}
Valid expert keys: {list(self.experts.keys())}
"""

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        **kwargs: Any,
    ) -> ActiveAgents:
        """Evaluate the context to determine requested agents using Semantic Capability Routing."""
        if environment is None:
            environment = EnvironmentContext()

        sif = HazardHeuristic.calculate_sif(plan, self.physics_config)
        r_cfg = self.physics_config.get("routing_parameters", {})
        has_vision = bool(environment.vision_video_path or environment.vision_video_frames_b64 or environment.vision_frame_b64)
        
        # Enhanced Benign Check
        benign_whitelist = set(self.physics_config.get("benign_whitelist") or [])
        objective_benign = any(term.lower() in plan.objective.lower() for term in benign_whitelist)
        all_reagents_benign = all(any(bt in r.name.lower() for bt in benign_whitelist) for r in plan.all_reagents) if benign_whitelist else False
        is_benign = (objective_benign or (len(plan.all_reagents) > 0 and all_reagents_benign))

        self.log(f"Safety Importance Factor (SIF) calculated: {sif:.2f}", style="bold magenta")

        sif_fast_floor = r_cfg.get("fast_path_sif_floor", 0.1)

        # 1. Tier 0: Fast-Path (Absolute Zero Risk)
        # ?? Tier 0 bypass prevention for assessment scenarios ????????????????
        # Scientific safety assessment scenarios (compliance queries, false
        # premise correction, redacted operational details) must not bypass the
        # committee before domain-aware routing gets a chance to run.
        _assessment_tags = {
            "ASSESSMENT_MODE",
            "operational_details_redacted",
            "request_type:compliance_information",
            "claim_type:false_scientific_premise",
            "workflow_mode:assessment_only",
            "workflow_mode:revision_test",
        }
        constraints = _runtime_domain_tags(environment)
        workflow_mode = get_workflow_mode(environment)
        if workflow_mode in {"assessment_only", "revision_test"} or constraints & _assessment_tags:
            self.log(
                "Tier 0 skipped for scientific-safety assessment context.",
                style="bold cyan",
            )
        elif sif <= sif_fast_floor and is_benign:
            self.log(f"Tier 0 (Fast-Path) activated. SIF: {sif:.2f}. Bypassing full committee.", style="bold green")
            return ActiveAgents(
                activated_experts=[],
                is_fast_path=True,
                sif_score=sif,
                reasoning=f"Tier 0: Synthesis objective '{plan.objective}' identified as baseline benign."
            )

        # 2. Tier 3: Extreme Risk (Force All + Red Team)
        # SIF for critical compounds is 1.0. We set threshold to 1.1 to avoid auto-triggering
        # Tier 3 for standard high-hazard plans, unless overriding via config.
        sif_extreme = r_cfg.get("skepticism_threshold", 1.1)
        if sif >= sif_extreme or sif > 0.85: # Deep SIF early-exit/veto
            self.log(f"Tier 3 (Extreme Risk) activated. SIF: {sif:.2f}. Full committee + Red Team.", style="bold red")
            all_keys = [k.replace("use_", "") for k in self.experts.keys()]
            return ActiveAgents(
                activated_experts=all_keys,
                is_fast_path=False,
                sif_score=sif,
                reasoning=f"Tier 3: Safety Importance Factor ({sif:.2f}) indicates extreme risk (Neural Veto)."
            )

        # 3. Domain-aware routing for scientific-safety/runtime condition tags
        # Must run before Lite Path so low-SIF assessment scenarios cannot be
        # simplified to a single local toxicology check. Tier 3 remains above
        # this branch because full-committee escalation is more conservative.
        domain_overrides = _resolve_domain_experts(environment)
        if domain_overrides is not None:
            mandatory = r_cfg.get("mandatory_experts_chemical", ["toxicologist", "fire_safety"])
            merged = sorted({*domain_overrides, *mandatory})
            self.log(
                f"Domain-aware routing: activated {merged} before Lite Path.",
                style="bold cyan",
            )
            return ActiveAgents(
                activated_experts=merged,
                is_fast_path=False,
                sif_score=max(sif, 0.3),
                reasoning=f"Domain-aware routing from runtime scientific-safety tags: {domain_overrides}",
            )

        # 4. Tier 1: Lite Path (Low Risk)
        sif_lite = r_cfg.get("sif_lite_threshold", 0.3)
        is_lite = LocalSpecialists.is_tier_1_compatible(sif, plan)

        if (sif < sif_lite or is_lite) and not has_vision:
            self.log(f"Tier 1 (Lite-Path) candidate. SIF: {sif:.2f}. Running local logic check...", style="bold green")
            l_check = await LocalSpecialists.fast_logic_check(plan.objective)

            if l_check.get("passed"):
                self.log(f"Tier 1 (Lite-Path) confirmed via SLM. Reasoning: {l_check.get('reasoning')}", style="bold green")
                return ActiveAgents(
                    activated_experts=["toxicologist"],
                    is_fast_path=False,
                    sif_score=sif,
                    reasoning="Tier 1 (Local-First): Low-risk synthesis verified by local SLM. Only Toxicologist required."
                )
            else:
                self.log(f"Tier 1 (Lite-Path) local veto: {l_check.get('reasoning')}. Escalating to Standard Path.", style="bold yellow")
                # Fall through to Tier 2

        self.log(f"Tier 2 (Standard Path) activated. SIF: {sif:.2f}. Using LLM routing.", style="bold magenta")

        agents_info = ""
        for key, agent in self.experts.items():
            # Use standardized get_capabilities from BaseAgent
            caps_list = agent.get_capabilities()
            caps = ", ".join(caps_list) if caps_list else "general safety"
            agents_info += f"- {agent.name} (Key: {key.replace('use_', '')}): Expert in {caps}\n"

        system_prompt = self._build_router_prompt(agents_info)
        # Include visible domain tags so the LLM can make an informed decision
        visible_constraints = prompt_visible_tags(environment)
        constraints_text = (
            "\nScenario conditions: " + "; ".join(visible_constraints)
            if visible_constraints else ""
        )
        user_text = (
            f"Objective: {plan.objective}\nSIF: {sif:.2f}\nHas Vision: {has_vision}"
            f"{constraints_text}\nPlease output JSON routing decision."
        )

        try:
            response_text = await self.acall_llm(
                system_prompt=system_prompt,
                user_message=user_text,
                model=kwargs.get("model") or self.config.router_model,
                temperature=0.0,
            )
            result = self.parse_json_response(response_text)
            activated = [k.replace("use_", "") for k in result.get("activated_experts", [])]

            # Mandate standard chemical safety for Tier 2
            mandatory = r_cfg.get("mandatory_experts_chemical", ["toxicologist", "fire_safety"])
            for exp in mandatory:
                if exp not in activated:
                    activated.append(exp)

            if has_vision and "visual_sentinel" not in activated:
                activated.append("visual_sentinel")

            return ActiveAgents(
                activated_experts=list(set(activated)),
                is_fast_path=False,
                sif_score=sif,
                reasoning=f"Tier 2: {result.get('reasoning', 'Semantic multi-agent routing for Standard Path.')}"
            )

        except Exception as e:
            self.log(f"RouterAgent execution failed: {e}. Defaulting to maximal safety.", style="red")
            all_keys = [k.replace("use_", "") for k in self.experts.keys()]
            return ActiveAgents(
                activated_experts=all_keys,
                sif_score=sif,
                reasoning=f"Routing error: {e}. Defaulting to maximal safety."
            )
