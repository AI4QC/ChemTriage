import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from chemtriage.tools.simulator import ChemicalSimulator
from chemtriage.config import Config

@pytest.fixture
def mock_config():
    config = MagicMock(spec=Config)
    config.planner_model = "gpt-4o"
    config.rag_enabled = True
    config.api_key = "test-key"
    config.base_url = "https://api.openai.com/v1"
    return config

@pytest.mark.asyncio
async def test_resolve_unknown_reagents_rag(mock_config):
    # Mock search_manuals to return a snippet containing a SMILES
    with patch("chemtriage.tools.smiles_resolver.search_manuals") as mock_search, \
         patch("chemtriage.tools.simulator.StoichiometrySolver"), \
         patch("chemtriage.tools.simulator.EngineRegistry") as mock_registry:
        
        mock_search.return_value = ["Sodium chloride SMILES: [Na+].[Cl-]"]
        mock_registry.return_value.get_engine.return_value = MagicMock()
        
        # Initialize simulator with mock config
        simulator = ChemicalSimulator(config=mock_config)
        
        # Mock the LLM client call on the smiles resolver
        simulator._smiles_resolver.client = AsyncMock()
        simulator._smiles_resolver.client.chat.completions.create.return_value.choices = [
            MagicMock(message=MagicMock(content="[Na+].[Cl-]"))
        ]
        
        # Initially unknown
        assert simulator.parse_smiles("salt") is None
        
        # Run resolution
        await simulator._resolve_unknown_reagents(["salt"])
        
        # Should now be in the local cache
        assert simulator.parse_smiles("salt") == "[Na+].[Cl-]"
        mock_search.assert_called_once()

@pytest.mark.asyncio
async def test_resolve_unknown_reagents_no_rag(mock_config):
    mock_config.rag_enabled = False
    simulator = ChemicalSimulator(config=mock_config)
    
    with patch("chemtriage.tools.smiles_resolver.search_manuals") as mock_search:
        # simulate_step should not call _resolve_unknown_reagents if rag_enabled is False
        await simulator.simulate_step([{"name": "unknown_chem", "quantity": "1g"}])
        mock_search.assert_not_called()
