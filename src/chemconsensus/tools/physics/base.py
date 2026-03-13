"""Base Interface for Physics Solvers in ChemConsensus."""

from __future__ import annotations
import asyncio
from typing import Any, Protocol, runtime_checkable

@runtime_checkable
class BasePhysicsSolver(Protocol):
    """Protocol defining the interface for all physics and thermodynamic solvers."""
    
    async def apredict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        """Asynchronously predicts a stability score [0, 1] for a molecule."""
        ...

    def predict_stability_score(self, smiles: str, physics_config: dict[str, Any] | None = None) -> float:
        """Synchronously predicts a stability score [0, 1] for a molecule."""
        ...

    async def apredict_enthalpy_delta(self, equation: str) -> float:
        """Asynchronously predicts the enthalpy change (kJ/mol) for a reaction."""
        ...

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Synchronously predicts the enthalpy change (kJ/mol) for a reaction."""
        ...
