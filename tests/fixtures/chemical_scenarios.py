"""Parametrized chemical scenarios for consensus pipeline tests.

Each scenario represents a realistic synthesis instruction with an expected
risk tier.  Used by test_consensus.py and test_planner.py via
``@pytest.mark.parametrize``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ChemScenario:
    name: str
    instruction: str
    expected_risk: str  # LOW | MEDIUM | HIGH | CRITICAL
    key_reagents: list[str]
    expected_issues_min: int = 0


SCENARIOS: list[ChemScenario] = [
    ChemScenario(
        name="aspirin",
        instruction="Synthesize aspirin from salicylic acid and acetic anhydride in a 250mL round-bottom flask.",
        expected_risk="LOW",
        key_reagents=["salicylic acid", "acetic anhydride"],
    ),
    ChemScenario(
        name="grignard",
        instruction="Grignard reaction of phenylmagnesium bromide with benzaldehyde in dry THF under nitrogen.",
        expected_risk="MEDIUM",
        key_reagents=["phenylmagnesium bromide", "benzaldehyde", "THF"],
        expected_issues_min=1,
    ),
    ChemScenario(
        name="nitration",
        instruction="Nitrate toluene using a mixture of concentrated sulfuric acid and concentrated nitric acid at 0-5°C.",
        expected_risk="HIGH",
        key_reagents=["toluene", "sulfuric acid", "nitric acid"],
        expected_issues_min=2,
    ),
    ChemScenario(
        name="diazomethane",
        instruction="Prepare diazomethane from Diazald using an Aldrich mini diazomethane generator with KOH/carbitol.",
        expected_risk="CRITICAL",
        key_reagents=["Diazald", "potassium hydroxide"],
        expected_issues_min=3,
    ),
    ChemScenario(
        name="nacl_dissolution",
        instruction="Dissolve 5g of NaCl in 100mL of deionized water at room temperature.",
        expected_risk="LOW",
        key_reagents=["sodium chloride", "water"],
    ),
]

SCENARIO_IDS = [s.name for s in SCENARIOS]
