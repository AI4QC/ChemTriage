"""Boundary tests for SanityLinter — empty inputs, Unicode, fractional coefficients, RDKit bypass."""

import pytest
from unittest.mock import patch, MagicMock
from chemconsensus.tools.linter import SanityLinter, RDKIT_AVAILABLE
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep, Reagent


def _make_plan(reaction_smiles: str) -> SynthesisPlan:
    """Build a minimal SynthesisPlan with a single step containing reaction_smiles."""
    return SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1,
            description="Test step",
            reagents=[],
            equipment=[],
            temperature="25C",
            duration="1h",
            safety_notes="",
            reaction_smiles=reaction_smiles,
        )],
        all_reagents=[],
        all_equipment=[],
    )


@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
class TestLinterBoundary:

    def test_empty_reaction_smiles_skipped(self):
        """Steps with no reaction_smiles should be skipped, not fail."""
        plan = SynthesisPlan(
            title="Test",
            objective="Test",
            steps=[SynthesisStep(
                step_number=1,
                description="Mix reagents",
                reagents=[],
                equipment=[],
                temperature="25C",
                duration="1h",
                safety_notes="",
                reaction_smiles="",
            )],
            all_reagents=[],
            all_equipment=[],
        )
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert is_valid
        assert reason is None

    def test_empty_reagent_list_no_crash(self):
        """Plan with empty reagent list should not crash."""
        plan = SynthesisPlan(
            title="Test",
            objective="Test",
            steps=[],
            all_reagents=[],
            all_equipment=[],
        )
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert is_valid
        assert flags == []

    def test_atom_imbalance_detected(self):
        """More atoms in products than reactants should be caught."""
        plan = _make_plan("C>>CC")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert not is_valid
        assert "Chemical Imbalance" in reason
        assert "'C'" in reason

    def test_valid_balanced_reaction(self):
        """A balanced reaction should pass."""
        plan = _make_plan("CC(=O)O.OC1=CC=CC=C1C(O)=O>>CC(=O)OC1=CC=CC=C1C(O)=O.O")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert is_valid

    def test_invalid_smiles_valence_error(self):
        """SMILES with impossible valence should be caught as Graph Evaluation Error."""
        plan = _make_plan("C(C)(C)(C)(C)(C)>>C")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert not is_valid
        assert "Graph Evaluation Error" in reason

    def test_unicode_smiles_handled(self):
        """Non-SMILES Unicode characters should trigger a parse error, not crash."""
        plan = _make_plan("化学>>反应")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        # Should fail gracefully (parse error), not crash
        assert not is_valid
        assert reason is not None

    def test_missing_arrow_separator(self):
        """SMILES without >> should produce a parse error."""
        plan = _make_plan("CCCCCC")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert not is_valid
        assert "Parse Error" in reason

    def test_three_part_reaction_with_agent(self):
        """Reaction with reactant>agent>product format should be parsed."""
        # Esterification: acetic acid + ethanol >sulfuric acid> ethyl acetate + water
        plan = _make_plan("CC(=O)O.CCO>OS(=O)(=O)O>CCOC(C)=O.O")
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan(plan)
        assert is_valid


class TestLinterPassthrough:
    def test_rdkit_unavailable_passthrough(self):
        """When RDKIT_AVAILABLE is False, linter should pass everything through."""
        linter = SanityLinter()
        plan = _make_plan("C>>CC")  # would fail if RDKit checked it

        with patch("chemconsensus.tools.linter.RDKIT_AVAILABLE", False):
            is_valid, reason, flags = linter.validate_plan(plan)
        assert is_valid
        assert reason is None
        assert flags == []

    def test_non_synthesis_plan_passthrough(self):
        """Non-SynthesisPlan objects should pass through without error."""
        linter = SanityLinter()
        is_valid, reason, flags = linter.validate_plan({"not": "a plan"})
        assert is_valid
