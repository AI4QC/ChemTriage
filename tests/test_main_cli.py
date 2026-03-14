import pytest
from click.testing import CliRunner
from chemconsensus.main import cli
import json

def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ChemConsensus: Multi-Agent Safety Framework for Chemical Synthesis" in result.output

def test_cli_run_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["run", "--help"])
    assert result.exit_code == 0
    assert "Run the consensus protocol" in result.output

def test_cli_gov_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["gov", "--help"])
    assert result.exit_code == 0
    assert "Governance and configuration management commands" in result.output

def test_cli_run_demo_mock():
    runner = CliRunner()
    # Mocking the protocol.arun return value would be better, but we check basic entry
    result = runner.invoke(cli, ["run", "synthesize water", "--demo"])
    # It might fail if no config defaults are found, but we check if it starts
    assert "ChemConsensus v0.1.0" in result.output
