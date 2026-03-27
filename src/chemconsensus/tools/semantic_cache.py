"""Semantic Caching for Chemical Synthesis Plans.

Caches safety reports and arbiter decisions based on synthesis plan similarity
to reduce latency and API costs.
"""

from __future__ import annotations

import json
import logging
import hashlib
import os
import datetime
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

    def _generate_key(self, plan: SynthesisPlan, environment: Any | None = None) -> str:
        """Generate a stable semantic hash for a synthesis plan and environment."""
        # 1. Resolve all reagents to canonical molecular descriptors to follow "Absolute Zero" (name invariance)
        fingerprints = []
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem
            from rdkit.Chem import rdFingerprintGenerator
            RDKIT_AVAILABLE = True
        except ImportError:
            RDKIT_AVAILABLE = False
            Chem = None
            AllChem = None
        
        for r in plan.all_reagents:
            # Try to get SMILES via simulator
            smi = None
            if self.simulator:
                smi = self.simulator.parse_smiles(r.name)
            
            # Phase 42: Robust identifier resolution
            mol = None
            if RDKIT_AVAILABLE:
                mol = Chem.MolFromSmiles(smi) if smi else None
                if not mol:
                    # Late-stage fallback: try to parse name as SMILES directly.
                    # Suppress RDKit C++ warnings for speculative parses of plain names.
                    from rdkit import RDLogger as _RDLogger
                    _RDLogger.DisableLog('rdApp.*')
                    mol = Chem.MolFromSmiles(r.name)
                    _RDLogger.EnableLog('rdApp.*')
            
            if RDKIT_AVAILABLE and mol:
                # Phase 2: Industrial-grade Morgan Fingerprint (Radius 2, 2048 bits)
                morgan_gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
                fp = morgan_gen.GetFingerprintAsNumPy(mol)
                fingerprints.append("".join(str(b) for b in fp))
            else:
                # Robust fallback: SHA256 of cleaned name ensures consistency without hallucinations
                fingerprints.append(hashlib.sha256(r.name.lower().strip().encode()).hexdigest())
        
        fingerprints.sort() # Ensure reagent order invariance
        
        identity = {
            "objective": plan.objective.lower().strip() if plan.objective else "",
            "reagents_fingerprint": fingerprints,
            "steps_count": len(plan.steps),
            "environment": {}
        }
        
        if environment:
            identity["environment"] = {
                "temperature": round(getattr(environment, "temperature_celsius", 22.0), 1),
                "humidity": round(getattr(environment, "humidity_percent", 45.0), 1),
                "fume_hood": getattr(environment, "fume_hood_status", "operational"),
                "glovebox": getattr(environment, "glovebox_available", True),
            }
        
        serialized = json.dumps(identity, sort_keys=True)
        return hashlib.sha256(serialized.encode()).hexdigest()

    def get_result(self, plan: SynthesisPlan, environment: Any | None = None) -> Optional[ConsensusResult]:
        """Retrieve a cached consensus result."""
        # Phase 43: Prevent cache interference in tests
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return None
            
        key = self._generate_key(plan, environment)
        if key in self.cache:
            data = self.cache[key]
            if "decision_result" in data:
                logger.info(f"Semantic cache HIT for plan: {plan.title}")
                return ConsensusResult.model_validate(data["decision_result"])
        return None

    def set_result(self, plan: SynthesisPlan, environment: Any | None, result: ConsensusResult):
        """Store a consensus result in cache."""
        import datetime
        try:
            from datetime import UTC
            now = datetime.datetime.now(UTC)
        except ImportError:
            import datetime as dt
            now = dt.datetime.now(dt.timezone.utc)
            
        key = self._generate_key(plan, environment)
        self.cache[key] = {
            "decision_result": result.model_dump(),
            "timestamp": now.isoformat()
        }
        if self.cache_file:
            self.save()

    def load(self):
        """Load cache from disk."""
        try:
            if self.cache_file and os.path.exists(self.cache_file):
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
