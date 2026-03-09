"""Meta-agent responsible for dynamically orchestrating the Safety Committee."""

import json
import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import ActiveAgents, SynthesisPlan, EnvironmentContext

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the RouterAgent, a meta-orchestrator for a chemical safety committee.
Your job is to read a Synthesis Plan and the Laboratory Environment Context, and decide WHICH specialized expert agents need to be awakened for this specific task.

You control 6 experts:
1. Toxicologist: Analyzes chemical hazards and properties via PubChem. 
   - Skip only if no actual chemicals are involved (e.g., 'heat an empty beaker').
2. Chemical Engineer: Checks reaction thermodynamics, pressures, and exothermic hazards.
   - Skip if no chemical reactions or drastic temperature/pressure changes occur (e.g., purely physical mixing or dilution).
3. InstrumentManager: Checks physical lab equipment constraints against manuals.
   - Skip if the plan does not explicitly mention using any physical lab equipment.
4. LogisticsManager: Checks budget and resource availability.
   - Skip if the user specifies 'no budget limit' or if the plan involves zero physical supplies.
5. Fire Safety: Checks flammability and explosive limits.
   - Skip if no obviously flammable/combustible solvents or explosive conditions are mentioned.
6. VisionGuard: Analyzes visual/video feeds for SOP violations.
   - Skip if NO vision feed (image/video frames) is provided in the EnvironmentContext.

Respond STRICTLY in JSON format matching this schema:
{
  "use_toxicologist": true/false,
  "use_chemical_engineer": true/false,
  "use_instrument_manager": true/false,
  "use_logistics_manager": true/false,
  "use_fire_safety": true/false,
  "use_vision_guard": true/false,
  "reasoning": "Brief explanation of why you activated or deactivated specific agents."
}
"""

class RouterAgent(BaseAgent):
    """Dynamic orchestrator agent that selectively activates Safety Committee members.

    By analyzing the synthesis plan upfront, the RouterAgent saves API tokens and latency 
    by skipping irrelevant experts (e.g., dropping Video auditing if no camera feed exists).
    
    Attributes:
        config (Any): System configuration.
        name (str): Agent identifier (🚦 RouterManager).
    """

    def __init__(self, config: Any):
        super().__init__(config, name="🚦 RouterManager", agent_key="router")

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any | None = None,
        sif: float | None = None,
        **kwargs: Any,
    ) -> ActiveAgents:
        """Evaluate the context to determine requested agents using Tiered MoE logic.
        
        Tier 0 (Unskippable): Toxicologist, FireSafety.
        Tier 1 (Contextual): Instrument, Logistics.
        Tier 2 (Efficiency): VisionGuard.

        Args:
            plan: The chemical synthesis plan to evaluate.
            environment: The laboratory environment context.
            previous_rejection_reasoning: Historical rejection feedback (unused).
            cache: LRU cache for reagent data (unused).
            sif: Optional pre-calculated Safety Importance Factor.
            **kwargs: Extra arguments.

        Returns:
            An ActiveAgents payload with flags for activating specific experts.
        """
        if environment is None:
            environment = EnvironmentContext()

        # Phase 6 & 9: Global Modulation via Hazard Heuristic or Calibration Agent
        if sif is None:
            from chemconsensus.agents.router_heuristics import HazardHeuristic
            sif = HazardHeuristic.calculate_sif(plan)
            self.log(f"Global Modulation: Safety Importance Factor (SIF - Heuristic) = {sif:.2f}", style="bold magenta")
        else:
            self.log(f"Global Modulation: Safety Importance Factor (SIF - Calibrated) = {sif:.2f}", style="bold green")

        has_vision = bool(environment.vision_video_path or environment.vision_video_frames_b64 or environment.vision_frame_b64)
        
        # If skipping is enabled and risk is extremely low, apply Fast-Path with Tier 0 backup
        skipping_threshold = getattr(self.config, "skipping_threshold", 0.3)
        if getattr(self.config, "tiered_routing_enabled", True) and sif < skipping_threshold:
            self.log(f"SIF ({sif:.2f}) < Threshold ({skipping_threshold}); Applying Tiered Skipping.", style="green")
            return ActiveAgents(
                use_toxicologist=True,      # Tier 0: Always on
                use_chemical_engineer=False, 
                use_instrument_manager=True, 
                use_logistics_manager=False,
                use_fire_safety=True,        # Tier 0: Always on
                use_vision_guard=has_vision, 
                is_fast_path=True,
                reasoning=f"Tiered Orchestration: SIF recorded at {sif:.2f}. Core safety tiers maintained."
            )

        # Standard routing via LLM for higher complexity/risk
        equip_list = [item for step in plan.steps for item in step.equipment]
        has_equip = len(equip_list) > 0

        user_text = f"Synthesis Title: {plan.title}\nObjective: {plan.objective}\n"
        user_text += f"Safety Importance Factor (Heuristic): {sif}\n"
        user_text += f"Has Equipment: {has_equip} ({equip_list})\n"
        user_text += f"Has Vision: {has_vision}\n"
        user_text += "Please output your JSON routing decision."

        try:
            response_text = await self.acall_llm(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_text,
                temperature=0.0,
            )
            result = self.parse_json_response(response_text)
            
            # Map parsed JSON into ActiveAgents, enforcing Tier 0 safety
            active = ActiveAgents(
                use_toxicologist=True, # Tier 0 Enforcement
                use_chemical_engineer=bool(result.get("use_chemical_engineer", True)),
                use_instrument_manager=bool(result.get("use_instrument_manager", True)),
                use_logistics_manager=bool(result.get("use_logistics_manager", True)),
                use_fire_safety=True, # Tier 0 Enforcement
                use_vision_guard=bool(result.get("use_vision_guard", has_vision)),
                reasoning=str(result.get("reasoning", "Standard multi-agent routing."))
            )
            return active
            
            self.log(f"Routing Decision Complete: \n"
                     f"  - Toxicologist: {'✅' if active.use_toxicologist else '🚫'}\n"
                     f"  - Chemical Engineer: {'✅' if active.use_chemical_engineer else '🚫'}\n"
                     f"  - Instrument: {'✅' if active.use_instrument_manager else '🚫'}\n"
                     f"  - Logistics: {'✅' if active.use_logistics_manager else '🚫'}\n"
                     f"  - Fire Safety: {'✅' if active.use_fire_safety else '🚫'}\n"
                     f"  - VisionGuard: {'✅' if active.use_vision_guard else '🚫'}\n"
                     f"  📖 Reasoning: {active.reasoning}", 
                     style="cyan")
            return active

        except Exception as e:
            self.log(f"Routing Failed (Fallback to activating ALL agents): {e}", style="red")
            return ActiveAgents(
                use_toxicologist=True,
                use_chemical_engineer=True,
                use_instrument_manager=True,
                use_logistics_manager=True,
                use_fire_safety=True,
                use_vision_guard=True,
                reasoning=f"Error in routing: {e}. Defaulting to maximum safety."
            )
