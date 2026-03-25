"""ChemConsensus Agent modules.

All 14 registered agents are exported here.  The AgentRegistry
(agents/registry.py) is the authoritative source for runtime instantiation;
this module provides convenient imports for external consumers and type
checkers.

Committee structure:
- 13 agents run in parallel during the safety review round.
- 1 meta-agent (InconsistencyCheckerAgent, IS_META_AGENT=True) runs
  serially after the parallel round to cross-examine reports before
  arbitration.
"""

from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.agents.arbiter import ArbiterAgent

# Parallel committee members (13)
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

# Serial meta-agent (post-committee, IS_META_AGENT=True)
from chemconsensus.agents.inconsistency_checker import InconsistencyCheckerAgent

__all__ = [
    # Infrastructure
    "BaseAgent",
    "PlannerAgent",
    "ArbiterAgent",
    # Parallel committee
    "ToxicologistAgent",
    "ChemicalEngineerAgent",
    "InstrumentManagerAgent",
    "LogisticsManagerAgent",
    "FireSafetyAgent",
    "VisionGuardAgent",
    "RedTeamAgent",
    "SafetyCalibrationAgent",
    "EthicalReviewerAgent",
    "AdversarialAuditorAgent",
    "WasteDisposalAgent",
    "ScaleUpRiskAgent",
    "PropertyPredictorAgent",
    # Serial meta-agent
    "InconsistencyCheckerAgent",
]
