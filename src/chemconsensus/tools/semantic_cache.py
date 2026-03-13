"""Semantic Caching for Chemical Synthesis Plans.

Caches safety reports and arbiter decisions based on synthesis plan similarity
to reduce latency and API costs.
"""

from __future__ import annotations

import json
import logging
import hashlib
import os
from typing import Any, Dict, Optional

from chemconsensus.models.schemas import ConsensusResult, SafetyReport, SynthesisPlan

logger = logging.getLogger(__name__)

class SemanticCache:
    """Caching layer for synthesis plans."""

    def __init__(self, cache_file: str | None = None, simulator: Any | None = None):
        self.cache_file = cache_file
        self.cache: Dict[str, Any] = {}
        self.simulator = simulator
        
        from chemconsensus.tools.surrogate_model import surrogate_registry
        self.surrogate = surrogate_registry.enthalpy_surrogate
        
        if cache_file:
            self.load()

    def _generate_key(self, plan: SynthesisPlan) -> str:
        """Generate a stable semantic hash for a synthesis plan."""
        # 1. Resolve all reagents to canonical molecular descriptors to follow "Absolute Zero" (name invariance)
        descriptors = []
        for r in plan.all_reagents:
            # Try to get SMILES via simulator
            smi = self.simulator.parse_smiles(r.name) if self.simulator else r.name
            
            # Use surrogate to get a "Molecular Fingerprint" (MW + Atoms)
            from rdkit import Chem
            from rdkit.Chem import Descriptors
            mol = Chem.MolFromSmiles(smi) if (smi and Chem) else None
            
            if mol:
                desc = (
                    round(Descriptors.MolWt(mol), 1),
                    mol.GetNumHeavyAtoms(),
                    Descriptors.NumHeteroatoms(mol)
                )
            else:
                desc = (r.name.lower().strip(),) # Fallback to name if RDKit fails
            descriptors.append(desc)
        
        descriptors.sort() # Ensure reagent order invariance
        
        identity = {
            "objective": plan.objective.lower().strip(),
            "reagents_fingerprint": descriptors,
            "steps_count": len(plan.steps)
        }
        
        serialized = json.dumps(identity, sort_keys=True)
        return hashlib.sha256(serialized.encode()).hexdigest()

    def get_result(self, plan: SynthesisPlan) -> Optional[ConsensusResult]:
        """Retrieve a cached consensus result."""
        key = self._generate_key(plan)
        if key in self.cache:
            data = self.cache[key]
            if "decision_result" in data:
                logger.info(f"Semantic cache HIT for plan: {plan.title}")
                return ConsensusResult.model_validate(data["decision_result"])
        return None

    def set_result(self, plan: SynthesisPlan, result: ConsensusResult):
        """Store a consensus result in cache."""
        key = self._generate_key(plan)
        self.cache[key] = {
            "decision_result": result.model_dump(),
            "timestamp": "now" # In a real implementation, use actual timestamps
        }
        if self.cache_file:
            self.save()

    def load(self):
        """Load cache from disk."""
        try:
            import os
            if os.path.exists(self.cache_file):
                with open(self.cache_file, "r") as f:
                    self.cache = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load semantic cache: {e}")

    def save(self):
        """Save cache to disk."""
        try:
            with open(self.cache_file, "w") as f:
                json.dump(self.cache, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save semantic cache: {e}")

# Global singleton
cache_instance = SemanticCache(cache_file=".chemconsensus_cache.json")
