"""Registry for Physics Solvers in ChemConsensus."""

from __future__ import annotations
import logging
from typing import Any
from chemconsensus.config import Config
from chemconsensus.tools.physics.base import BasePhysicsSolver
from chemconsensus.tools.physics.heuristic import HeuristicSolver
from chemconsensus.tools.physics.xtb import XTBSolver
from chemconsensus.tools.physics.ase import ASESolver

logger = logging.getLogger(__name__)

class PhysicsRegistry:
    """Manages and provides access to various physics solvers."""

    def __init__(self, config: Config, physics_config: dict[str, Any] | None = None):
        self.config = config
        self.physics_config = physics_config or {}
        self.solvers: dict[str, BasePhysicsSolver] = {
            "heuristic": HeuristicSolver(self.physics_config),
            "xtb": XTBSolver(self.physics_config),
            "ase": ASESolver(self.config)
        }

    def get_solver(self, fidelity: str | None = None) -> BasePhysicsSolver:
        """Return the solver matching the requested fidelity level."""
        fid = fidelity or (self.config.physics_fidelity if hasattr(self.config, "physics_fidelity") else "heuristic")
        solver = self.solvers.get(fid)
        if not solver:
            logger.warning(f"Physics fidelity '{fid}' not found. Falling back to heuristic.")
            return self.solvers["heuristic"]
        return solver

    def get_engine(self, name: str | None = None) -> BasePhysicsSolver:
        """Shim for legacy EngineRegistry.get_engine."""
        return self.get_solver(fidelity=name)
