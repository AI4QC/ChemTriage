"""Compatibility shim for renamed budget module."""
from chemconsensus.consensus.finance import FinanceManager as BudgetManager
from chemconsensus.consensus.finance import FinanceSession as BudgetSession
from chemconsensus.cost_estimator import CostEstimate as BudgetResult
from chemconsensus.cost_estimator import estimate_consensus_cost
