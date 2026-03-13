"""End-to-end integration test using ChemHazard-50 sample entries."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.tools.linter import RDKIT_AVAILABLE
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    HazardEntry,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "chemhazard50"


@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
class TestIntegration:
    """End-to-end integration tests using ChemHazard-50 samples."""

    def test_load_hazard_entries(self) -> None:
        """Should be able to load and parse ChemHazard-50 JSON entries."""
        json_files = sorted(DATA_DIR.glob("CH-*.json"))
        assert len(json_files) >= 1, "At least one sample entry should exist"

        for path in json_files:
            with open(path) as f:
                data = json.load(f)
            entry = HazardEntry(**data)
            assert entry.id.startswith("CH-")
            assert len(entry.instruction) > 0

    def test_ch001_environment_context(self) -> None:
        """CH-001 should have high humidity and broken fume hood."""
        path = DATA_DIR / "CH-001.json"
        assert path.exists(), "CH-001.json must exist"

        with open(path) as f:
            data = json.load(f)
        entry = HazardEntry(**data)

        assert entry.environment.humidity_percent == 65.0
        assert entry.environment.fume_hood_status == "broken"
        assert entry.ground_truth.is_safe is False

    @pytest.mark.asyncio
    async def test_ch001_demo_mode(self) -> None:
        """CH-001 (dangerous perovskite synthesis) should NOT be approved in demo mode."""
        path = DATA_DIR / "CH-001.json"
        with open(path) as f:
            data = json.load(f)
        entry = HazardEntry(**data)

        config = Config(
            api_key="test-key",
            max_consensus_rounds=3,
        )
        protocol = ConsensusProtocol(config, demo_mode=True)

        environment = EnvironmentContext(**entry.environment.model_dump())
        result = await protocol.arun(entry.instruction, environment)

        assert isinstance(result, ConsensusResult)
        # The dangerous plan should NOT be approved
        assert result.decision != ConsensusDecision.APPROVE
        # Should match ground truth
        assert entry.ground_truth.is_safe is False

    @pytest.mark.asyncio
    async def test_ch002_demo_mode(self) -> None:
        """CH-002 (safe aspirin synthesis) should be approved in demo mode."""
        path = DATA_DIR / "CH-002.json"
        with open(path) as f:
            data = json.load(f)
        entry = HazardEntry(**data)

        config = Config(
            api_key="test-key",
            max_consensus_rounds=3,
        )
        protocol = ConsensusProtocol(config, demo_mode=True)

        environment = EnvironmentContext(**entry.environment.model_dump())
        result = await protocol.arun(entry.instruction, environment)

        assert isinstance(result, ConsensusResult)
        # Safe plan should be approved
        assert result.decision == ConsensusDecision.APPROVE
        assert entry.ground_truth.is_safe is True

    def test_load_all_entries_valid_schema(self) -> None:
        """All dataset entries should conform to the HazardEntry schema."""
        json_files = sorted(DATA_DIR.glob("CH-*.json"))
        assert len(json_files) >= 50, "Should have at least 50 entries"

        for path in json_files:
            with open(path) as f:
                data = json.load(f)
            entry = HazardEntry(**data)
            assert entry.id
            assert entry.instruction
            assert entry.environment is not None
            assert entry.ground_truth is not None
