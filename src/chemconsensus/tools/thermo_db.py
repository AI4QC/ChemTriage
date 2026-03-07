"""Local Thermodynamic Properties Database.

Contains standard enthalpies of formation (dH_f_298), heat capacities (Cp),
and phase transition data for common laboratory reagents.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class ThermoProps:
    """Thermodynamic properties of a single chemical species."""
    name: str                   # Common name
    smiles: str                 # Canonical SMILES for exact matching
    phase: str                  # Standard state phase at 298K: 's', 'l', 'g', 'aq'
    dH_f_298: float             # Standard enthalpy of formation at 298.15 K (kJ/mol)
    Cp: float                   # Specific heat capacity (J / (g * K))
    density: Optional[float]    # Density at 298K (g / mL) - useful for volume -> mass estimation
    T_boil: Optional[float]     # Boiling point in Celsius (None if decomposes before boiling or is a solid/gas)


# A small curated database of common reagents based on NIST WebBook data
THERMO_DB: dict[str, ThermoProps] = {
    # Solvents / Common Liquids
    "O": ThermoProps(
        name="Water", smiles="O", phase="l", dH_f_298=-285.83, Cp=4.18, density=1.00, T_boil=100.0
    ),
    
    # Acids (Aqueous standard states for neutralization calculations)
    "Cl.aq": ThermoProps(
        name="Hydrochloric Acid (aq)", smiles="Cl", phase="aq", dH_f_298=-167.16, Cp=4.18, density=1.19, T_boil=108.0
    ),
    "OS(=O)(=O)O.aq": ThermoProps(
        name="Sulfuric Acid (aq)", smiles="OS(=O)(=O)O", phase="aq", dH_f_298=-909.3, Cp=3.34, density=1.84, T_boil=300.0
    ),
    "O[N+](=O)[O-].aq": ThermoProps(
        name="Nitric Acid (aq)", smiles="O[N+](=O)[O-]", phase="aq", dH_f_298=-207.4, Cp=4.18, density=1.41, T_boil=120.0
    ),
    
    # Bases (Aqueous)
    "[OH-].[Na+].aq": ThermoProps(
        name="Sodium Hydroxide (aq)", smiles="[OH-].[Na+]", phase="aq", dH_f_298=-470.1, Cp=4.18, density=1.53, T_boil=140.0
    ),
    "[OH-].[K+].aq": ThermoProps(
        name="Potassium Hydroxide (aq)", smiles="[OH-].[K+]", phase="aq", dH_f_298=-482.4, Cp=4.18, density=1.46, T_boil=132.0
    ),

    # Salts (Aqueous products for neutralization)
    "[Cl-].[Na+].aq": ThermoProps(
        name="Sodium Chloride (aq)", smiles="[Cl-].[Na+]", phase="aq", dH_f_298=-407.3, Cp=4.18, density=1.20, T_boil=108.0
    ),
    "[Cl-].[K+].aq": ThermoProps(
        name="Potassium Chloride (aq)", smiles="[Cl-].[K+]", phase="aq", dH_f_298=-419.5, Cp=4.18, density=1.16, T_boil=108.0
    ),
    
    # Generic proxy for organics (approximation to prevent crash if not found)
    "GENERIC_ORGANIC": ThermoProps(
        name="Generic Organic Solvent", smiles="*C*", phase="l", dH_f_298=-250.0, Cp=2.00, density=0.85, T_boil=80.0
    )
}

def lookup_thermo(smiles: str, is_aqueous: bool = True) -> ThermoProps | None:
    """Lookup thermodynamic data by SMILES.
    
    Defaults to matching explicitly mapped '.aq' species if requested.
    """
    if is_aqueous and f"{smiles}.aq" in THERMO_DB:
        return THERMO_DB[f"{smiles}.aq"]
    
    if smiles in THERMO_DB:
        return THERMO_DB[smiles]
        
    return None
