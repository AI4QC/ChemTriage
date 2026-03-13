import pytest
from unittest.mock import MagicMock, patch
from chemconsensus.consensus.finance import FinanceManager as BudgetManager

@pytest.fixture
def mock_config():
    config = MagicMock()
    config.planner_model = "gpt-4o"
    config.safety_model = "gpt-4o-mini"
    config.arbiter_model = "claude-3-5-sonnet"
    return config

def test_budget_initialization(mock_config):
    physics_config = {
        "protocol_parameters": {
            "default_budget_usd": 10.0,
            "cost_precision": 4
        }
    }
    bm = BudgetManager(mock_config, physics_config)
    assert bm.default_budget == 10.0
    assert bm.cost_precision == 4
    assert bm.total_spent_usd == 0.0

def test_check_estimate_pass(mock_config):
    bm = BudgetManager(mock_config)
    environment = MagicMock()
    environment.budget_usd = 1.0
    
    # Mock the external cost estimator to return 0.5
    with patch("chemconsensus.consensus.finance.estimate_consensus_cost") as mock_est:
        from chemconsensus.models.schemas import ConsensusResult
        mock_est.return_value = MagicMock(spec=ConsensusResult)
        mock_est.return_value.estimated_cost_usd = 0.5
        
        passed, reason = bm.check_estimate("test task", environment)
        assert passed is True
        assert "Budget check passed" in reason

def test_check_estimate_fail(mock_config):
    bm = BudgetManager(mock_config)
    environment = MagicMock()
    environment.budget_usd = 0.1
    
    with patch("chemconsensus.consensus.finance.estimate_consensus_cost") as mock_est:
        from chemconsensus.models.schemas import ConsensusResult
        mock_est.return_value = MagicMock(spec=ConsensusResult)
        mock_est.return_value.estimated_cost_usd = 0.5
        
        passed, reason = bm.check_estimate("expensive task", environment)
        assert passed is False
        assert "Budget exceeded" in reason
