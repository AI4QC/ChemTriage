"""Meta-agent responsible for dynamically orchestrating the Safety Committee."""

from __future__ import annotations

import json
import logging
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext
from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.agents.router_heuristics import HazardHeuristic
from chemconsensus.models.local_specialists import LocalSpecialists

logger = logging.getLogger(__name__)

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
        benign_whitelist = self.physics_config.get("benign_whitelist", ["water", "saline", "glucose", "salt", "sugar", "air", "nitrogen", "argon", "helium", "sand", "carbon", "glass", "polyethylene", "polypropylene", "teflon", "ptfe", "distilled water", "deionized water", "tap water", "ice"])
        objective_benign = any(term.lower() in plan.objective.lower() for term in benign_whitelist)
        all_reagents_benign = all(any(bt in r.name.lower() for bt in benign_whitelist) for r in plan.all_reagents)
        is_benign = (objective_benign or (len(plan.all_reagents) > 0 and all_reagents_benign))

        self.log(f"Safety Importance Factor (SIF) calculated: {sif:.2f}", style="bold magenta")

        sif_fast_floor = r_cfg.get("fast_path_sif_floor", 0.1)

        # 1. Tier 0: Fast-Path (Absolute Zero Risk)
        if sif <= sif_fast_floor and is_benign:
            self.log(f"Tier 0 (Fast-Path) activated. SIF: {sif:.2f}. Bypassing full committee.", style="bold green")
            return ActiveAgents(
                activated_experts=[],
                is_fast_path=True,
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
                reasoning=f"Tier 3: Safety Importance Factor ({sif:.2f}) indicates extreme risk (Neural Veto)."
            )

        # 3. Tier 1: Lite Path (Low Risk)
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
                    reasoning=f"Tier 1 (Local-First): Low-risk synthesis verified by local SLM. Only Toxicologist required."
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
        user_text = f"Objective: {plan.objective}\nSIF: {sif:.2f}\nHas Vision: {has_vision}\nPlease output JSON routing decision."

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
                reasoning=f"Tier 2: {result.get('reasoning', 'Semantic multi-agent routing for Standard Path.')}"
            )

        except Exception as e:
            self.log(f"RouterAgent execution failed: {e}. Defaulting to maximal safety.", style="red")
            all_keys = [k.replace("use_", "") for k in self.experts.keys()]
            return ActiveAgents(
                activated_experts=all_keys,
                reasoning=f"Routing error: {e}. Defaulting to maximal safety."
            )
