import asyncio
import logging
import json
import os
from pathlib import Path
from typing import Any

from chemconsensus.tools.pubchem import get_compound_by_name
from chemconsensus.tools.thermo_db import THERMO_DB, ThermoProps
from chemconsensus.tools.physics_loader import physics_cfg

try:
    from rdkit import Chem
    from rdkit.Chem import Descriptors
except ImportError:
    Chem = None
    Descriptors = None

logger = logging.getLogger(__name__)


class ThermoFetcher:
    """Fetches and estimates thermodynamic properties dynamically."""

    def __init__(self):
        self._cache: dict[str, ThermoProps] = {}
        self._physics_config = physics_cfg.config
        # Pre-seed with existing DB
        from chemconsensus.tools.thermo_db import load_thermo_db
        load_thermo_db()
        for smiles, props in THERMO_DB.items():
            self._cache[smiles] = props

    async def fetch_props(self, smiles_or_name: str, is_aqueous: bool = True) -> ThermoProps | None:
        """Fetch or estimate properties for a given chemical."""
        smiles_key = f"{smiles_or_name}.aq" if is_aqueous else smiles_or_name
        
        # 1. Check local DB/Cache
        if smiles_key in self._cache:
            return self._cache[smiles_key]
        if smiles_or_name in self._cache:
            return self._cache[smiles_or_name]

        # 2. Try PubChem for exact matches
        try:
            pubchem_data = await asyncio.to_thread(get_compound_by_name, smiles_or_name)
            if pubchem_data and pubchem_data.canonical_smiles:
                c_smiles = pubchem_data.canonical_smiles
                c_key = f"{c_smiles}.aq" if is_aqueous else c_smiles
                if c_key in self._cache:
                    return self._cache[c_key]
                if c_smiles in self._cache:
                    return self._cache[c_smiles]
        except Exception as e:
            logger.debug(f"PubChem fetch failed for {smiles_or_name}: {e}")

        # 3. Fallback: Structural Estimation
        estimated = self._estimate_thermo(smiles_or_name, is_aqueous)
        if estimated:
            self._cache[smiles_key] = estimated
            
        return estimated

    def _estimate_thermo(self, smiles_or_name: str, is_aqueous: bool) -> ThermoProps | None:
        """Structural estimator using parametric bond-additivity constants."""
        if Chem is None:
            return None
            
        mol = Chem.MolFromSmiles(smiles_or_name)
        if not mol:
            return None
            
        # Physical Constants from Config
        bond_energies = self._physics_config.get("bond_contributions_kj_mol", {})
        solv_params = self._physics_config.get("solvation_params", {})
        fallback_e = bond_energies.get("unknown_fallback")
        
        est_dh = 0.0
        for bond in mol.GetBonds():
            a1 = bond.GetBeginAtom()
            a2 = bond.GetEndAtom()
            bt = bond.GetBondTypeAsDouble()
            
            syms = sorted([a1.GetSymbol(), a2.GetSymbol()])
            b_str = f"{syms[0]}-{syms[1]}"
            if bt == "double": b_str = b_str.replace("-", "=")
            
            if b_str in bond_energies:
                est_dh += bond_energies[b_str]
            elif f"{syms[1]}-{syms[0]}" in bond_energies:
                est_dh += bond_energies[f"{syms[1]}-{syms[0]}"]
            else:
                if fallback_e is None:
                     raise ValueError("Critical Audit Failure: 'unknown_fallback' bond energy missing from config.")
                est_dh += float(fallback_e)

        # Add H-bond contributions
        for atom in mol.GetAtoms():
            num_h = atom.GetTotalNumHs()
            sym = atom.GetSymbol()
            h_key = f"{sym}-H"
            if h_key in bond_energies:
                est_dh += bond_energies[h_key] * num_h

        # Solvation stabilization
        if is_aqueous:
            aq_stab = solv_params.get("aqueous_stabilization_kj_mol")
            if aq_stab is None:
                 raise ValueError("Critical Audit Failure: 'aqueous_stabilization_kj_mol' missing from config.")
            est_dh += float(aq_stab)

        # Phase 38+: Configurable Heuristics
        t_params = self._physics_config.get("thermo_estimation_parameters", {})
        cp_base = t_params.get("cp_baseline")
        cp_div = t_params.get("cp_atom_divisor")
        if cp_base is None or cp_div is None:
             raise ValueError("Critical Audit Failure: Thermo estimation parameters (cp) missing from config.")
        
        num_atoms = mol.GetNumAtoms()
        est_cp = float(cp_base) * (num_atoms / float(cp_div)) if num_atoms > 0 else float(cp_base)
        
        # Boiling point estimation
        wt = Descriptors.MolWt(mol)
        num_hetero = Descriptors.NumHeteroatoms(mol)
        
        intercept = solv_params.get("boiling_point_intercept")
        slope = solv_params.get("boiling_point_mass_slope")
        h_bonus = solv_params.get("boiling_point_hetero_bonus")
        
        if any(v is None for v in [intercept, slope, h_bonus]):
             raise ValueError("Critical Audit Failure: Boiling point constants missing from config.")
             
        est_tb = float(intercept) + (wt * float(slope)) + (num_hetero * float(h_bonus))
        
        return ThermoProps(
            name=f"Estimated [{smiles_or_name}]",
            smiles=smiles_or_name,
            phase="aq" if is_aqueous else "l",
            dH_f_298=round(est_dh, 1),
            Cp=round(est_cp, 2),
            density=solv_params.get("baseline_density_g_ml", 1.0),
            T_boil=round(est_tb, 1)
        )

# Singleton fetcher
default_thermo_fetcher = ThermoFetcher()
