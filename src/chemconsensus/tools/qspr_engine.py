import math
import logging
from typing import Any
from rdkit import Chem
from rdkit.Chem import Descriptors
from chemconsensus import constants

logger = logging.getLogger(__name__)

class QSPREngine:
    """
    Phase 41: Quantitative Structure-Property Relationship (QSPR) Engine.
    Provides physical property proxies based on molecular descriptors instead of keyword matching.
    """

    @staticmethod
    def estimate_viscosity_pa_s(mol: Chem.Mol) -> float:
        """
        Estimate dynamic viscosity based on LabuteASA, TPSA, and MolWt.
        A heuristic proxy for 'bulkiness' and 'polarity'.
        """
        if not mol:
            return constants.Viscosity_Ref_Pa_s

        mw = Descriptors.MolWt(mol)
        tpsa = Descriptors.TPSA(mol)
        asa = Descriptors.LabuteASA(mol)
        
        # Heuristic model: Viscosity increases with MW and TPSA (polarity/hydrogen bonding)
        # Log-linear scaling as a proxy for rheological behavior
        # Base viscosity is constants.Viscosity_Ref_Pa_s (approx water)
        
        # log_eta ~ a*MW + b*TPSA + c*ASA
        # We target constants.Viscosity_Polymer_Limit for large, complex structures
        
        score = (mw * 0.005) + (tpsa * 0.02) + (asa * 0.001)
        eta = constants.Viscosity_Ref_Pa_s * math.exp(min(score, 10.0))
        
        return min(eta, constants.Viscosity_Polymer_Limit)

    @staticmethod
    def estimate_ea_adjustment_kj(mol: Chem.Mol) -> float:
        """
        Estimate Activation Energy (Ea) adjustment based on molecular complexity.
        Higher complexity often correlates with more sterically hindered or stable states.
        """
        if not mol:
            return 0.0
        
        # Molecular Complexity (BertzCT) is a good proxy for 'synthetic difficulty/stability'
        complexity = Descriptors.BertzCT(mol)
        
        # Heuristic: More complex molecules might have slightly higher baseline Ea
        # due to steric effects or more stable configurations.
        # This is a delta adjustment to the baseline EA_BASELINE_KJ.
        adjustment = (complexity / 1000.0) * 5.0 # Max ~5-10 kJ shift
        
        return min(adjustment, 20.0)

    @staticmethod
    def detect_synergistic_risk_score(mols: list[Chem.Mol]) -> float:
        """
        Calculate a 'Interaction Entropy' score between multiple species.
        High diversity in functional groups + high concentrations = higher score.
        """
        if not mols or len(mols) < 2:
            return 0.0
            
        total_tpsa = sum(Descriptors.TPSA(m) for m in mols)
        total_rotatable = sum(Descriptors.NumRotatableBonds(m) for m in mols)
        
        # Interaction proxy: Polarity density * freedom of movement
        score = (total_tpsa / len(mols)) * (total_rotatable / 10.0)
        
        return score
