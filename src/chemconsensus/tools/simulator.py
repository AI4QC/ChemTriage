"""Digital Twin Simulator for Chemical Syntheses.

This module provides heuristics-based physical and thermodynamic simulation
using RDKit and custom rules to predict exothermic reactions, gas evolution,
and potential runaway conditions.
"""

from __future__ import annotations

import logging
import time
from typing import Any
try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False
    np = None
try:
    from rdkit import Chem
    from rdkit.Chem import Descriptors, AllChem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    Descriptors = None
    AllChem = None

try:
    from scipy.linalg import null_space
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    null_space = None

from chemconsensus.models.schemas import EnvironmentContext, ActionDirective, ActionTag, PhysicsConfidence
from chemconsensus.callbacks import dispatch_status_callback_async
from chemconsensus.config import Config
from chemconsensus.tools.physics_loader import physics_cfg
from chemconsensus.tools.physics.registry import PhysicsRegistry
from chemconsensus.tools.physics.base import BasePhysicsSolver
from chemconsensus.tools.smiles_resolver import SmilesResolver
from chemconsensus.tools.radical_analyzer import RadicalAnalyzer
from chemconsensus.tools.thermodynamic_engine import ThermodynamicEngine
from chemconsensus.randomness import current_rng

# Decoupled Physics Modules
from chemconsensus.tools.physics import thermo


# Removed global heavy imports (RDKit, xTB) for Phase 3 modularity.
# They are now imported locally in the methods that require them.

logger = logging.getLogger(__name__)


def _has_llm_api_key(config: Config) -> bool:
    return bool(getattr(config, "api_key", "") or getattr(config, "admin_api_key", ""))


class SimulatorError(Exception):
    """Raised when the simulation cannot proceed."""


class PhysicsFidelityError(SimulatorError):
    """Raised when a reaction cannot be balanced or simulated with physical certainty."""



# Extracted to dedicated modules — backward-compatible re-exports
from chemconsensus.tools.stoichiometry import MatrixStoichiometrySolver, StoichiometrySolver  # noqa: F401
from chemconsensus.tools.reaction_engine import ReactionEngine  # noqa: F401

# They have been migrated to chemconsensus.tools.physics.
EngineRegistry = PhysicsRegistry


class ChemicalSimulator:
    """Simulates physical and thermodynamic properties of a reaction step."""

    SMARTS_STRONG_ACID = "[$(O([H])[S,N,P](=O)(=O)),$([F,Cl,Br,I][H])]"
    SMARTS_STRONG_BASE = "[OH-]"
    SMARTS_CYANIDE = "[$([C-]#N),$([C]#N)]"
    SMARTS_SULFIDE = "[S-2]"

    def __init__(self, config: Config | None = None, engine_override: str | None = None, status_callback: Any = None):
        if config is None:
            config = Config.from_env()
        self.config = config
        self.physics_config = physics_cfg.config
        self.solver = StoichiometrySolver(config)
        self.physics_registry = PhysicsRegistry(config, physics_config=self.physics_config)
        self.physics_solver: BasePhysicsSolver = self.physics_registry.get_solver(fidelity=engine_override)
        self.status_callback = status_callback

        from chemconsensus.tools.synergy_linter import SynergyLinter
        self.synergy_linter = SynergyLinter(config)

        # Initialize LLM client for RAG-driven discovery (optional)
        try:
            from openai import AsyncOpenAI
        except ImportError:
            AsyncOpenAI = None

        from chemconsensus.utils import to_str as _to_str

        if AsyncOpenAI is not None and _has_llm_api_key(self.config):
            self.client = AsyncOpenAI(
                api_key=_to_str(self.config.api_key),
                base_url=_to_str(self.config.base_url) if self.config.base_url else None
            )
        else:
            self.client = None
            logger.info("LLM-assisted simulation disabled; openai SDK or API key is unavailable.")

        if Chem is None:
            logger.warning("RDKit is not installed. Simulation will fallback to basic rules.")
            self._patterns = {}
            rad_patterns_dict: dict[str, Any] = {}
        else:
            self._patterns = {
                "STRONG_ACID": Chem.MolFromSmarts(self.SMARTS_STRONG_ACID),
                "STRONG_BASE": Chem.MolFromSmarts(self.SMARTS_STRONG_BASE),
                "CYANIDE": Chem.MolFromSmarts(self.SMARTS_CYANIDE),
                "SULFIDE": Chem.MolFromSmarts(self.SMARTS_SULFIDE),
            }
            radical_patterns = self.physics_config.get("radical_stability_patterns", {})
            rad_patterns_dict = {
                name: Chem.MolFromSmarts(smarts)
                for name, smarts in radical_patterns.items()
            }

        # Wire up extracted sub-engines (Phase 2A)
        self._smiles_resolver = SmilesResolver(self.physics_config, self.config, self.client)
        self._radical_analyzer = RadicalAnalyzer(self.physics_config, rad_patterns_dict)
        self._thermo_engine = ThermodynamicEngine(
            self.physics_config, self.solver, self.physics_solver,
            self.config, self._smiles_resolver.parse_smiles,
        )
        # Keep _parsed_cache as a backward-compatible attribute
        self._parsed_cache: dict[str, Any] = self._smiles_resolver._parsed_cache

    def parse_smiles(self, smiles_or_name: str) -> str | None:
        return self._smiles_resolver.parse_smiles(smiles_or_name)

    def _parse_quantity(self, qty_str: str) -> tuple[float, str]:
        """Parse quantity string like '10 mL' or '5 g' into (value, unit)."""
        return thermo.parse_quantity(qty_str)

    async def _resolve_step_moles(self, reagents: list[dict[str, Any]]) -> tuple[float, float]:
        """Resolve total moles and total mass from reagent definitions."""
        return await thermo.resolve_step_moles(reagents, self.physics_config, self.parse_smiles)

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
        """Deep thermodynamics & kinetics calculation — delegates to ThermodynamicEngine."""
        return await self._thermo_engine.calculate_adiabatic_temp_rise(
            step_reagents_full=step_reagents_full,
            t_initial=t_initial,
            m_total_g_override=m_total_g_override,
            flow_rate_ml_min=flow_rate_ml_min,
            active_interventions=active_interventions,
            ambient_temp_override=ambient_temp_override,
            u_multiplier=u_multiplier,
            ea_uncertainty=ea_uncertainty,
            environment=environment,
            num_mc_samples=num_mc_samples,
        )




    def check_radical_stability(
        self, mols: list[Any]
    ) -> tuple[list[dict[str, Any]], float]:
        """Identify structurally unstable or explosive intermediates — delegates to RadicalAnalyzer."""
        return self._radical_analyzer.check_radical_stability(mols)

    async def _resolve_unknown_reagents(self, reagent_names: list[str]) -> None:
        """Phase 24: Use Hybrid RAG to discover SMILES of unknown reagents — delegates to SmilesResolver."""
        await self._smiles_resolver.resolve_unknown_reagents(reagent_names)

    async def simulate_step(self, step_reagents_full: list[dict[str, Any]], temperature_celsius: float = 25.0, active_interventions: list[ActionDirective] | None = None, ambient_temp_override: float | None = None, u_multiplier: float = 1.0, environment: EnvironmentContext | None = None, **kwargs: Any) -> tuple[list[dict[str, Any]], float]:
        hazards = []
        
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]
        
        # Phase 24: Pre-resolve unknown SMILES via RAG
        if self.config.rag_enabled: # Assuming a toggle in config
             await self._resolve_unknown_reagents(reagent_names)
        
        # Apply intervention effects
        cooling_boost = 0.0
        feed_throttle = 1.0
        if active_interventions:
            for action in active_interventions:
                if action.tag == ActionTag.COOL_DOWN:
                    cooling_boost += action.intensity * 100.0 # Up to 500W extra cooling
                elif action.tag == ActionTag.MODULATE_FEED:
                    feed_throttle = max(0.1, 1.0 - action.intensity) # Lower feed rate
        
        mols = []
        unparsed_reagents = []
        reagent_names = [(r.get("name", "") if isinstance(r, dict) else r) for r in step_reagents_full]

        if Chem:
            for r in reagent_names:
                smiles = self.parse_smiles(r)
                if smiles:
                    try:
                        mol = Chem.MolFromSmiles(smiles)
                        if mol:
                            mols.append(mol)
                        else:
                            unparsed_reagents.append(r.upper())
                    except Exception as exc:
                        logger.warning("RDKit MolFromSmiles threw an exception for '%s': %s", r, exc)
                        unparsed_reagents.append(r.upper())
                else:
                    unparsed_reagents.append(r.upper())
        else:
            unparsed_reagents = [r.upper() for r in reagent_names]

        # 1. Acid-Base / Thermodynamic Exotherm via Quantitative engine
        # If feed is modulated, we assume a slow dropwise addition
        def_flow = self.physics_config.get("environment_physics", {}).get("default_dropwise_flow_ml_min", 1.0)
        effective_flow = def_flow * feed_throttle if feed_throttle < 1.0 else 0.0
        
        thermo_res = await self.calculate_adiabatic_temp_rise(
            step_reagents_full=step_reagents_full, 
            t_initial=temperature_celsius, 
            m_total_g_override=kwargs.get("m_total_g"),
            flow_rate_ml_min=effective_flow,
            active_interventions=active_interventions,
            ambient_temp_override=ambient_temp_override,
            u_multiplier=u_multiplier,
            environment=environment
        )

        has_acid = any(m.HasSubstructMatch(self._patterns.get("STRONG_ACID")) for m in mols if self._patterns.get("STRONG_ACID"))
        has_base = any(m.HasSubstructMatch(self._patterns.get("STRONG_BASE")) for m in mols if self._patterns.get("STRONG_BASE"))
        has_acid = has_acid or any("ACID" in r for r in unparsed_reagents)
        has_base = has_base or any("BASE" in r or "HYDROXIDE" in r for r in unparsed_reagents)

        if thermo_res:
            t_fin = thermo_res.get('t_final_c', 0.0)
            eq = thermo_res.get('equation', "unknown")
            dh = thermo_res.get('dH_rxn_kj', 0.0)
            q_gen = thermo_res.get('q_gen_w', 0.0)
            rate = thermo_res.get('arrhenius_rate', "fast")

            # Baseline cooling capacity from config
            env_p = self.physics_config.get("environment_physics", {})
            cooling_capacity_W = env_p.get("cooling_capacity_baseline_w", 50.0) + cooling_boost

            if t_fin > 100.0 and q_gen > cooling_capacity_W:
                hazards.append({
                    "type": "THERMODYNAMIC_KINETIC",
                    "severity": "CRITICAL",
                    "description": f"QUANTITATIVE ALERT: Reaction [{eq}] is highly exothermic ({dh} kJ) and kinetically {rate}. It generates {q_gen} W of heating power, vastly exceeding baseline cooling ({cooling_capacity_W} W). Adiabatic T_final expands to {t_fin}°C (> boiling), triggering uncontrollable boil-over.",
                    "recommendation": "MUST use massive active cooling (ice bath/jacket) AND drastically throttle addition rate (dropwise over several hours)."
                })
            elif t_fin > 100.0 and rate == "slow":
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "MEDIUM",
                    "description": f"Reaction [{eq}] has a high absolute $\\Delta H$ (T_final {t_fin}°C) but is kinetically {rate} ({q_gen} W). Heat will likely dissipate safely into atmosphere.",
                    "recommendation": "Maintain stir rate. Prolonged reaction time is safe."
                })
            elif t_fin > temperature_celsius + 10:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Significant exotherm predicted. Reaction [{eq}] causes T rise to {t_fin}°C at {q_gen} Watts.",
                    "recommendation": "Monitor temperature closely. Consider cooling."
                })
        elif has_acid and has_base:
            # Fallback qualitative baseline
            kin_cfg = self.physics_config.get("kinetics_settings", {})
            ice_temp = kin_cfg.get("safe_ice_bath_temp_c", 5.0)
            dh_neut = kin_cfg.get("heat_of_neutralization_kj_mol", -57.3)
            
            if temperature_celsius > ice_temp:
                hazards.append({
                    "type": "THERMODYNAMIC",
                    "severity": "HIGH",
                    "description": f"Detected mixing of structurally confirmed strong acid and base. High exothermic heat release ($\\Delta H_{{neut}} \\approx {dh_neut}$ kJ/mol) may cause violent boiling.",
                    "recommendation": f"Perform reaction in an ice bath (< {ice_temp}°C)."
                })

        # 2. Toxic Gas Evolution
        has_cyanide = any(m.HasSubstructMatch(self._patterns.get("CYANIDE")) for m in mols if self._patterns.get("CYANIDE"))
        has_cyanide = has_cyanide or any("CYANIDE" in r for r in unparsed_reagents)
        has_sulfide = any(m.HasSubstructMatch(self._patterns.get("SULFIDE")) for m in mols if self._patterns.get("SULFIDE"))
        has_sulfide = has_sulfide or any("SULFIDE" in r for r in unparsed_reagents)

        if has_acid and has_cyanide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of cyanides releases lethal Hydrogen Cyanide (HCN) gas.",
                "recommendation": "Use strong alkaline conditions. Use specialized scrubbing systems."
            })

        if has_acid and has_sulfide:
            hazards.append({
                "type": "GAS_EVOLUTION",
                "severity": "CRITICAL",
                "description": "Structural analysis: Acidification of sulfides releases lethal Hydrogen Sulfide (H2S) gas.",
                "recommendation": "Use strong alkaline conditions."
            })

        # 3. Redox Runaway
        joined_unparsed = " + ".join(unparsed_reagents)
        has_oxidizer = any(ox in joined_unparsed for ox in ["PEROXIDE", "PERMANGANATE", "NITRIC", "CHLORATE"])
        has_reducer = any(red in joined_unparsed for red in ["LITHIUM ALUMINUM", "BOROHYDRIDE", "SODIUM METAL", "HYDRIDE"])
        if has_oxidizer and has_reducer:
            hazards.append({
                "type": "REDOX_RUNAWAY",
                "severity": "CRITICAL",
                "description": "Mixing strong oxidizers and strong reducers creates an explosive risk.",
                "recommendation": "Separate these reagents absolutely. Do not proceed."
            })

        # 4. Thermal Runaway Risk
        if temperature_celsius > 200.0 and len(reagent_names) > 1:
            hazards.append({
                "type": "KINETIC",
                "severity": "MEDIUM",
                "description": f"High planned temperature ({temperature_celsius}°C) approaches decomposition points.",
                "recommendation": "Verify thermal stability (DSC data)."
            })

        # 5. [Phase 14] Mechanistic Radical Stability Check
        r_hazards, r_score = self.check_radical_stability(mols)
        hazards.extend(r_hazards)
        
        # Inject stability score into hazards list as metadata if hazards exist, 
        # or just ensure it's available for the caller.
        # We will return it as part of a metadata-enriched hazards list if needed, 
        # but for now let's just make sure simulate_step returns it.

        # 6. [Phase 14+] Physics Engine Check (Fidelity-Aware)
        if self.physics_solver:
            for r in reagent_names: # Changed from 'reagents' to 'reagent_names' to match existing context
                smi = self.parse_smiles(r) # Changed from '_resolve_smiles' to 'parse_smiles' to match existing context
                if smi:
                    score = await self.physics_solver.apredict_stability_score(smi, self.physics_config)
                    m_priors = self.physics_config.get("machine_learning_priors", {}) # Kept existing logic for stab_thresh
                    stab_thresh = m_priors.get("stability_detection_threshold", 0.7) # Kept existing logic for stab_thresh
                    if score < stab_thresh: # Used existing stab_thresh logic
                        hazards.append({
                            "type": "PHYSICS_ENGINE_ALERT", # Kept existing type
                            "severity": "CRITICAL",
                            "description": f"STABILITY ALERT (Engine: {self.physics_solver.__class__.__name__}): Reagent '{r}' (SMILES: {smi}) has a stability score of {score:.2f}. Structural analysis indicates high unintended reactivity potential.",
                            "recommendation": "Substitution required or extreme blast containment."
                        })

        # 7. Pressure Hazard check (Phase 25)
        if thermo_res and thermo_res.get("p_final_bar", 0.0) > self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", 5.0):
            p_limit = self.physics_config.get("environment_physics", {}).get("pressure_limit_bar", 5.0)
            p_now = thermo_res["p_final_bar"]
            hazards.append({
                "type": "PRESSURE_VESSEL_RUPTURE",
                "severity": "CRITICAL",
                "description": f"MULTIPHASE ALERT: Reaction generates significant gas volume ({thermo_res.get('gas_moles', 0.0)} moles). Predicted internal pressure is {p_now} bar, exceeding vessel safety limit ({p_limit} bar). High risk of physical explosion/shrapnel.",
                "recommendation": "Use an open system or high-capacity pressure relief valve (PRV). Redesign step to allow continuous venting or reduce scale."
            })
        return hazards, r_score

    async def simulate_plan(
        self, 
        steps: list[dict[str, Any]], 
        m_total_g: float = 100.0,
        uncertainty_factor: float = 1.0,
        active_interventions: list[ActionDirective] | None = None,
        ambient_temp_override: float | None = None,
        u_multiplier: float = 1.0
    ) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
        """Simulate a multi-step synthesis plan with cross-engine benchmarking support."""
        results = {}
        trajectory = []
        
        # Apply stochastic perturbation for Monte Carlo
        rng = current_rng("physics:simulator")
        Cp_noise = 1.0 + (rng.uniform(-0.05, 0.05) * uncertainty_factor)
        mass_noise = 1.0 + (rng.uniform(-0.025, 0.025) * uncertainty_factor)
        
        env_props = self.physics_config.get("environment_physics", {})
        amb_def = float(env_props.get("ambient_temp_c", 25.0))
        current_temp = ambient_temp_override if ambient_temp_override is not None else (self.config.ambient_temp if (self.config and hasattr(self.config, 'ambient_temp')) else amb_def)
        
        for idx, step in enumerate(steps, 1):
            start_time = time.time()
            [r.get("name", "") for r in step.get("reagents", [])]
            
            # Step simulation using the selected engine
            step_hazards, s_score = await self.simulate_step(
                step_reagents_full=step.get("reagents", []),
                temperature_celsius=current_temp,
                m_total_g=m_total_g * mass_noise,
                active_interventions=active_interventions,
                ambient_temp_override=ambient_temp_override,
                u_multiplier=u_multiplier,
                uncertainty_factor=uncertainty_factor
            )
            elapsed = time.time() - start_time
            
            # Phase 6: Real-time Telemetry Hook
            if self.status_callback:
                try:
                    message = f"Step {idx} Physics: {round(float(current_temp), 1)}°C | Latency: {round(elapsed, 4)}s"
                    await dispatch_status_callback_async(
                        self.status_callback,
                        {
                            "type": "SIMULATION_STEP",
                            "message": message,
                            "agent": "ChemicalSimulator",
                            "payload": {"temperature_c": float(current_temp), "step": idx, "elapsed_s": elapsed},
                        },
                        fallback_payload=message,
                    )
                except Exception:
                    pass
            
            if step_hazards:
                results[idx] = step_hazards
                
            # Heuristic trajectory update (In a real DT, this is more complex)
            # Record trajectory frame with engine and latency metadata
            # 5. [Phase 14] Trajectory Frame with Stability Scores
            frame = {
                "step": idx,
                "temperature_c": round(float(current_temp), 2),
                "stability_score": s_score,
                "elapsed_s": round(float(elapsed), 4),
                "engine": self.physics_solver.__class__.__name__,
                "q_gen_w": 0.0,
                "dT_ad_C": 0.0
            }

            # 6. Heat Generation Logic (Scientifically Anchored)
            # Link q_gen to predicted enthalpy delta (Phase 7: Comprehensive Physics)
            if step_hazards and any(h['type'] in ["THERMODYNAMIC", "THERMODYNAMIC_KINETIC", "PHYSICS_ENGINE_ALERT"] for h in step_hazards):
                # Calculate heat generation based on enthalpy delta and estimated reactive mass
                dH = await self.physics_solver.apredict_enthalpy_delta(step.get("description", ""))
                # q_gen = dH * mass_factor * noise (Anchor: 1.0 dH ~ 5W for 2kg scale)
                q_gen_anchor = self.physics_config.get("environment_physics", {}).get("q_gen_anchor_w_kg", 0.5)
                q_gen = dH * (m_total_g / 1000.0) * q_gen_anchor * uncertainty_factor
                frame["q_gen_w"] = round(float(q_gen), 2)
                
                # Temp increase: dT = Q / (mass * Cp)
                # Using 4184.0 as the heat capacity anchor
                env_props = self.physics_config.get("environment_physics", {})
                thermal_mass_ref = env_props.get("thermal_mass_water_equiv", 4184.0)
                thermal_mass = float(thermal_mass_ref)
                # Define duration for heat calc (integration step)
                duration = env_props.get("integration_step_s", 60.0)
                dT = (float(q_gen) * duration) / thermal_mass
                current_temp += dT * (1.0 + float(Cp_noise))
                
                env_props = self.physics_config.get("environment_physics", {})
                display_mult = env_props.get("simulation_display_multiplier", 1.0)
                logger.info(f"Simulated temperature increase: {round(dT * display_mult, 1)}°C")
                frame["dT_ad_C"] = round(float(dT * display_mult), 2) # Simplified projection
            else:
                # Passive cooling
                env_props = self.physics_config.get("environment_physics", {})
                cooling_rate = env_props.get("passive_cooling_rate_c_step", 2.0)
                amb_def = float(env_props.get("ambient_temp_c", 25.0))
                current_temp = max(ambient_temp_override or amb_def, current_temp - cooling_rate)
            
            trajectory.append(frame)
                
        return results, trajectory

# Expose an async helper for protocol compatibility
async def run_simulation(
    steps_data: list[dict[str, Any]], 
    m_total_g: float = 100.0,
    iterations: int = 1,
    active_interventions: list[ActionDirective] | None = None,
    ambient_temp_override: float | None = None,
    u_multiplier: float = 1.0,
    engine: str | None = None
) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]], PhysicsConfidence]:
    sim = ChemicalSimulator(engine_override=engine)
    
    if iterations <= 1:
        res, traj = await sim.simulate_plan(steps_data, m_total_g=m_total_g, active_interventions=active_interventions, u_multiplier=u_multiplier)
        # Low confidence for single-run simulation - Pull defaults from config
        kin_cfg = sim.physics_config.get("kinetics_settings", {})
        conf_defaults = kin_cfg.get("single_run_confidence_defaults", {"entropy": 0.5, "certainty": 0.7, "gap": 0.3, "score": 0.6})
        
        confidence = PhysicsConfidence(
            thermal_entropy=conf_defaults.get("entropy"),
            kinetic_certainty=conf_defaults.get("certainty") if engine != "xtb" else kin_cfg.get("engine_fidelity_weights", {}).get("xtb", 0.9),
            sim_gap_risk=conf_defaults.get("gap"),
            overall_score=conf_defaults.get("score")
        )
        return res, traj, confidence
    
    # Monte Carlo Loop
    all_trajectories = []
    all_results = {}
    
    kin_cfg = sim.physics_config.get("kinetics_settings", {})
    mc_cfg = kin_cfg.get("monte_carlo_settings", {})
    mc_uncertainty = mc_cfg.get("mc_run_uncertainty", 0.1)
    
    for i in range(iterations):
        # Increased uncertainty for MC runs
        res, traj = await sim.simulate_plan(
            steps_data, 
            m_total_g=m_total_g, 
            uncertainty_factor=mc_uncertainty, 
            active_interventions=active_interventions,
            u_multiplier=u_multiplier
        )
        all_trajectories.append(traj)
        # Merge results (union of hazards)
        for k, v in res.items():
            if k not in all_results: all_results[k] = []
            # Crude de-duplication
            existing_desc = {h["description"] for h in all_results[k]}
            for h in v:
                if h["description"] not in existing_desc:
                    all_results[k].append(h)

    # Calculate Variance and inject metadata into the first trajectory
    # Focus on the most critical parameter: Final Temperature
    final_traj = all_trajectories[0]
    for step_idx in range(len(final_traj)):
        amb_def = float(sim.physics_config.get("environment_physics", {}).get("ambient_temp_c", 25.0))
        temps = [t[step_idx].get("t_final_C", amb_def) for t in all_trajectories]
        avg_temp = sum(temps) / len(temps)
        variance = sum((x - avg_temp) ** 2 for x in temps) / len(temps)
        std_dev = variance ** 0.5
        
        final_traj[step_idx]["temp_std_dev"] = round(std_dev, 2)
        var_alert_thresh = mc_cfg.get("variance_alert_threshold_c", 5.0)
        if std_dev > var_alert_thresh:
            # Inject Uncertainty Hazard
            if (step_idx + 1) not in all_results: all_results[step_idx + 1] = []
            all_results[step_idx + 1].append({
                "type": "PHYSICAL_UNCERTAINTY",
                "severity": "HIGH",
                "description": "PHYSICAL UNCERTAINTY ALERT: Simulation variance (std dev = {std_dev:.2f}°C) exceeds safety threshold. Physical model is unstable.".format(std_dev=std_dev),
                "recommendation": "Increase simulation iterations OR consult senior supervisor for manual physical validation."
            })
            
        
    # Calculate overall confidence
    max_std_dev = max([step.get("temp_std_dev", 0.0) for step in final_traj]) if final_traj else 0.0
    kin_cfg = sim.physics_config.get("kinetics_settings", {})
    var_limit = float(kin_cfg.get("critical_variance_c", 5.0))
    thermal_entropy = min(1.0, max_std_dev / var_limit) 
    
    # Kinetic certainty from engine fidelity
    k_certainty = float(kin_cfg.get("engine_fidelity_weights", {}).get(engine, 0.7))
    
    # Gap risk from viscosity and complexity
    max_visc = max([step.get("viscosity_pa_s", 0.001) for step in final_traj]) if final_traj else 0.001
    visc_limit = kin_cfg.get("viscosity_risk_limit_pa_s", 2.0)
    sim_gap_risk = min(1.0, max_visc / visc_limit) 
    
    w = kin_cfg.get("confidence_weighting")
    overall_score = 1.0 - (w["thermal"] * thermal_entropy + w["kinetic"] * (1.0 - k_certainty) + w["gap"] * sim_gap_risk)
    
    confidence = PhysicsConfidence(
        thermal_entropy=round(thermal_entropy, 3),
        kinetic_certainty=round(k_certainty, 3),
        sim_gap_risk=round(sim_gap_risk, 3),
        overall_score=round(max(0.0, overall_score), 3)
    )
            
    return all_results, final_traj, confidence
