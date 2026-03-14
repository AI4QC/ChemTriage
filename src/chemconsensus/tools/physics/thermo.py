import asyncio
import logging
import re
from typing import Any, Optional
from chemconsensus.models.schemas import ActionDirective, EnvironmentContext

logger = logging.getLogger(__name__)

async def resolve_step_moles(reagents: list[dict[str, Any]], physics_config: dict[str, Any], parse_smiles_func: Any) -> tuple[float, float]:
    """Resolve total moles and total mass from reagent definitions."""
    total_mass_g = 0.0
    total_moles = 0.0
    
    reagent_data = physics_config.get("reagent_properties", {})
    
    for r in reagents:
        if isinstance(r, dict):
            name = r.get("name", "").lower()
            quantity = r.get("quantity", "")
        else:
            name = str(r).lower()
            quantity = ""
        
        qty_val, unit = parse_quantity(quantity)
        
        if qty_val == 0.0:
            props = reagent_data.get(name, {})
            qty_val = 0.1 * (props.get("mw", 100.0))
            unit = "g"
        
        props = reagent_data.get(name, {})
        mw = props.get("mw")
        
        if mw is None:
            smi = parse_smiles_func(name)
            if smi:
                from rdkit import Chem
                from rdkit.Chem import Descriptors
                def get_mw(smiles):
                    m = Chem.MolFromSmiles(smiles)
                    return Descriptors.MolWt(m) if m else 100.0
                mw = await asyncio.to_thread(get_mw, smi)
        
        mw = mw or 100.0
        density = props.get("density", 1.00)
        
        mass_g = 0.0
        unit = unit.lower()
        if unit == "ml":
            mass_g = qty_val * density
        elif unit == "g":
            mass_g = qty_val
        elif unit == "mg":
            mass_g = qty_val / 1000.0
        elif unit == "l":
            mass_g = qty_val * 1000.0 * density
        
        total_mass_g += mass_g
        total_moles += (mass_g / mw)
        
    return total_mass_g, total_moles

def parse_quantity(qty_str: str) -> tuple[float, str]:
    """Parse quantity string like '10 mL' or '5 g' into (value, unit)."""
    if not qty_str: return 0.0, ""
    match = re.search(r"([\d\.]+)\s*([a-zA-Z]+)", qty_str)
    if match:
        return float(match.group(1)), match.group(2).lower()
    return 0.0, ""

async def get_rag_enthalpy(equation: str, config: Any) -> Optional[float]:
    """Retrieve reaction enthalpy using RAG."""
    from chemconsensus.tools.rag import search_manuals, COLLECTION_THERMO
    logger.debug(f"  [DEBUG] RAG Query for dH_rxn: enthalpy of {equation}")
    
    rag_results = await asyncio.to_thread(search_manuals, f"reaction enthalpy for equation: {equation}", top_k=5, collection_name=COLLECTION_THERMO)
    
    for snippet in rag_results:
        for rxn_block in re.split(r"---", snippet):
            match_eq = re.search(r"REACTION:\s*([^\n\r]*)", rxn_block, re.IGNORECASE)
            if match_eq:
                found_eq = match_eq.group(1).strip().lower().replace(" ", "")
                norm_eq = equation.lower().replace(" ", "")
                
                if found_eq == norm_eq or norm_eq in found_eq or found_eq in norm_eq:
                    match_val = re.search(r"ENTHALPY:\s*([-+]?\d*\.?\d+)\s*kJ/mol", rxn_block, re.IGNORECASE)
                    if match_val:
                        return float(match_val.group(1))
    return None

def estimate_bde_enthalpy(mol: Any, physics_config: dict[str, Any]) -> float:
    """Estimate the standard enthalpy of formation (dH_f) using Bond Dissociation Energy (BDE) proxies."""
    from rdkit.Chem import Descriptors
    from rdkit import Chem
    
    heuris_cfg = physics_config.get("simulation_heuristics", {})
    
    # Penalize unstable bonds (shifted to positive regions for formation enthalpy)
    penalty = 0.0
    smarts_penalties = heuris_cfg.get("bde_enthalpy_penalties", {})
    
    # Add constant-based defaults if not in JSON
    if "[N]~[N]" not in smarts_penalties:
        smarts_penalties["[N]~[N]"] = 100.0
    if "[O]~[O]" not in smarts_penalties:
        smarts_penalties["[O]~[O]"] = 200.0
    
    for smarts, val in smarts_penalties.items():
        pat = Chem.MolFromSmarts(smarts)
        if pat:
            matches = len(mol.GetSubstructMatches(pat))
            penalty += matches * val
            
    # Base organic ~ -100 kJ/mol, minus heteroatom stability, plus unstable bond penalties
    wt = Descriptors.MolWt(mol)
    mass_slope = heuris_cfg.get("bde_mass_slope", 0.01)
    return (0.0 - 100.0) + (wt * mass_slope) + penalty
