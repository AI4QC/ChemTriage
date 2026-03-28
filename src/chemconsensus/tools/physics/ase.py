"""ASE-based Physics Solver for ChemConsensus.

Provides a unified interface to the Atomic Simulation Environment (ASE),
allowing any ASE-compatible calculator (MACE, ANI, xTB-python, EMT, DFT codes)
to serve as the physics backend for stability and enthalpy predictions.

Design rationale (per advisor): "We just need one port — ASE. ASE can hook into
DFT, xTB, MLFF on its own. This aligns us with mainstream computational chemistry."
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from typing import Any

from chemconsensus.tools.physics.base import BasePhysicsSolver
from chemconsensus.errors import failure_registry, FailureEvent

try:
    from rdkit import Chem
    from rdkit.Chem import AllChem, Descriptors
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    AllChem = None
    Descriptors = None

try:
    from ase import Atoms
    from ase.optimize import BFGS
    ASE_AVAILABLE = True
except ImportError:
    ASE_AVAILABLE = False
    Atoms = None  # type: ignore[assignment,misc]

logger = logging.getLogger(__name__)

# Conversion factor: ASE uses eV internally, ChemConsensus protocol expects kJ/mol.
_EV_TO_KJ_MOL = 96.485


def _resolve_calculator(name: str, kwargs: dict[str, Any] | None = None):
    """Instantiate an ASE Calculator by name.

    Supported calculators (each requires its own pip install):
        "mace_mp"  – MACE-MP foundation model  (pip install mace-torch)
        "ani2x"    – ANI-2x neural potential   (pip install torchani)
        "xtb"      – GFN2-xTB via xtb-python   (pip install xtb)
        "emt"      – Effective Medium Theory     (built into ASE, metals only)

    Returns None if the requested calculator cannot be imported.
    """
    kwargs = kwargs or {}
    name_lower = name.lower().replace("-", "_")

    if name_lower == "mace_mp":
        try:
            from mace.calculators import mace_mp
            return mace_mp(**kwargs)
        except Exception as exc:
            logger.warning("MACE calculator requested but import failed: %s", exc)
            failure_registry.record(FailureEvent(
                module="ase", function="_resolve_calculator[mace_mp]",
                error_type=type(exc).__name__, message=str(exc),
                fallback_used="return None",
            ))
            return None

    if name_lower == "ani2x":
        try:
            import torchani
            return torchani.models.ANI2x().ase()
        except Exception as exc:
            logger.warning("ANI-2x calculator requested but import failed: %s", exc)
            failure_registry.record(FailureEvent(
                module="ase", function="_resolve_calculator[ani2x]",
                error_type=type(exc).__name__, message=str(exc),
                fallback_used="return None",
            ))
            return None

    if name_lower == "xtb":
        try:
            from xtb.ase.calculator import XTB
            return XTB(**kwargs)
        except Exception as exc:
            logger.warning("xTB-python calculator requested but import failed: %s", exc)
            failure_registry.record(FailureEvent(
                module="ase", function="_resolve_calculator[xtb]",
                error_type=type(exc).__name__, message=str(exc),
                fallback_used="return None",
            ))
            return None

    if name_lower == "emt":
        try:
            from ase.calculators.emt import EMT
            return EMT()
        except Exception as exc:
            logger.warning("EMT calculator import failed: %s", exc)
            failure_registry.record(FailureEvent(
                module="ase", function="_resolve_calculator[emt]",
                error_type=type(exc).__name__, message=str(exc),
                fallback_used="return None",
            ))
            return None

    logger.warning("Unknown ASE calculator name: '%s'", name)
    return None


def _smiles_to_atoms(smiles: str) -> Atoms | None:
    """Convert a SMILES string to an ASE Atoms object via RDKit 3D embedding.

    Pipeline: SMILES → RDKit Mol → AddHs → ETKDGv3 embed → MMFF pre-opt → ASE Atoms.
    This reuses the proven 3D embedding approach from XTBSolver.
    """
    if not RDKIT_AVAILABLE or Chem is None or AllChem is None:
        return None

    try:
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            return None

        mol = Chem.AddHs(mol)

        # 3D embedding with ETKDGv3 (best quality), random-coords fallback
        params = AllChem.ETKDGv3()
        params.randomSeed = 42
        if AllChem.EmbedMolecule(mol, params) == -1:
            if AllChem.EmbedMolecule(mol, randomSeed=42, useRandomCoords=True) == -1:
                logger.warning("RDKit failed to generate 3D coordinates for: %s", smiles)
                return None

        # MMFF pre-optimization for a better initial geometry
        try:
            AllChem.MMFFOptimizeMolecule(mol)
        except Exception:
            pass  # non-critical; raw embed geometry is acceptable

        conf = mol.GetConformer()
        positions = conf.GetPositions()  # Nx3 numpy array
        atomic_numbers = [atom.GetAtomicNum() for atom in mol.GetAtoms()]

        return Atoms(numbers=atomic_numbers, positions=positions)
    except Exception as exc:
        logger.warning("RDKit encountered a fatal exception during 3D embedding for '%s': %s. Marking as optional skip.", smiles, exc)
        failure_registry.record(FailureEvent(
            module="ase", function="_smiles_to_atoms",
            error_type=type(exc).__name__, message=str(exc),
            fallback_used="return None",
        ))
        return None


# ---------------------------------------------------------------------------
# Default calculator preference order for organic molecules.
# EMT is listed last because it only works for FCC metals — it will produce
# meaningless results for organic systems but serves as a smoke-test backend.
# ---------------------------------------------------------------------------
_CALCULATOR_PREFERENCE = ["mace_mp", "ani2x", "xtb", "emt"]


class ASESolver:
    """Atomic Simulation Environment solver with configurable MLFF/DFT backend.

    Conforms to the ``BasePhysicsSolver`` protocol so it is a drop-in
    replacement for ``XTBSolver`` or ``HeuristicSolver`` in the
    ``PhysicsRegistry``.

    Configuration keys (read from ``physics_config``):
        ase_calculator        – calculator name (default: auto-detect)
        ase_calculator_kwargs – dict passed to the calculator constructor
        ase_fmax              – BFGS convergence criterion in eV/Å (default 0.05)
        ase_max_steps         – max optimiser steps (default 200)
    """

    def __init__(self, config: Any | None = None):
        self.config = config
        self._cached_calculator_name: str | None = None
        self._cached_calculator: Any | None = None

    # -- helpers --------------------------------------------------------

    def _get_calculator(self, physics_config: dict[str, Any] | None = None):
        """Return an ASE Calculator, respecting user config or auto-detecting."""
        cfg = (physics_config or {}).get("simulation_constants", physics_config or {})
        requested = cfg.get("ase_calculator", "auto")
        calc_kwargs = cfg.get("ase_calculator_kwargs", {})

        # Return cached calculator if the requested name hasn't changed
        if self._cached_calculator is not None and self._cached_calculator_name == requested:
            return self._cached_calculator

        if requested != "auto":
            calc = _resolve_calculator(requested, calc_kwargs)
            if calc is not None:
                self._cached_calculator = calc
                self._cached_calculator_name = requested
                return calc
            logger.warning(
                "Requested calculator '%s' unavailable, falling back to auto-detect.",
                requested,
            )

        # Auto-detect: try each candidate in preference order
        for name in _CALCULATOR_PREFERENCE:
            calc = _resolve_calculator(name, calc_kwargs)
            if calc is not None:
                logger.info("ASESolver auto-selected calculator: %s", name)
                self._cached_calculator = calc
                self._cached_calculator_name = name
                return calc

        return None

    def _get_optimized_energy(
        self, smiles: str, physics_config: dict[str, Any] | None = None
    ) -> float | None:
        """Compute the optimized potential energy (eV) for a single molecule."""
        if not ASE_AVAILABLE:
            return None

        atoms = _smiles_to_atoms(smiles)
        if atoms is None:
            return None

        calc = self._get_calculator(physics_config)
        if calc is None:
            return None

        cfg = (physics_config or {}).get("simulation_constants", physics_config or {})
        fmax = float(cfg.get("ase_fmax", 0.05))
        max_steps = int(cfg.get("ase_max_steps", 200))

        try:
            atoms.calc = calc
            with tempfile.NamedTemporaryFile(suffix=".log", delete=True) as tmp:
                opt = BFGS(atoms, logfile=tmp.name)
                opt.run(fmax=fmax, steps=max_steps)
            return atoms.get_potential_energy()  # eV
        except Exception as exc:
            logger.warning("ASE geometry optimisation failed for %s: %s", smiles, exc)
            failure_registry.record(FailureEvent(
                module="ase", function="_get_optimized_energy",
                error_type=type(exc).__name__, message=str(exc),
                fallback_used="return None",
            ))
            return None

    # -- BasePhysicsSolver protocol -------------------------------------

    def predict_stability_score(
        self, smiles: str, physics_config: dict[str, Any] | None = None
    ) -> float:
        """Predict molecular stability on a [0, 1] scale using ASE."""
        cfg = (physics_config or {}).get("simulation_constants", physics_config or {})

        energy = self._get_optimized_energy(smiles, physics_config)

        if energy is None:
            # Graceful degradation to HeuristicSolver
            from chemconsensus.tools.physics.heuristic import HeuristicSolver
            logger.info("ASE unavailable or failed; delegating to HeuristicSolver.")
            return HeuristicSolver().predict_stability_score(smiles, physics_config)

        # Convert energy (eV) to a [0, 1] stability score using a formula
        # analogous to XTBSolver: compare actual energy to an expected energy
        # based on molecular weight.
        if RDKIT_AVAILABLE and Chem is not None:
            mol = Chem.MolFromSmiles(smiles)
            mw = Descriptors.MolWt(mol) if mol else 100.0
        else:
            mw = 100.0

        s_min = float(cfg.get("xtb_min_stability", 0.0))
        # ASE calculators report energy in eV. The stability formula compares
        # actual vs expected energy scaled by molecular weight.
        # Prefer ASE-specific calibration keys; fall back to xTB keys with
        # Hartree→eV conversion for backwards compatibility.
        if "ase_expected_energy_slope_ev" in cfg:
            # ASE-native parameters (already in eV)
            e_slope_ev = float(cfg["ase_expected_energy_slope_ev"])
            e_ref = float(cfg.get("ase_expected_energy_mass_ref", 100.0))
            s_base = float(cfg.get("ase_stability_base", 1.0))
            s_coeff = float(cfg.get("ase_stability_penalty_coeff", 0.5))
            expected_ev = -(mw / e_ref) * abs(e_slope_ev)
        else:
            # Fall back to xTB parameters with Hartree→eV conversion
            e_slope = float(cfg.get("xtb_expected_energy_slope", -1.0))
            e_ref = float(cfg.get("xtb_expected_energy_mass_ref", 100.0))
            s_base = float(cfg.get("xtb_stability_base", 1.0))
            s_coeff = float(cfg.get("xtb_stability_penalty_coeff", 0.5))
            expected_hartree = -(mw / e_ref) * abs(e_slope)
            expected_ev = expected_hartree * 27.2114
            logger.debug(
                "ASE: No ase_expected_energy_slope_ev in config; using xTB "
                "parameters with Hartree->eV conversion. Calibration may be "
                "imprecise for MLFF backends."
            )
        rel_diff = (energy - expected_ev) / abs(expected_ev) if expected_ev != 0 else 0.0
        stability = max(s_min, s_base - max(0.0, rel_diff * s_coeff))

        calc_name = self._cached_calculator_name or "unknown"
        logger.debug(
            "ASE (%s) Energy: %.4f eV | MW: %.1f | Stability: %.2f",
            calc_name, energy, mw, stability,
        )
        return stability

    async def apredict_stability_score(
        self, smiles: str, physics_config: dict[str, Any] | None = None
    ) -> float:
        return await asyncio.to_thread(self.predict_stability_score, smiles, physics_config)

    def predict_enthalpy_delta(self, equation: str) -> float:
        """Predict reaction enthalpy ΔH in kJ/mol from a reaction equation string.

        Expected format: ``"reactant1 + reactant2 -> product1 + product2"``
        where each species is identified by its SMILES (last whitespace-delimited token).
        """
        if "->" not in equation:
            from chemconsensus.tools.physics.heuristic import HeuristicSolver
            return HeuristicSolver().predict_enthalpy_delta(equation)

        try:
            parts = equation.split("->")
            reactant_tokens = [tok.strip().split()[-1] for tok in parts[0].split("+")]
            product_tokens = [tok.strip().split()[-1] for tok in parts[1].split("+")]

            e_react = 0.0
            e_prod = 0.0
            for smi in reactant_tokens:
                e = self._get_optimized_energy(smi)
                if e is None:
                    raise ValueError(f"Could not compute energy for reactant: {smi}")
                e_react += e
            for smi in product_tokens:
                e = self._get_optimized_energy(smi)
                if e is None:
                    raise ValueError(f"Could not compute energy for product: {smi}")
                e_prod += e

            delta_h_kj = (e_prod - e_react) * _EV_TO_KJ_MOL
            calc_name = self._cached_calculator_name or "unknown"
            logger.debug(
                "ASE (%s) predicted ΔH_rxn: %.1f kJ/mol", calc_name, delta_h_kj
            )
            return delta_h_kj

        except Exception as exc:
            logger.warning("ASE enthalpy prediction failed: %s. Falling back.", exc)
            from chemconsensus.tools.physics.heuristic import HeuristicSolver
            return HeuristicSolver().predict_enthalpy_delta(equation)

    async def apredict_enthalpy_delta(self, equation: str) -> float:
        return await asyncio.to_thread(self.predict_enthalpy_delta, equation)
