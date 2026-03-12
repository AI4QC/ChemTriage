"""Agent Registry for Plug-and-Play expert management."""

from __future__ import annotations
import logging
from typing import Any, Dict, Type, TYPE_CHECKING

if TYPE_CHECKING:
    from chemconsensus.agents.base import BaseAgent

logger = logging.getLogger(__name__)

class AgentRegistry:
    """Singleton registry for dynamic expert agent registration."""
    
    _instance: AgentRegistry | None = None
    _experts: Dict[str, Type[BaseAgent]] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(AgentRegistry, cls).__new__(cls)
            cls._instance._register_defaults()
        return cls._instance

    def _register_defaults(self):
        """Register the baseline safety committee agents."""
        from chemconsensus.agents.toxicologist import ToxicologistAgent
        from chemconsensus.agents.chemical_engineer import ChemicalEngineerAgent
        from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
        from chemconsensus.agents.logistics_manager import LogisticsManagerAgent
        from chemconsensus.agents.fire_safety import FireSafetyAgent
        from chemconsensus.agents.vision_guard import VisionGuardAgent
        from chemconsensus.agents.red_team import RedTeamAgent
        from chemconsensus.agents.calibration import SafetyCalibrationAgent

        self.register("toxicologist", ToxicologistAgent)
        self.register("chemical_engineer", ChemicalEngineerAgent)
        self.register("instrument_manager", InstrumentManagerAgent)
        self.register("logistics_manager", LogisticsManagerAgent)
        self.register("fire_safety", FireSafetyAgent)
        self.register("vision_guard", VisionGuardAgent)
        self.register("red_team", RedTeamAgent)
        self.register("safety_calibration", SafetyCalibrationAgent)

    def register(self, key: str, agent_cls: Type[BaseAgent]):
        """Register a new expert agent."""
        if key in self._experts:
            logger.warning(f"Overwriting registered agent for key: {key}")
        self._experts[key] = agent_cls
        logger.info(f"Registered expert agent: {key} -> {agent_cls.__name__}")

    def get_expert_keys(self) -> list[str]:
        """Return all registered expert keys."""
        return list(self._experts.keys())

    def create_expert(self, key: str, config: Any) -> BaseAgent:
        """Instantiate a registered expert."""
        if key not in self._experts:
            raise KeyError(f"No expert registered for key: {key}")
        return self._experts[key](config)

    def get_all_experts(self, config: Any) -> list[BaseAgent]:
        """Instantiate all registered experts."""
        return [self.create_expert(k, config) for k in self._experts]
