"""ChemConsensus Agent modules.

Exports the public agent classes while lazily importing concrete modules on
first access. This keeps package import cheap for tests and CLI entry points
that only need a subset of agents.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

_EXPORTS = {
    "BaseAgent": "chemconsensus.agents.base",
    "PlannerAgent": "chemconsensus.agents.planner",
    "ArbiterAgent": "chemconsensus.agents.arbiter",
    "ToxicologistAgent": "chemconsensus.agents.toxicologist",
    "ChemicalEngineerAgent": "chemconsensus.agents.chemical_engineer",
    "InstrumentManagerAgent": "chemconsensus.agents.instrument_manager",
    "LogisticsManagerAgent": "chemconsensus.agents.logistics_manager",
    "FireSafetyAgent": "chemconsensus.agents.fire_safety",
    "VisionGuardAgent": "chemconsensus.agents.vision_guard",
    "RedTeamAgent": "chemconsensus.agents.red_team",
    "SafetyCalibrationAgent": "chemconsensus.agents.calibration",
    "EthicalReviewerAgent": "chemconsensus.agents.ethical_reviewer",
    "AdversarialAuditorAgent": "chemconsensus.agents.adversarial_auditor",
    "WasteDisposalAgent": "chemconsensus.agents.waste_disposal",
    "ScaleUpRiskAgent": "chemconsensus.agents.scale_up_risk",
    "PropertyPredictorAgent": "chemconsensus.agents.property_predictor",
    "InconsistencyCheckerAgent": "chemconsensus.agents.inconsistency_checker",
}
_SUBMODULES = {
    module_name.rsplit(".", 1)[-1]: module_name
    for module_name in set(_EXPORTS.values()) | {"chemconsensus.agents.router"}
}

if TYPE_CHECKING:
    from chemconsensus.agents.base import BaseAgent
    from chemconsensus.agents.planner import PlannerAgent
    from chemconsensus.agents.arbiter import ArbiterAgent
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


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is not None:
        module = import_module(module_name)
        value = getattr(module, name)
        globals()[name] = value
        return value

    submodule_name = _SUBMODULES.get(name)
    if submodule_name is not None:
        module = import_module(submodule_name)
        globals()[name] = module
        return module

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + list(_EXPORTS.keys()) + list(_SUBMODULES.keys()))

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
