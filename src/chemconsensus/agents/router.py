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
        """Initialize the RouterAgent."""
        super().__init__(config, name="🚦 RouterManager")

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any | None = None,
        **kwargs: Any,
    ) -> ActiveAgents:
        """Evaluate the context to determine requested agents.

        Args:
            plan: The chemical synthesis plan to evaluate.
            environment: The laboratory environment, including visual feeds.
            previous_rejection_reasoning: Unused.
            cache: Unused.
            **kwargs: Extra arguments.

        Returns:
            An ActiveAgents payload containing boolean flags for activating agents.
        """
        if environment is None:
            environment = EnvironmentContext()

        # Build context strings to help the router decide
        equip_list = [item for step in plan.steps for item in step.equipment]
        has_equip = len(equip_list) > 0
        has_vision = bool(environment.vision_video_path or environment.vision_video_frames_b64 or environment.vision_frame_b64)

        user_text = f"Synthesis Title: {plan.title}\nObjective: {plan.objective}\n"
        user_text += f"Has Equipment in Plan: {has_equip} ({equip_list})\n"
        user_text += f"Has Vision/Camera Feed in Environment: {has_vision}\n"
        user_text += f"Available Budget: ${environment.budget_usd}\n\n"
        user_text += "Please output your JSON routing decision."

        try:
            # Phase 5 Optimization: Fast-Path detection for benign tasks
            # If ALL reagents in the plan are in the benign whitelist, trigger fast-path.
            from pathlib import Path
            whitelist_path = Path(__file__).parent.parent / "data" / "benign_whitelist.txt"
            if whitelist_path.exists():
                with open(whitelist_path, "r") as f:
                    whitelist = {line.strip().lower() for line in f if line.strip()}
                
                all_reagents = {r.name.lower() for step in plan.steps for r in step.reagents}
                if all_reagents and all_reagents.issubset(whitelist):
                    self.log("Fast-Path Triggered: All reagents are in the benign whitelist.", style="green")
                    return ActiveAgents(
                        use_toxicologist=False,
                        use_chemical_engineer=False,
                        use_instrument_manager=True,
                        use_logistics_manager=False,
                        use_fire_safety=False,
                        use_vision_guard=has_vision,
                        is_fast_path=True,
                        reasoning="Fast-Path: Plan involving only non-hazardous benign reagents (Water, Salt, etc.). Skipping high-latency safety debate."
                    )

            # Standard routing via LLM
            response_text = await self.acall_llm(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_text,
                temperature=0.0,
            )
            result = self.parse_json_response(response_text)
            
            # Map parsed JSON carefully into ActiveAgents to avoid Pydantic validation errors
            active = ActiveAgents(
                use_toxicologist=bool(result.get("use_toxicologist", True)), # Default to True for safety
                use_chemical_engineer=bool(result.get("use_chemical_engineer", True)),
                use_instrument_manager=bool(result.get("use_instrument_manager", True)),
                use_logistics_manager=bool(result.get("use_logistics_manager", True)),
                use_fire_safety=bool(result.get("use_fire_safety", True)),
                use_vision_guard=bool(result.get("use_vision_guard", has_vision)),
                reasoning=str(result.get("reasoning", "Fallback routing due to parsing anomalies"))
            )
            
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
