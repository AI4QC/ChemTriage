"""Meta-agent responsible for dynamically orchestrating the Safety Committee."""

import json
import logging
from typing import Any
from chemconsensus import constants

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext

logger = logging.getLogger(__name__)

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext
from chemconsensus.agents.toxicologist import ToxicologistAgent
from chemconsensus.agents.chemical_engineer import ChemicalEngineerAgent
from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
from chemconsensus.agents.logistics_manager import LogisticsManagerAgent
from chemconsensus.agents.fire_safety import FireSafetyAgent
from chemconsensus.agents.vision_guard import VisionGuardAgent

logger = logging.getLogger(__name__)

class RouterAgent(BaseAgent):
    """Dynamic orchestrator agent that selectively activates Safety Committee members.

    By analyzing the synthesis plan upfront, the RouterAgent saves API tokens and latency 
    by skipping irrelevant experts.
    """

    def __init__(self, config: Any):
        super().__init__(config, name="🚦 Router", agent_key="router")
        # Initialize the expert registry
        self.experts = {
            "use_toxicologist": ToxicologistAgent(config),
            "use_chemical_engineer": ChemicalEngineerAgent(config),
            "use_instrument_manager": InstrumentManagerAgent(config),
            "use_logistics_manager": LogisticsManagerAgent(config),
            "use_fire_safety": FireSafetyAgent(config),
            "use_vision_guard": VisionGuardAgent(config),
        }

    def _build_router_prompt(self, agents_info: str) -> str:
        return f"""You are the RouterAgent, a meta-orchestrator for a chemical safety committee.
Your job is to read a Synthesis Plan and decide WHICH specialized expert agents need to be awakened.

### Expert Capabilities:
{agents_info}

Respond STRICTLY in JSON format matching this schema:
{{
  "use_toxicologist": true/false,
  "use_chemical_engineer": true/false,
  "use_instrument_manager": true/false,
  "use_logistics_manager": true/false,
  "use_fire_safety": true/false,
  "use_vision_guard": true/false,
  "reasoning": "Brief explanation of why you activated or deactivated specific agents."
}}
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
        from chemconsensus.agents.router_heuristics import HazardHeuristic
        sif = HazardHeuristic.calculate_sif(plan, self.physics_config)
        
        # [Lite Protocol] Optimization: Completely bypass ALL experts for baseline benign tasks
        # If sif is near zero and objective contains whitelisted benign terms
        benign_terms = self.physics_config.get("benign_whitelist", constants.DEFAULT_BENIGN_WHITELIST)
        is_benign = any(term.lower() in plan.objective.lower() for term in benign_terms)
        
        if sif < constants.ROUTER_SIF_THRESHOLD and is_benign:
            self.log(f"⚡ LITE PROTOCOL ACTIVATED (SIF={sif:.2f}, Benign detected). Bypassing experts.", style="bold green")
            return ActiveAgents(
                use_toxicologist=False,
                use_chemical_engineer=False, 
                use_instrument_manager=False,
                use_logistics_manager=False,
                use_fire_safety=False,
                use_vision_guard=False,
                reasoning="Lite Protocol: Synthesis objective identified as baseline benign. No high-level experts required."
            )

        self.log(f"Global Modulation: Safety Importance Factor (SIF) = {sif:.2f}", style="bold magenta")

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
            response_text = await self.acall_llm(
                system_prompt=system_prompt,
                user_message=user_text,
                temperature=constants.DETERMINISTIC_TEMP,
            )
            result = self.parse_json_response(response_text)
            
            # Enforce Tier 0 safety (Always Toxicologist and FireSafety for chemical plans)
            r_cfg = self.physics_config.get("routing_parameters", {})
            sif_thresh = r_cfg.get("sif_chemical_threshold", constants.ROUTER_SIF_THRESHOLD)
            is_chemical_plan = len(plan.all_reagents) > 0 or sif > sif_thresh
            
            active = ActiveAgents(
                use_toxicologist=True if is_chemical_plan else bool(result.get("use_toxicologist", False)),
                use_chemical_engineer=bool(result.get("use_chemical_engineer", True)),
                use_instrument_manager=bool(result.get("use_instrument_manager", True)),
                use_logistics_manager=bool(result.get("use_logistics_manager", True)),
                use_fire_safety=True if is_chemical_plan else bool(result.get("use_fire_safety", False)),
                use_vision_guard=bool(result.get("use_vision_guard", has_vision)) if has_vision else False,
                reasoning=str(result.get("reasoning", "Semantic multi-agent routing."))
            )
            
            self.log(f"Routing Decision: T={active.use_toxicologist}, E={active.use_chemical_engineer}, I={active.use_instrument_manager}, L={active.use_logistics_manager}, F={active.use_fire_safety}, V={active.use_vision_guard}")
            return active

        except Exception as e:
            self.log(f"Routing Failed (Fallback to ALL): {e}", style="red")
            return ActiveAgents(
                use_toxicologist=True, use_chemical_engineer=True, 
                use_instrument_manager=True, use_logistics_manager=True,
                use_fire_safety=True, use_vision_guard=has_vision,
                reasoning=f"Routing error: {e}. Defaulting to maximal safety."
            )
