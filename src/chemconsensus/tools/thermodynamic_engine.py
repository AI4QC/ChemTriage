"""Thermodynamic and kinetic simulation engine for chemical synthesis steps.

Extracted from simulator.py to reduce module size (Phase 2A refactor).
Contains: adiabatic temperature rise, Monte Carlo UQ, pressure prediction.
"""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any, Callable

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False
    np = None

from chemconsensus.models.schemas import ActionDirective, EnvironmentContext
from chemconsensus.tools.physics.narrative_registry import NarrativeHazardRegistry
from chemconsensus.tools.thermo_fetcher import default_thermo_fetcher
from chemconsensus.tools.physics import thermo, kinetics, mechanics
from chemconsensus.randomness import current_rng

logger = logging.getLogger(__name__)


class ThermodynamicEngine:
    """Computes adiabatic temperature rise, kinetics, and pressure for a reaction step."""

    def __init__(
        self,
        physics_config: dict[str, Any],
        solver: Any,
        physics_solver: Any,
        config: Any,
        parse_smiles: Callable[[str], str | None],
    ):
        self.physics_config = physics_config
        self.solver = solver
        self.physics_solver = physics_solver
        self.config = config
        self._parse_smiles = parse_smiles

    async def calculate_adiabatic_temp_rise(
        self,
        step_reagents_full: list[dict[str, Any]],
        t_initial: float,
        m_total_g_override: float | None = None,
        flow_rate_ml_min: float = 0.0,
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0,
        ea_uncertainty: float = 1.0,
        environment: EnvironmentContext | None = None,
        num_mc_samples: int = 5,
    ) -> dict[str, Any] | None:
        """Deep thermodynamics & kinetics calculation using the solver and remote fetcher."""

        reagent_names = [
            (r.get("name", "") if isinstance(r, dict) else r)
            for r in step_reagents_full
        ]

        # Phase 42: Structured KB Lookup (Deterministic Path)
        structured_rxn = None
        if structured_rxn:
            logger.info(f"Structured KB Hit: {structured_rxn.name}")
            rag_dH_rxn_per_mol = structured_rxn.dh_rxn_kj_mol
            rxn_data = {
                "reaction_occurs": True,
                "equation": structured_rxn.reaction_smiles,
                "arrhenius_rate": "fast",
                "gas_moles_evolved_per_mol": structured_rxn.gas_moles_per_mol,
            }
        else:
            rxn_data = await self.solver.solve(reagent_names, environment=environment)
            if not rxn_data.get("reaction_occurs"):
                return None
            rag_dH_rxn_per_mol = None

        rate_str = rxn_data.get("arrhenius_rate", "fast")  # noqa: F841

        # 0. RAG-based dH_rxn retrieval
        equation = rxn_data.get("equation", "")
        if equation and not structured_rxn:
            rag_dH_rxn_per_mol = await thermo.get_rag_enthalpy(equation, self.config)

        # 1. Gather thermodynamic data in parallel via the fetcher
        async def fetch_for_species(
            name_and_coeff: dict[str, Any],
        ) -> tuple[float, float]:
            smi = self._parse_smiles(name_and_coeff["name"]) or name_and_coeff["name"]
            props = await default_thermo_fetcher.fetch_props(smi, is_aqueous=True)
            if props:
                return props.dH_f_298, name_and_coeff["coefficient"]
            return 0.0, 0.0

        reactants = rxn_data.get("reactants", [])
        products = rxn_data.get("products", [])

        all_res = await asyncio.gather(
            *[fetch_for_species(r) for r in reactants],
            *[fetch_for_species(p) for p in products],
        )
        r_res = all_res[: len(reactants)]
        p_res = all_res[len(reactants):]

        # Quantity-Aware Molar Resolution
        calc_mass, calc_moles = await thermo.resolve_step_moles(
            step_reagents_full, self.physics_config, self._parse_smiles
        )
        m_total_g = (
            m_total_g_override if m_total_g_override is not None else max(10.0, calc_mass)
        )
        n_moles = max(0.001, calc_moles)

        if rag_dH_rxn_per_mol is not None:
            dH_rxn = rag_dH_rxn_per_mol * n_moles
        else:
            total_dH_reactants = sum(dh * cf * n_moles for dh, cf in r_res)
            total_dH_products = sum(dh * cf * n_moles for dh, cf in p_res)
            dH_rxn = total_dH_products - total_dH_reactants  # kJ

        if dH_rxn >= 0.0:
            return None  # Endothermic or no data

        q_released_J = abs(dH_rxn) * 1000.0

        env_props = self.physics_config.get("environment_physics", {})
        Cp_avg = env_props.get("thermal_mass_water_equiv", 4184.0) / 1000.0

        # Phase 31: Non-adiabatic Prediction
        u_baseline = float(env_props.get("u_val_baseline", 5.0))
        u_eff = u_baseline * u_multiplier

        # 4. Power Output & Kinetics
        ea, log_a = kinetics.predict_kinetics_arrhenius(reagent_names, self.physics_config)

        if structured_rxn:
            if structured_rxn.ea_kj_mol is not None:
                ea = structured_rxn.ea_kj_mol
            if structured_rxn.log_a is not None:
                log_a = structured_rxn.log_a

        ea *= ea_uncertainty
        a_factor = 10.0 ** log_a
        r_gas_kj = 0.00831446

        t_kelvin_initial = t_initial + float(env_props.get("kelvin_offset", 273.15))
        k_val = a_factor * math.exp(-(ea) / (r_gas_kj * t_kelvin_initial))

        # Trommsdorff Effect (Auto-acceleration)
        viscosity = kinetics.predict_viscosity_increase(reagent_names, self.physics_config)
        visc_threshold = (
            self.config.auto_acceleration_threshold_pa_s
            if (self.config and hasattr(self.config, "auto_acceleration_threshold_pa_s"))
            else 1.0
        )

        kin_cfg = self.physics_config.get("kinetics_settings", {})
        accel_cap = kin_cfg.get("auto_acceleration_cap")
        if accel_cap is None:
            raise ValueError("Absolute Zero Failure: 'auto_acceleration_cap' missing.")

        heuris_cfg = self.physics_config.get("simulation_heuristics", {})
        joined_names = "".join(reagent_names).lower()
        is_autocatalytic = any(
            kw in joined_names for kw in heuris_cfg.get("autocatalytic_keywords", [])
        )
        has_explosive_motif = any(
            kw in joined_names for kw in heuris_cfg.get("explosive_keywords", [])
        )

        k_val = kinetics.calculate_trommsdorff_acceleration(
            k_val, viscosity, visc_threshold, is_autocatalytic, has_explosive_motif,
            float(accel_cap),
        )

        target_conv = float(kin_cfg.get("target_conversion_standard", 0.99))
        duration_s = min(
            3600.0, max(1.0, -math.log(1.0 - target_conv) / max(k_val, 1e-6))
        )

        q_gen_W = q_released_J / duration_s

        if flow_rate_ml_min > 0.0:
            dh_kJ_mol = dH_rxn / n_moles
            moles_per_sec = (flow_rate_ml_min / 60.0) * 0.001
            q_gen_W = abs(dh_kJ_mol) * 1000.0 * moles_per_sec
            duration_s = (n_moles * 1000.0) / (flow_rate_ml_min / 60.0)

        power_density_w_ml = q_gen_W / (m_total_g / 1.00)

        viscosity = kinetics.predict_viscosity_increase(reagent_names, self.physics_config)
        eta_ref = (
            self.config.viscosity_ref_pa_s
            if (self.config and hasattr(self.config, "viscosity_ref_pa_s"))
            else 0.001
        )
        visc_pow = kin_cfg.get("viscosity_power_law_index", 0.14)
        u_eff *= (eta_ref / max(1e-9, viscosity)) ** visc_pow

        # Geometry and Multiphase Heat Transfer factors
        geometry = (
            self.physics_config.get("environment_physics", {})
            .get("geometry_adjustment_factors", {})
            .get("round_bottom", 1.0)
        )
        for constraint in (environment.additional_constraints if environment else []):
            if "GEOMETRY:" in constraint:
                geom_key = constraint.split(":")[1].lower()
                geometry = (
                    self.physics_config.get("environment_physics", {})
                    .get("geometry_adjustment_factors", {})
                    .get(geom_key, 1.0)
                )
                break

        u_eff *= geometry

        # Phase 52: Local Shear Correction for Polymers
        polymer_keywords = (
            self.physics_config.get("simulation_heuristics", {}).get("polymer_keywords", [])
        )
        if any(kw in joined_names for kw in polymer_keywords):
            if viscosity > 1.0:
                penalty = kin_cfg.get("mixing_efficiency_penalty", 0.5)
                u_eff *= penalty
                logger.info(
                    "Phase 52: High-viscosity polymer detected (visc=%.2f). "
                    "Applying %.1fx heat transfer penalty.",
                    viscosity, penalty,
                )

        amb_def = float(env_props.get("ambient_temp_c", 25.0))
        ambient_t = ambient_temp_override if ambient_temp_override is not None else (
            self.config.ambient_temp
            if (self.config and hasattr(self.config, "ambient_temp"))
            else amb_def
        )

        # Phase 49: Phase-Change Energy Sink Model
        bp_c = mechanics.predict_boiling_point(
            reagent_names, self.physics_config, self._parse_smiles
        )

        solvent_key = "water" if any("water" in r.lower() for r in reagent_names) else "organic"
        latent_heat_j_g = (
            env_props.get("solvent_params", {}).get("water_latent_heat_j_g", 2260.0)
            if solvent_key == "water"
            else env_props.get("solvent_params", {}).get("organic_latent_heat_j_g", 300.0)
        )

        dT_ad_pure = q_released_J / (m_total_g * Cp_avg)
        t_mid = t_initial + (dT_ad_pure / 2)

        q_leak_J = u_eff * 0.05 * (t_mid - ambient_t) * duration_s
        q_net_J = max(0.0, q_released_J - q_leak_J)

        temp_rise_potential = q_net_J / (m_total_g * Cp_avg)
        t_final_unconstrained = t_initial + temp_rise_potential

        t_final = t_final_unconstrained
        phase_change_mass_g = 0.0

        if t_final_unconstrained > bp_c:
            t_final = bp_c
            excess_energy_J = (t_final_unconstrained - bp_c) * (m_total_g * Cp_avg)
            phase_change_mass_g = min(m_total_g, excess_energy_J / max(1.0, latent_heat_j_g))
            logger.info(
                "Phase 49: Phase change detected. Temperature clamped at %.1f°C. %.2fg evaporated.",
                bp_c, phase_change_mass_g,
            )

        # 5. Pressure Calculation
        gas_moles = sum(
            p.get("coefficient", 1.0) * n_moles
            for p in products
            if isinstance(p, dict) and p.get("is_gas")
        )

        V = env_props.get("default_vessel_volume_L", 2.0)
        kelvin_offset = env_props.get("kelvin_offset", 273.15)
        t_kelvin = t_final + kelvin_offset
        p_final = mechanics.calculate_pressure(gas_moles, t_kelvin, V, self.physics_config)

        # Phase 52: Active Uncertainty Quantification (Monte Carlo Loop)
        mc_results: list[float] = []
        mc_cfg = kin_cfg.get("monte_carlo_settings", {})
        ea_unc = mc_cfg.get("ea_uncertainty_factor", 0.1)
        dh_unc = mc_cfg.get("dh_uncertainty_factor", 0.05)  # noqa: F841
        rng = current_rng("physics:thermodynamics")

        for _ in range(num_mc_samples):
            ea_perturbed = ea * (1.0 + rng.uniform(-1.0, 1.0) * ea_unc)
            dH_perturbed = dH_rxn * (1.0 + rng.uniform(-0.05, 0.05))

            k_mc = a_factor * math.exp(-(ea_perturbed) / (r_gas_kj * t_kelvin_initial))
            dur_mc = min(3600.0, max(1.0, -math.log(1.0 - target_conv) / max(k_mc, 1e-6)))

            q_rel_mc = abs(dH_perturbed) * 1000.0
            q_leak_mc = u_eff * 0.05 * ((t_initial + 0.5) - ambient_t) * dur_mc
            q_net_mc = max(0.0, q_rel_mc - q_leak_mc)

            tr_mc = q_net_mc / (m_total_g * Cp_avg)
            tf_mc = min(t_initial + tr_mc, bp_c)
            mc_results.append(tf_mc)

        if NUMPY_AVAILABLE and np is not None:
            temp_std_dev = float(np.std(mc_results))
        else:
            avg = sum(mc_results) / len(mc_results)
            temp_std_dev = (sum((x - avg) ** 2 for x in mc_results) / len(mc_results)) ** 0.5

        conf_scale = kin_cfg.get("confidence_variance_scale", 5.0)
        confidence = max(0.0, 1.0 - (temp_std_dev / conf_scale))

        max_exotherm = env_props.get("max_allowed_exotherm_c", 80.0)
        is_runaway = t_final > bp_c or (t_final - t_initial) > max_exotherm

        return {
            "t_final_c": round(t_final, 1),
            "temp_rise_c": round(t_final - t_initial, 1),
            "p_final_bar": round(p_final, 2),
            "gas_moles": round(gas_moles, 4),
            "is_runaway": is_runaway,
            "duration_s": round(duration_s, 1),
            "q_gen_w": round(q_gen_W, 2),
            "power_density_w_ml": round(power_density_w_ml, 4),
            "viscosity_pa_s": round(viscosity, 4),
            "u_eff": round(u_eff, 3),
            "phase_change_mass_g": round(phase_change_mass_g, 2),
            "confidence_score": round(confidence, 2),
            "uncertainty_sigma": round(temp_std_dev, 2),
            "equation": equation,
            "dH_rxn_kj": round(dH_rxn, 1),
            "dT_ad_c": round(dT_ad_pure, 1),
            "addition_mode": "dynamic" if flow_rate_ml_min > 0.0 else "bulk",
            "n_moles": round(n_moles, 4),
            "m_total_g": round(m_total_g, 1),
            "narratives": NarrativeHazardRegistry.get_narratives({
                "temp_rise_c": t_final - t_initial,
                "p_final_bar": p_final,
                "viscosity_pa_s": viscosity,
                "power_density_w_ml": power_density_w_ml,
                "is_runaway": is_runaway,
            }),
        }
