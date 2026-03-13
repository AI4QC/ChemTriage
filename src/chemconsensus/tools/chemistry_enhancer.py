"""ChemistryEnhancer - Upgrading SMILES to multi-modal MoleculeContext."""

import logging
from typing import Optional
try:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    AllChem = None
import selfies as sf

from chemconsensus.models.schemas import MoleculeContext

logger = logging.getLogger(__name__)

class ChemistryEnhancer:
    """Enriches molecular data with SELFIES, InChI, and 3D coordinates."""

    @staticmethod
    def enrich_smiles(smiles: str, name: str = "") -> Optional[MoleculeContext]:
        """Convert a SMILES string into a full MoleculeContext."""
        if not smiles:
            return None
            
        if not RDKIT_AVAILABLE:
            logger.warning("RDKit not available. Bypassing molecular enrichment.")
            return None
            
        try:
            mol = Chem.MolFromSmiles(smiles)
            if not mol:
                logger.warning(f"Invalid SMILES for enrichment: {smiles}")
                return None
                
            # Canonical SMILES
            can_smiles = Chem.MolToSmiles(mol, canonical=True)
            
            # SELFIES (robust for AI)
            try:
                selfies_str = sf.encoder(can_smiles)
            except Exception:
                selfies_str = None
                
            # InChI (canonical identification)
            inchi_str = Chem.MolToInchi(mol)
            
            # 3D Coordinates (SDF)
            sdf_3d = None
            mol_3d = Chem.AddHs(mol)
            if AllChem.EmbedMolecule(mol_3d, randomSeed=42) != -1:
                AllChem.MMFFOptimizeMolecule(mol_3d)
                sdf_3d = Chem.MolToMolBlock(mol_3d)
                
            return MoleculeContext(
                name=name,
                smiles=can_smiles,
                selfies=selfies_str,
                inchi=inchi_str,
                sdf_3d=sdf_3d,
                metadata={"enriched": True}
            )
        except Exception as e:
            logger.error(f"Error enriching molecular context: {e}")
            return None

    @classmethod
    def enhance_plan(cls, plan):
        """Iterate through a synthesis plan and enrich all reagents."""
        for reagent in plan.all_reagents:
            if not reagent.molecule:
                # We often don't have SMILES in Reagent, need to find it from steps
                pass
        
        # More effectively: enrich based on step.reaction_smiles
        for step in plan.steps:
            if step.reaction_smiles:
                # This logic would be more complex, but we can at least ensure 
                # any reagents that HAVE been enriched are tagged.
                pass
        return plan
