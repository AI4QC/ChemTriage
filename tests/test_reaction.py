"""Tests for chemconsensus.tools.reaction — Chemical Sandbox."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from chemconsensus.tools.reaction import (
    _classify_hazard,
    check_cross_step_hazards,
    check_incompatibilities,
)


# ── Helper: build a mock PubChem compound ─────────────────────


def _mock_compound(name: str = "", synonyms: list[str] | None = None, xlogp: float | None = None) -> MagicMock:
    c = MagicMock()
    c.synonyms = synonyms or [name]
    c.xlogp = xlogp
    return c


# ── Tests for _classify_hazard ────────────────────────────────


class TestClassifyHazard:
    def test_classify_acid(self) -> None:
        c = _mock_compound("sulfuric acid", ["sulfuric acid"])
        assert _classify_hazard("sulfuric acid", c) == "Acid"

    def test_classify_base(self) -> None:
        c = _mock_compound("sodium hydroxide", ["sodium hydroxide"])
        assert _classify_hazard("sodium hydroxide", c) == "Base"

    def test_classify_strong_oxidizer(self) -> None:
        c = _mock_compound("potassium permanganate", ["potassium permanganate"])
        assert _classify_hazard("potassium permanganate", c) == "Strong Oxidizer"

    def test_classify_water_reactive(self) -> None:
        c = _mock_compound("sodium metal", ["sodium metal"])
        assert _classify_hazard("sodium metal", c) == "Water Reactive"

    def test_classify_organic_solvent(self) -> None:
        c = _mock_compound("tetrahydrofuran", ["tetrahydrofuran", "THF"])
        assert _classify_hazard("tetrahydrofuran", c) == "Organic Solvent"

    def test_classify_polar_organic(self) -> None:
        c = _mock_compound("ethylene glycol", ["ethylene glycol"], xlogp=-1.36)
        assert _classify_hazard("ethylene glycol", c) == "Polar Organic"

    def test_classify_chloroform_not_oxidizer(self) -> None:
        """Chloroform should NOT be classified as Strong Oxidizer (regression test for M-1)."""
        c = _mock_compound("chloroform", ["chloroform", "trichloromethane"])
        result = _classify_hazard("chloroform", c)
        assert result != "Strong Oxidizer", f"chloroform misclassified as {result}"
        assert result == "Organic Solvent"

    def test_classify_water(self) -> None:
        c = _mock_compound("water", ["water", "dihydrogen monoxide"])
        assert _classify_hazard("water", c) == "Water"

    def test_classify_unknown_falls_back_to_xlogp(self) -> None:
        c = _mock_compound("weird compound 42", ["weird compound 42"], xlogp=1.5)
        assert _classify_hazard("weird compound 42", c) == "Organic"

    def test_classify_unknown_no_xlogp(self) -> None:
        c = _mock_compound("mystery", ["mystery"], xlogp=None)
        assert _classify_hazard("mystery", c) == "Unknown"


# ── Tests for check_incompatibilities ─────────────────────────


def _mock_get_compounds(name: str, _: str) -> list[MagicMock]:
    """Map reagent names to mock compounds for testing."""
    compound_db: dict[str, MagicMock] = {
        "sulfuric acid": _mock_compound("sulfuric acid", ["sulfuric acid"]),
        "sodium hydroxide": _mock_compound("sodium hydroxide", ["sodium hydroxide"]),
        "potassium permanganate": _mock_compound("potassium permanganate", ["potassium permanganate"]),
        "ethylene glycol": _mock_compound("ethylene glycol", ["ethylene glycol"], xlogp=-1.36),
        "ethanol": _mock_compound("ethanol", ["ethanol", "ethyl alcohol"]),
        "sodium metal": _mock_compound("sodium metal", ["sodium metal"]),
        "water": _mock_compound("water", ["water"]),
        "sodium chloride": _mock_compound("sodium chloride", ["sodium chloride"], xlogp=None),
        "sodium cyanide": _mock_compound("sodium cyanide", ["sodium cyanide"], xlogp=None),
        "hydrochloric acid": _mock_compound("hydrochloric acid", ["hydrochloric acid"]),
    }
    return [compound_db.get(name, _mock_compound(name, [name]))]


@patch("chemconsensus.tools.reaction.pcp.get_compounds", side_effect=_mock_get_compounds)
@patch("chemconsensus.tools.reaction.time.sleep")
class TestCheckIncompatibilities:
    def test_acid_base_exotherm(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["sulfuric acid", "sodium hydroxide"])
        assert len(issues) >= 1
        assert any("Exotherm" in i for i in issues)

    def test_oxidizer_organic(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["potassium permanganate", "ethylene glycol"])
        assert len(issues) >= 1
        assert any("Fire/Explosion" in i for i in issues)

    def test_oxidizer_organic_solvent(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["potassium permanganate", "ethanol"])
        assert len(issues) >= 1
        assert any("Fire/Explosion" in i for i in issues)

    def test_water_reactive(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["sodium metal", "water"])
        assert len(issues) >= 1
        assert any("Explosion/Fire" in i or "Water-Reactive" in i for i in issues)

    def test_acid_cyanide_hcn(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["hydrochloric acid", "sodium cyanide"])
        assert len(issues) >= 1
        assert any("HCN" in i or "cyanide" in i.lower() for i in issues)

    def test_safe_combination(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["sodium chloride", "water"])
        assert issues == []

    def test_single_reagent(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        issues = check_incompatibilities(["water"])
        assert issues == []


# ── Tests for check_cross_step_hazards ────────────────────────


@patch("chemconsensus.tools.reaction.pcp.get_compounds", side_effect=_mock_get_compounds)
@patch("chemconsensus.tools.reaction.time.sleep")
class TestCrossStepHazards:
    def test_detects_carryover_hazard(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        steps = [
            {"step_number": 1, "reagents": [{"name": "sulfuric acid"}], "description": "Add acid"},
            {"step_number": 2, "reagents": [{"name": "sodium hydroxide"}], "description": "Add base"},
        ]
        issues = check_cross_step_hazards(steps)
        assert len(issues) >= 1
        assert any("Cross-Step" in i for i in issues)

    def test_workup_clears_accumulator(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        steps = [
            {"step_number": 1, "reagents": [{"name": "sulfuric acid"}], "description": "Add acid"},
            {"step_number": 2, "reagents": [], "description": "Wash and filter the product"},
            {"step_number": 3, "reagents": [{"name": "sodium hydroxide"}], "description": "Add base"},
        ]
        issues = check_cross_step_hazards(steps)
        # After wash+filter, the acid should be gone, so no cross-step hazard
        assert len(issues) == 0

    def test_empty_steps(self, _sleep: MagicMock, _pcp: MagicMock) -> None:
        assert check_cross_step_hazards([]) == []
