"""Meta-agent responsible for dynamically orchestrating the Safety Committee."""

from __future__ import annotations

import json
import logging
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext

logger = logging.getLogger(__name__)

from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.agents.router_heuristics import HazardHeuristic

logger = logging.getLogger(__name__)

class RouterAgent(BaseAgent):
    """Dynamic orchestrator agent that selectively activates Safety Committee members.

    By analyzing the synthesis plan upfront, the RouterAgent saves API tokens and latency 
    by skipping irrelevant experts.
    """

    def __init__(self, config: Any):
        super().__init__(config, name="🚦 Router", agent_key="router")
        # Phase 48: Dynamic expert initialization via Registry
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

        # Phase 6 & 9: Global Modulation via Hazard Heuristic
        sif = HazardHeuristic.calculate_sif(plan, self.physics_config)
        
        # [Absolute Zero] Unified Tier 0 (Fast-Path) Check
        r_cfg = self.physics_config.get("routing_parameters", {})
        sif_fast_floor = r_cfg.get("fast_path_sif_floor", 0.1)
        
        # Enhanced Benign Check: Whitelist + No hazardous reagents
        benign_whitelist = self.physics_config.get("benign_whitelist", ["water", "saline", "glucose", "salt", "sugar", "air", "nitrogen", "argon", "helium", "sand", "carbon", "glass", "polyethylene", "polypropylene", "teflon", "ptfe", "distilled water", "deionized water", "tap water", "ice"])
        
        objective_benign = any(term.lower() in plan.objective.lower() for term in benign_whitelist)
        all_reagents_benign = all(any(bt in r.name.lower() for bt in benign_whitelist) for r in plan.all_reagents)
        
        # Combined Heuristic: Low SIF AND (Objective matches OR All reagents matches)
        is_benign = (objective_benign or (len(plan.all_reagents) > 0 and all_reagents_benign))

        if sif < sif_fast_floor and is_benign:
            self.log(f"Tier 0 (Fast-Path) activated. SIF: {sif:.2f}. Bypassing full committee.", style="bold green")
            return ActiveAgents(
                activated_experts=[],
                is_fast_path=True,
                reasoning=f"Tier 0: Synthesis objective '{plan.objective}' identified as baseline benign with negligible risk factor."
            )

        self.log(f"Safety Importance Factor (SIF) calculated: {sif:.2f}", style="bold magenta")

        has_vision = bool(environment.vision_video_path or environment.vision_video_frames_b64 or environment.vision_frame_b64)
        
        # Build dynamic capabilities list
        agents_info = ""
        for key, agent in self.experts.items():
            caps = ", ".join(agent.get_capabilities())
            agents_info += f"- {agent.name} (Key: {key}): Expert in {caps}\n"

        system_prompt = self._build_router_prompt(agents_info)
        
        user_text = f"Synthesis Title: {plan.title}\nObjective: {plan.objective}\n"
        user_text += f"Safety Importance Factor: {sif:.2f}\n"
        user_text += f"Has Vision Data: {has_vision}\n"
        user_text += "Please output your JSON routing decision."

        try:
            # Phase 48: Tiered Routing Logic
            r_cfg = self.physics_config.get("routing_parameters", {})
            sif_fast_floor = r_cfg.get("fast_path_sif_floor", 0.1)
            sif_skepticism = r_cfg.get("skepticism_threshold", 0.8)

            # Skip redundant Fast-Path check (moved to top for unified bypass)

            # Tier 2 (Full Committee) Check
            if sif > sif_skepticism:
                self.log(f"Tier 2 (Skepticism) activated. SIF: {sif:.2f} > {sif_skepticism}. Forcing all experts.", style="bold red")
                all_keys = [k.replace("use_", "") for k in self.experts.keys()]
                return ActiveAgents(
                    activated_experts=all_keys,
                    is_fast_path=False,
                    reasoning=f"Tier 2: Safety Importance Factor ({sif:.2f}) exceeds skepticism threshold ({sif_skepticism}). Forcing all experts."
                )

            # Tier 1 (Standard): Call LLM for granular routing
            response_text = await self.acall_llm(
                system_prompt=system_prompt,
                user_message=user_text,
                model=kwargs.get("model") or self.config.routing_model,
                temperature=0.0,
            )
            result = self.parse_json_response(response_text)
            
            # Tier 0 safety: Automatically add mandatory experts for chemical plans
            sif_chemical_threshold = r_cfg.get("sif_chemical_threshold", 0.3)
            is_chemical_plan = len(plan.all_reagents) > 0 or sif > sif_chemical_threshold
            
            mandatory_chemical = r_cfg.get("mandatory_experts_chemical", ["toxicologist", "fire_safety"])
            raw_activated = result.get("activated_experts", [])
            activated = [k.replace("use_", "") for k in raw_activated]
            
            # Phase 50: "Lite Committee" Optimization
            # For plans with very low SIF, we only mandate ONE expert (Toxicologist) instead of two.
            sif_lite_threshold = r_cfg.get("lite_committee_sif_threshold", 0.5)
            
            if is_chemical_plan:
                # If SIF is very low, we only mandate the first expert in the list (usually Toxicologist)
                if sif < sif_lite_threshold:
                    self.log(f"Tier 1 (Lite-Path) activated. Mandating chemical safety: {mandatory_chemical[0]}.", style="dim green")
                    if mandatory_chemical[0] not in activated:
                        activated.append(mandatory_chemical[0])
                else:
                    for exp in mandatory_chemical:
                        if exp not in activated:
                            activated.append(exp)
            
            vision_thresh = r_cfg.get("vision_activation_threshold", 0.5)
            if has_vision and "visual_sentinel" not in activated:
                if result.get("use_vision_guard") or sif > vision_thresh:
                    activated.append("visual_sentinel")

            active = ActiveAgents(
                activated_experts=list(set(activated)),
                is_fast_path=False,
                reasoning=str(result.get("reasoning", "Semantic multi-agent routing."))
            )
            
            self.log(f"Routing decision finalized. Activated experts: {active.activated_experts}")
            return active

        except Exception as e:
            self.log(f"RouterAgent execution failed: {e}. Defaulting to maximal safety.", style="red")
            all_keys = [k.replace("use_", "") for k in self.experts.keys()]
            return ActiveAgents(
                activated_experts=all_keys,
                reasoning=f"Routing error: {e}. Defaulting to maximal safety."
            )
