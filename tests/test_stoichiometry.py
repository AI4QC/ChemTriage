import pytest
import asyncio
from unittest.mock import MagicMock
from chemconsensus.tools.simulator import (
    MatrixStoichiometrySolver, 
    StoichiometrySolver, 
    RDKIT_AVAILABLE, 
    SCIPY_AVAILABLE
)
from chemconsensus.config import Config

@pytest.fixture
def mock_config():
    config = MagicMock(spec=Config)
    config.api_key = "test_key"
    config.base_url = None
    config.planner_model = "gpt-4"
    return config

@pytest.fixture
def physics_config():
    return {
        "common_reagents_smiles": {
            "hydrogen": "[H][H]",
            "oxygen": "O=O",
            "water": "O",
            "methane": "C",
            "carbon dioxide": "O=C=O",
            "sodium": "[Na]",
            "chlorine": "ClCl",
            "sodium chloride": "[Na+].[Cl-]"
        }
    }

@pytest.mark.skipif(not (RDKIT_AVAILABLE and SCIPY_AVAILABLE), reason="RDKit or SciPy not installed")
def test_matrix_solver_simple(physics_config):
    solver = MatrixStoichiometrySolver(physics_config)
    # H2 + O2 -> H2O
    coeffs = solver.solve(["hydrogen", "oxygen"], ["water"])
    assert coeffs == [2.0, 1.0, 2.0]

@pytest.mark.skipif(not (RDKIT_AVAILABLE and SCIPY_AVAILABLE), reason="RDKit or SciPy not installed")
def test_matrix_solver_methane(physics_config):
    solver = MatrixStoichiometrySolver(physics_config)
    # CH4 + 2O2 -> CO2 + 2H2O
    coeffs = solver.solve(["methane", "oxygen"], ["carbon dioxide", "water"])
    assert coeffs == [1.0, 2.0, 1.0, 2.0]

@pytest.mark.skipif(not (RDKIT_AVAILABLE and SCIPY_AVAILABLE), reason="RDKit or SciPy not installed")
@pytest.mark.asyncio
async def test_hybrid_solver_matrix_path(mock_config, physics_config, monkeypatch):
    # Mock LLM to return products
    class MockResponse:
        def __init__(self, content):
            self.choices = [MagicMock(message=MagicMock(content=content))]

    async def mock_create(*args, **kwargs):
        return MockResponse('["water"]')

    solver = StoichiometrySolver(mock_config)
    # Inject physics_config and matrix_solver directly for testing
    solver.physics_config = physics_config
    solver.matrix_solver = MatrixStoichiometrySolver(physics_config)
    
    # Mock the client
    solver.client = MagicMock()
    solver.client.chat.completions.create = mock_create

    result = await solver.solve(["hydrogen", "oxygen"], allow_llm_fallback=True)
    assert result["deterministic_balancing"] is True
    assert "2.0 hydrogen + 1.0 oxygen -> 2.0 water" in result["equation"]
    assert result["confidence"] == 0.75
