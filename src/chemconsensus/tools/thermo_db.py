"""Local Thermodynamic Properties Database.

Contains standard enthalpies of formation (dH_f_298), heat capacities (Cp),
and phase transition data for common laboratory reagents.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional, Dict
from pathlib import Path
from chemconsensus import constants


@dataclass
class ThermoProps:
    """Thermodynamic properties of a single chemical species."""
    name: str                   # Common name
    smiles: str                 # Canonical SMILES for exact matching
    phase: str                  # Standard state phase at STP
    dH_f_298: float             # Standard enthalpy of formation at STP (kJ/mol)
    Cp: float                   # Specific heat capacity (J / (g * K))
    density: Optional[float]    # Density at STP (g / mL)
    T_boil: Optional[float]     # Boiling point in Celsius

# Singleton registry loaded from physics_engine.json
_THERMO_REGISTRY: Dict[str, ThermoProps] = {}

def _load_registry():
    """Load the thermodynamic database from physics_engine.json."""
    global _THERMO_REGISTRY
    if _THERMO_REGISTRY:
        return
        
    root = Path(__file__).resolve().parent.parent.parent.parent
    config_path = root / "data" / "physics_engine.json"
    
    if config_path.exists():
        try:
            with open(config_path, "r") as f:
                data = json.load(f)
                db = data.get("thermo_database", {})
                for k, v in db.items():
                    _THERMO_REGISTRY[k] = ThermoProps(**v)
        except Exception:
            pass

def lookup_thermo(smiles: str, is_aqueous: bool = True) -> ThermoProps | None:
    """Lookup thermodynamic data by SMILES.
    
    Defaults to matching explicitly mapped '.aq' species if requested.
    """
    _load_registry()
    
    if is_aqueous and f"{smiles}.aq" in _THERMO_REGISTRY:
        return _THERMO_REGISTRY[f"{smiles}.aq"]
    
    if smiles in _THERMO_REGISTRY:
        return _THERMO_REGISTRY[smiles]
        
    return None
