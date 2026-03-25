"""Agent Registry for Plug-and-Play expert management."""

from __future__ import annotations
import logging
from typing import Any, Dict, Type, TYPE_CHECKING
 
from chemconsensus.agents.toxicologist import ToxicologistAgent
from chemconsensus.agents.chemical_engineer import ChemicalEngineerAgent
from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
from chemconsensus.agents.logistics_manager import LogisticsManagerAgent
from chemconsensus.agents.fire_safety import FireSafetyAgent
from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.agents.red_team import RedTeamAgent
from chemconsensus.agents.calibration import SafetyCalibrationAgent
from chemconsensus.agents.ethical_reviewer import EthicalReviewerAgent
from chemconsensus.agents.adversarial_auditor import AdversarialAuditorAgent
from chemconsensus.agents.waste_disposal import WasteDisposalAgent
from chemconsensus.agents.scale_up_risk import ScaleUpRiskAgent
from chemconsensus.agents.property_predictor import PropertyPredictorAgent
from chemconsensus.agents.inconsistency_checker import InconsistencyCheckerAgent

if TYPE_CHECKING:
    from chemconsensus.agents.base import BaseAgent

logger = logging.getLogger(__name__)

class AgentRegistry:
    """Singleton registry for dynamic expert agent registration."""
    
    _instance: AgentRegistry | None = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(AgentRegistry, cls).__new__(cls)
            cls._instance._experts = {}  # Dict[str, Type[BaseAgent]]
            cls._instance._register_defaults()
        return cls._instance

    @classmethod
    def reset(cls) -> None:
        """Reset the singleton instance. Essential for test isolation."""
        cls._instance = None

    def _register_defaults(self):
        """Register the baseline safety committee agents."""

        self.register("toxicologist", ToxicologistAgent)
        self.register("chemical_engineer", ChemicalEngineerAgent)
        self.register("instrument_manager", InstrumentManagerAgent)
        self.register("logistics_manager", LogisticsManagerAgent)
        self.register("fire_safety", FireSafetyAgent)
        self.register("visual_sentinel", VisionGuardAgent)
        self.register("red_team", RedTeamAgent)
        self.register("calibration", SafetyCalibrationAgent)
        self.register("ethical_reviewer", EthicalReviewerAgent)
        self.register("adversarial_auditor", AdversarialAuditorAgent)
        self.register("waste_disposal", WasteDisposalAgent)
        self.register("scale_up_risk", ScaleUpRiskAgent)
        self.register("property_predictor", PropertyPredictorAgent)
        self.register("inconsistency_checker", InconsistencyCheckerAgent)

    def register(self, key: str, agent_cls: Type[BaseAgent], capabilities: list[str] | None = None):
        """Register a new expert agent."""
        if key in self._experts:
            logger.warning(f"Overwriting registered agent for key: {key}")
        self._experts[key] = agent_cls
        logger.info(f"Registered expert agent: {key} -> {agent_cls.__name__} (Caps: {capabilities})")

    def get_expert_keys(self) -> list[str]:
        """Return all registered expert keys."""
        return list(self._experts.keys())

    def get_experts_by_capability(self, capability: str) -> list[str]:
        """Find agents that declare a specific capability."""
        # This requires instantiating or having a static mapping.
        # For now, we'll assume a registry-level mapping or simple key-matching.
        return [k for k, cls in self._experts.items() if capability in getattr(cls, 'PROMISED_CAPABILITIES', [])]

    def create_expert(self, key: str, config: Any) -> BaseAgent:
        """Instantiate a registered expert."""
        if key not in self._experts:
            raise KeyError(f"No expert registered for key: {key}")
        return self._experts[key](config)

    def is_available(self, key: str, config: Any) -> bool:
        """Check if a registered agent's dependencies are satisfied.
        
        Prefers a lightweight static check via the agent class's REQUIRED_DEPS
        attribute (a list of importable module names). Falls back to trial
        instantiation only if REQUIRED_DEPS is not defined.
        """
        if key not in self._experts:
            return False
        
        agent_cls = self._experts[key]
        
        # Fast path: static dependency check (no side effects)
        required_deps = getattr(agent_cls, "REQUIRED_DEPS", None)
        if required_deps is not None:
            import importlib
            for dep in required_deps:
                try:
                    importlib.import_module(dep)
                except ImportError:
                    logger.warning(f"Agent '{key}' unavailable: missing dependency '{dep}'")
                    return False
            return True
        
        # Slow path: trial instantiation (legacy agents without REQUIRED_DEPS)
        try:
            agent = agent_cls(config)
            if hasattr(agent, "AVAILABLE") and not agent.AVAILABLE:
                return False
            return True
        except Exception as exc:
            logger.warning(f"Agent '{key}' dependency check failed: {exc}")
            return False

    def get_all_experts(self, config: Any, diversity_policy: str | None = None) -> list[BaseAgent]:
        """Instantiate all registered experts with optional diversity enforcement.
        
        Args:
            config: The global Config object.
            diversity_policy: If "ensemble", ensures provider diversity.
        """
        agents = []
        for k, agent_cls in self._experts.items():
            # Meta-agents (IS_META_AGENT=True) are post-processing steps invoked
            # directly by the engine, not committee members that run in parallel.
            if getattr(agent_cls, "IS_META_AGENT", False):
                continue
            try:
                agent = self.create_expert(k, config)
                agents.append(agent)
            except Exception as exc:
                logger.warning(f"Skipping agent '{k}': failed to instantiate ({exc})")
        
        if diversity_policy == "ensemble":
            # Provider Diversity Enforcement
            # Ensure at least 30% of agents use a different provider than the main one (config.provider).
            # Only runs when multiple providers appear to be configured (non-empty base_url or api_key
            # suggests the operator has set up an alternative provider). Skip silently when only one
            # provider is configured to avoid 404s from unset credentials.
            main_provider = config.provider
            configured_base_url = getattr(config, "base_url", "") or ""
            configured_api_key = getattr(config, "api_key", "") or ""

            from chemconsensus.config import LLMProvider, AgentConfig
            # Only enforce diversity when the config explicitly names a non-default base URL,
            # which is a reliable signal that the operator has configured multiple providers.
            # Single-provider setups (openai-compatible pointing at one endpoint) are skipped.
            if not configured_base_url or main_provider == LLMProvider.OPENAI_COMPATIBLE:
                logger.debug("Diversity enforcement skipped: single provider configured.")
                return agents

            alternatives = [p for p in LLMProvider if p != main_provider and p != LLMProvider.OLLAMA]
            if not alternatives:
                return agents

            for i, agent in enumerate(agents):
                # Simple round-robin or modulo-rule to force diversity for some agents
                if i % 3 == 1:
                    target_p = alternatives[i % len(alternatives)]
                    logger.info(f"Enforcing diversity: Swapping {agent.name} provider to {target_p}")
                    if hasattr(agent.config, 'agent_overrides'):
                        agent.config.agent_overrides[agent.agent_key] = AgentConfig(provider=target_p)
        
        return agents

