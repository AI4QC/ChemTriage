import math
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

def predict_kinetics_arrhenius(reagent_names: list[str], physics_config: dict[str, Any]) -> tuple[float, float]:
    """Predict Activation Energy (Ea) and Pre-exponential factor (Log A)."""
    kin_cfg = physics_config.get("kinetics_settings", {})
    known_kinetics = kin_cfg.get("known_kinetics", {})
    low_reagents = [r.lower() for r in reagent_names]
    
    # 1. Structured Lookup
    for r in low_reagents:
        if r in known_kinetics:
            data = known_kinetics[r]
            return data["ea"], data["log_a"]
            
    # 2. Heuristic Fallback
    ea = kin_cfg.get("default_ea", 50.0)
    log_a = kin_cfg.get("default_log_a", 8.0)
    
    heuris_cfg = physics_config.get("simulation_heuristics", {})
    
    # Acid-Base Neutralization
    acid_kw = heuris_cfg.get("acid_keywords", [])
    base_kw = heuris_cfg.get("base_keywords", [])
    if any(kw.lower() in r for r in low_reagents for kw in acid_kw) and \
       any(kw.lower() in r for r in low_reagents for kw in base_kw):
        ea = kin_cfg.get("neutralization_ea", 10.0)
        log_a = kin_cfg.get("neutralization_log_a", 12.0)
        
    # Redox
    redox_kw = heuris_cfg.get("redox_keywords", [])
    if any(kw.lower() in r for r in low_reagents for kw in redox_kw):
        ea = kin_cfg.get("redox_ea", 40.0)
        log_a = kin_cfg.get("redox_log_a", 10.0)
        
    return ea, log_a

def calculate_trommsdorff_acceleration(
    k_val: float, 
    viscosity: float, 
    visc_threshold: float, 
    is_autocatalytic: bool, 
    has_explosive_motif: bool,
    accel_cap: float
) -> float:
    """Apply Trommsdorff Effect (Auto-acceleration) based on viscosity."""
    if viscosity >= visc_threshold:
        # Simple exponential acceleration model
        accel_factor = math.exp(2 * (viscosity / visc_threshold - 1.0))
        if is_autocatalytic or has_explosive_motif:
            return k_val * min(accel_factor, float(accel_cap))
    return k_val

def predict_viscosity_increase(reagent_names: list[str], physics_config: dict[str, Any]) -> float:
    """Estimate viscosity increase due to polymerization or reagent properties."""
    kin_cfg = physics_config.get("kinetics_settings", {})
    base_visc = kin_cfg.get("viscosity_baseline_pa_s", 0.001)
    
    reagents_str = "".join(reagent_names).lower()
    polym_kws = physics_config.get("simulation_heuristics", {}).get("polymer_keywords", [])
    
    visc = base_visc
    if any(kw in reagents_str for kw in polym_kws):
        visc *= 100.0 # Extreme increase for polymerization
        
    # Reagent-specific viscosity
    reagent_data = physics_config.get("reagent_properties", {})
    for name in reagent_names:
        props = reagent_data.get(name.lower(), {})
        visc += props.get("viscosity_contrib", 0.0)
        
    return visc
