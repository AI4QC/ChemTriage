import logging
from typing import Any

logger = logging.getLogger(__name__)

def predict_boiling_point(reagent_names: list[str], physics_config: dict[str, Any], parse_smiles_func: Any = None) -> float:
    """Enhanced boiling point prediction with mass and heteroatom scaling."""
    bp_cfg = physics_config.get("boiling_point_settings", {})
    known_bps = bp_cfg.get("boiling_points_known", {})
    baseline = bp_cfg.get("boiling_point_intercept", 100.0)
    
    total_bp = 0.0
    count = 0
    
    for name in reagent_names:
        bp_r = baseline
        low_name = name.lower()
        
        # 1. Exact or keyword matches from config
        found = False
        for kw, val in known_bps.items():
            if kw in low_name:
                bp_r = val
                found = True
                break
        
        if not found and parse_smiles_func:
            # 2. Heuristic derivation
            smi = parse_smiles_func(name)
            if smi:
                try:
                    from rdkit import Chem
                    from rdkit.Chem import Descriptors
                    mol = Chem.MolFromSmiles(smi)
                    if mol:
                        mw = Descriptors.MolWt(mol)
                        bp_r = baseline + (mw * bp_cfg.get("boiling_point_mass_slope", 0.1))
                        num_h = Descriptors.NumHeteroatoms(mol)
                        bp_r += (num_h * bp_cfg.get("boiling_point_hetero_bonus", 5.0))
                except ImportError:
                    pass
        
        total_bp += bp_r
        count += 1
        
    return (total_bp / max(1, count)) if count > 0 else baseline

def calculate_pressure(gas_moles: float, temperature_k: float, volume_l: float, physics_config: dict[str, Any]) -> float:
    """Calculate pressure using Ideal Gas Law."""
    env_props = physics_config.get("environment_physics", {})
    kin_cfg = physics_config.get("kinetics_settings", {})
    
    R = kin_cfg.get("gas_constant_r", 0.008314) # kJ/mol*K
    delta_p = (gas_moles * R * temperature_k) / max(0.001, volume_l)
    
    p_atm = env_props.get("standard_atmo_pressure_bar", 1.01325)
    return p_atm + delta_p
