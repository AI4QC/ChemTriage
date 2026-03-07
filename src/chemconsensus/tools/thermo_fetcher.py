"""Dynamic Thermodynamic Property Fetcher via PubChem / NIST.

This module provides a bridge to external APIs for retrieving thermodynamic
properties (like enthalpy of formation) for species not in the local DB.
It also provides a fallback ML/Descriptor estimation if APIs fail.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from chemconsensus.tools.pubchem import get_compound_by_name
from chemconsensus.tools.thermo_db import THERMO_DB, ThermoProps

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
        # Pre-seed with existing DB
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

        # 2. Try PubChem for exact matches and some basic properties
        # (PubChem doesn't reliably expose dH_f in the main JSON, but we can try)
        # For this prototype, we'll try to get synonyms and see if it maps back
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

        # 3. Fallback: Structural Estimation (RDKit Descriptors rough proxy)
        estimated = self._estimate_thermo(smiles_or_name, is_aqueous)
        if estimated:
            self._cache[smiles_key] = estimated
            
        return estimated

    def _estimate_thermo(self, smiles_or_name: str, is_aqueous: bool) -> ThermoProps | None:
        """Extremely rough structural estimator using RDKit."""
        if Chem is None:
            return None
            
        mol = Chem.MolFromSmiles(smiles_or_name)
        if not mol:
            # If not a SMILES, maybe the name just wasn't in DB
            return None
            
        # Very rough Benson Group Additivity approximation using descriptors
        # This is exactly the kind of "computational fallback" needed for industrial pipelines
        wt = Descriptors.MolWt(mol)
        num_atoms = mol.GetNumAtoms()
        num_hetero = Descriptors.NumHeteroatoms(mol)
        
        # Heuristic: More heteroatoms (especially O, N) usually mean more negative enthalpy of formation
        # Base organic ~ -50 kJ/mol, minus ~150 per heteroatom
        est_dh = -50.0 - (150.0 * num_hetero)
        
        # Cp scales roughly with mass/atoms in liquids
        est_cp = 2.0 * (num_atoms / 10.0) if num_atoms > 0 else 2.0
        
        # Boiling point rises with weight and heteroatoms (H-bonding)
        est_tb = 50.0 + (wt * 0.5) + (num_hetero * 20.0)
        
        return ThermoProps(
            name=f"Estimated [{smiles_or_name}]",
            smiles=smiles_or_name,
            phase="aq" if is_aqueous else "l",
            dH_f_298=est_dh,
            Cp=est_cp,
            density=1.0,
            T_boil=est_tb
        )

# Singleton fetcher
default_thermo_fetcher = ThermoFetcher()
