import pytest
from unittest.mock import MagicMock
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep
from chemconsensus.tools.linter import SanityLinter, RDKIT_AVAILABLE

@pytest.fixture
def linter():
    mock_config = MagicMock()
    mock_config.physics_engine = {
        "linter_rules": {
            "hazardous_smarts": {
                "Azide": {
                    "smarts": "[N]=[N+]=[N-]",
                    "routing_flag": "fire_safety"
                }
            }
        }
    }
    return SanityLinter(config=mock_config)

def test_linter_approves_balanced_reaction(linter):
    """Esterification: Acetic Acid + Ethanol -> Ethyl Acetate + Water."""
    plan = SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1,
            description="Mix",
            reaction_smiles="CC(=O)O.CCO>>CC(=O)OCC.O"
        )]
    )
    is_valid, error, flags = linter.validate_plan(plan)
    assert is_valid is True
    assert error is None
    assert flags == []

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
def test_linter_rejects_imbalanced_reaction(linter):
    """Reaction invents an extra carbon atom."""
    plan = SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1,
            description="Mix",
            reaction_smiles="CC(=O)O.CCO>>CC(=O)OCCC.O" # Extra Carbon on propyl group
        )]
    )
    is_valid, error, flags = linter.validate_plan(plan)
    assert is_valid is False
    assert "Chemical Imbalance" in error
    assert "Products contain 5 'C' atoms, but reactants only provide 4" in error

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
def test_linter_catches_impossible_valence(linter):
    """Texas Carbon (5 bonds)."""
    plan = SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1,
            description="Mix",
            reaction_smiles="C(C)(C)(C)(C)C>>C" # 5-valent carbon
        )]
    )
    is_valid, error, flags = linter.validate_plan(plan)
    assert is_valid is False
    assert "Invalid SMILES or impossible valence found" in error

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
def test_linter_detects_hazardous_motifs(linter):
    """Azide synthesis should trigger hard-routing."""
    plan = SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1,
            description="Mix",
            # Balanced reaction that forms an azide
            reaction_smiles="CC(C)Br.[Na+].[N-]=[N+]=[N-]>>CC(C)N=[N+]=[N-].[Na+].[Br-]"
        )]
    )
    is_valid, error, flags = linter.validate_plan(plan)
    assert is_valid is True
    assert error is None
    assert "fire_safety" in flags
