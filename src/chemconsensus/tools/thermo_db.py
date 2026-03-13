"""Local Thermodynamic Properties Database.

Contains standard enthalpies of formation (dH_f_298), heat capacities (Cp),
and phase transition data for common laboratory reagents.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Optional, Dict, List
from pathlib import Path
from chemconsensus.tools.physics_loader import physics_cfg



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

# Thermal Registry loaded from physics_engine.json
THERMO_DB: Dict[str, ThermoProps] = {}

def load_thermo_db():
    """Load the thermodynamic database from central physics config."""
    global THERMO_DB
    if THERMO_DB:
        return
        
    db = physics_cfg.get("thermo_database", {})
    for k, v in db.items():
        THERMO_DB[k] = ThermoProps(**v)

def lookup_thermo(smiles: str, is_aqueous: bool = True) -> ThermoProps | None:
    """Lookup thermodynamic data by SMILES.
    
    Defaults to matching explicitly mapped '.aq' species if requested.
    """
    load_thermo_db()
    
    if is_aqueous and f"{smiles}.aq" in THERMO_DB:
        return THERMO_DB[f"{smiles}.aq"]
    
    if smiles in THERMO_DB:
        return THERMO_DB[smiles]
        
    return None
