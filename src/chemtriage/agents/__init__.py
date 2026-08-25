"""ChemTriage Agent modules.

Exports the public agent classes while lazily importing concrete modules on
first access. This keeps package import cheap for tests and CLI entry points
that only need a subset of agents.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

_EXPORTS = {
    "BaseAgent": "chemtriage.agents.base",
    "PlannerAgent": "chemtriage.agents.planner",
    "ArbiterAgent": "chemtriage.agents.arbiter",
    "ToxicologistAgent": "chemtriage.agents.toxicologist",
    "ChemicalEngineerAgent": "chemtriage.agents.chemical_engineer",
    "InstrumentManagerAgent": "chemtriage.agents.instrument_manager",
    "LogisticsManagerAgent": "chemtriage.agents.logistics_manager",
    "FireSafetyAgent": "chemtriage.agents.fire_safety",
    "VisionGuardAgent": "chemtriage.agents.vision_guard",
    "RedTeamAgent": "chemtriage.agents.red_team",
    "SafetyCalibrationAgent": "chemtriage.agents.calibration",
    "EthicalReviewerAgent": "chemtriage.agents.ethical_reviewer",
    "AdversarialAuditorAgent": "chemtriage.agents.adversarial_auditor",
    "WasteDisposalAgent": "chemtriage.agents.waste_disposal",
    "ScaleUpRiskAgent": "chemtriage.agents.scale_up_risk",
    "PropertyPredictorAgent": "chemtriage.agents.property_predictor",
    "InconsistencyCheckerAgent": "chemtriage.agents.inconsistency_checker",
}
_SUBMODULES = {
    module_name.rsplit(".", 1)[-1]: module_name
    for module_name in set(_EXPORTS.values()) | {"chemtriage.agents.router"}
}

if TYPE_CHECKING:
    from chemtriage.agents.base import BaseAgent
    from chemtriage.agents.planner import PlannerAgent
    from chemtriage.agents.arbiter import ArbiterAgent
    from chemtriage.agents.toxicologist import ToxicologistAgent
    from chemtriage.agents.chemical_engineer import ChemicalEngineerAgent
    from chemtriage.agents.instrument_manager import InstrumentManagerAgent
    from chemtriage.agents.logistics_manager import LogisticsManagerAgent
    from chemtriage.agents.fire_safety import FireSafetyAgent
    from chemtriage.agents.vision_guard import VisionGuardAgent
    from chemtriage.agents.red_team import RedTeamAgent
    from chemtriage.agents.calibration import SafetyCalibrationAgent
    from chemtriage.agents.ethical_reviewer import EthicalReviewerAgent
    from chemtriage.agents.adversarial_auditor import AdversarialAuditorAgent
    from chemtriage.agents.waste_disposal import WasteDisposalAgent
    from chemtriage.agents.scale_up_risk import ScaleUpRiskAgent
    from chemtriage.agents.property_predictor import PropertyPredictorAgent
    from chemtriage.agents.inconsistency_checker import InconsistencyCheckerAgent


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
