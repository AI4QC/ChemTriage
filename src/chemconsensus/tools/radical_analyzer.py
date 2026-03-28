"""Radical stability analysis via SMARTS pattern matching.

Extracted from simulator.py to reduce module size (Phase 2A refactor).
"""

from __future__ import annotations

import logging
from typing import Any

from chemconsensus.tools.physics import thermo

logger = logging.getLogger(__name__)


class RadicalAnalyzer:
    """Identifies structurally unstable or explosive intermediates via SMARTS matching."""

    def __init__(self, physics_config: dict[str, Any], rad_patterns: dict[str, Any]):
        self.physics_config = physics_config
        self._rad_patterns = rad_patterns

    def check_radical_stability(
        self, mols: list[Any]
    ) -> tuple[list[dict[str, Any]], float]:
        """Identify structurally unstable or explosive intermediates via SMARTS pattern matching.

        This method anchors the safety review in physical stability by detecting
        known high-energy structural motifs that pose an explosion risk.

        Args:
            mols: A list of RDKit molecule objects representing the reagents/intermediates.

        Returns:
            A tuple of (hazards list, numerical stability_score [0.0 - 1.0]).
        """
        hazards = []
        stability_score = 1.0

        p_cfg = self.physics_config.get("agent_thresholds", {})
        penalty_step = p_cfg.get("stability_penalty_per_motif", 0.2)

        for mol in mols:
            matched_motifs = []
            for name, pat in self._rad_patterns.items():
                if pat and mol.HasSubstructMatch(pat):
                    matched_motifs.append(name)
                    stability_score = max(0.0, stability_score - float(penalty_step))

            if matched_motifs:
                hazards.append({
                    "type": "MECHANISTIC_INSTABILITY",
                    "severity": "CRITICAL",
                    "description": (
                        f"MECHANISTIC PRIOR ALERT: Detected explosive or radically unstable "
                        f"structural motifs {matched_motifs}. These intermediates represent "
                        f"significant high-energy potential unintended by textual heuristics."
                    ),
                    "recommendation": (
                        "Perform micro-scale synthesis OR use extreme safety shielding. "
                        "Radical inhibitors must be present if applicable."
                    ),
                })

        # Bond-based Energetics Proxy (Reaction Exothermicity)
        total_bde_penalty = sum(
            thermo.estimate_bde_enthalpy(mol, self.physics_config) for mol in mols
        )
        bde_thresh = p_cfg.get("bde_hazard_threshold", 500.0)

        if total_bde_penalty > bde_thresh:
            stability_score = max(0.0, stability_score - 0.3)
            hazards.append({
                "type": "ENERGETIC_UNSTABLE",
                "severity": "HIGH",
                "description": (
                    f"ENERGETICS ALERT: Highly unstable bond configuration detected "
                    f"(BDE Penalty Sum: {total_bde_penalty}). This suggests an energetically "
                    f"unstable intermediate or high-energy reaction manifold."
                ),
                "recommendation": (
                    f"Use blast shielding and restrict scale to "
                    f"< {p_cfg.get('master_researcher_micro_mg', 50.0)}mg."
                ),
            })

        return hazards, round(stability_score, 3)
