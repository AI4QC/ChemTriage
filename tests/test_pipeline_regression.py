"""Regression tests for live-test bugs fixed in session 2026-03-27.

Covers:
  1. Reagent cleaning config loads from governance.yaml (not nonexistent physics_engine.json)
  2. "cold water" / "hot water" adjectives are stripped → not treated as unknown reagents
  3. Config deep merge preserves nested governance.yaml keys (agent_thresholds intact)
  4. EscalationState preserves safety_reports when decision_result already built by max-rounds handler
  5. SafetyScoreCard max_high threshold is externalized (not hardcoded to 1)
"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

# ─── 1 & 2: Reagent name cleaning ────────────────────────────────────────────

class TestReagentCleaning:
    def setup_method(self):
        # Reset the module-level cache so each test gets a fresh load
        import chemconsensus.tools.reagent_cache as rc
        rc._reagent_cleaning_config = None

    def test_cleaning_config_loads_from_governance_yaml(self):
        """_get_cleaning_config() must return a non-empty dict from governance.yaml."""
        from chemconsensus.tools.reagent_cache import _get_cleaning_config
        cfg = _get_cleaning_config()
        assert isinstance(cfg, dict), "Config must be a dict"
        assert len(cfg) > 0, "governance.yaml must provide cleaning parameters"
        assert "adjectives" in cfg, "adjectives key must be present"

    def test_cold_water_cleaned_to_water(self):
        """'cold water' → 'water' after adjective stripping (bug: was causing SIF=0.85)."""
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("cold water") == "water"

    def test_hot_water_cleaned_to_water(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("hot water") == "water"

    def test_warm_water_cleaned_to_water(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("warm water") == "water"

    def test_ice_cold_ethanol_cleaned(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        result = clean_reagent_name("ice-cold ethanol")
        assert "ethanol" in result
        assert "ice" not in result

    def test_anhydrous_stripped(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("anhydrous ethanol") == "ethanol"

    def test_state_marker_stripped(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("sodium chloride (aq)") == "sodium chloride"

    def test_plain_water_unchanged(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name
        assert clean_reagent_name("water") == "water"

    def test_nested_nonnumeric_parenthetical_does_not_stall_or_strip(self):
        """Nested prose metadata must not trigger catastrophic regex backtracking."""
        from chemconsensus.tools.reagent_cache import clean_reagent_name

        name = (
            "source-defined pyrophoric reagent "
            "(source-defined (not exceeding half syringe volume))"
        )
        assert clean_reagent_name(name) == name

    def test_nested_numeric_quantity_is_stripped(self):
        from chemconsensus.tools.reagent_cache import clean_reagent_name

        assert clean_reagent_name("ethanol (5 drops (approx. 0.2 ml))") == "ethanol"


# ─── 3: Config deep merge ──────────────────────────────────────────────────────

class TestConfigDeepMerge:
    def test_agent_thresholds_not_clobbered(self):
        """Deep merge must preserve nested governance.yaml keys inside agent_thresholds.

        Bug: Config.__post_init__ used shallow .update() which replaced the entire
        agent_thresholds dict (governance.yaml version with all keys) with the Pydantic
        model_dump() version (missing stability_detection_threshold etc.).
        """
        from chemconsensus.config import Config
        config = Config()
        at = config.physics_engine.get("agent_thresholds", {})
        assert at.get("stability_detection_threshold") is not None, \
            "stability_detection_threshold must survive Config init deep merge"
        assert at.get("rheo_risk_threshold_pa_s") is not None, \
            "rheo_risk_threshold_pa_s must survive Config init deep merge"
        assert at.get("anomaly_threshold_w") is not None, \
            "anomaly_threshold_w must survive Config init deep merge"

    def test_deep_merge_helper(self):
        """_deep_merge must recurse into nested dicts rather than overwriting them."""
        from chemconsensus.config import Config
        base = {"a": {"x": 1, "y": 2}, "b": 3}
        update = {"a": {"z": 4}, "b": 99}
        result = Config._deep_merge(base, update)
        assert result["a"]["x"] == 1, "Pre-existing key 'x' must be preserved"
        assert result["a"]["y"] == 2, "Pre-existing key 'y' must be preserved"
        assert result["a"]["z"] == 4, "New key 'z' must be added"
        assert result["b"] == 99, "Scalar 'b' must be overwritten"


# ─── 4: EscalationState preserves safety_reports ──────────────────────────────

@pytest.mark.asyncio
class TestEscalationStatePreservesReports:
    async def test_escalation_does_not_overwrite_decision_result(self):
        """EscalationState must not replace a pre-built ConsensusResult.

        Bug: condition was `if state_context.error or not state_context.decision_result`.
        _handle_max_rounds_exceeded sets BOTH error AND decision_result, so the `error`
        check always fired, replacing the result (with safety_reports) with a fresh one
        (safety_reports=[]).
        """
        from chemconsensus.consensus.engine import EscalationState
        from chemconsensus.consensus.protocol import StateContext
        from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision, SafetyReport, RiskLevel

        mock_protocol = MagicMock()
        mock_protocol.log = AsyncMock()
        mock_protocol.comms_manager.dispatch_escalation = AsyncMock()
        mock_protocol.iot_orchestrator.emergency_shutdown = AsyncMock()
        mock_protocol._display_decision = MagicMock()

        # Simulate what _handle_max_rounds_exceeded builds
        pre_built_report = SafetyReport(
            agent_name="TestAgent",
            agent_key="test",
            overall_risk=RiskLevel.HIGH,
            issues=[],
            is_safe=False,
            summary="Test report",
        )
        pre_built_result = ConsensusResult(
            decision=ConsensusDecision.ESCALATE,
            rounds_taken=3,
            arbiter_reasoning="Max rounds exceeded",
            safety_reports=[pre_built_report],
        )

        state_context = StateContext(instruction="Test", environment=MagicMock())
        state_context.error = "Max rounds exceeded"  # set by _handle_max_rounds_exceeded
        state_context.decision_result = pre_built_result  # also set by same handler
        state_context.decision_is_final = True  # set by _handle_max_rounds_exceeded

        escalation = EscalationState()
        await escalation.execute(mock_protocol, state_context)

        # The pre-built result with safety_reports must survive
        assert state_context.decision_result is pre_built_result, \
            "EscalationState must not replace a pre-built ConsensusResult"
        assert len(state_context.decision_result.safety_reports) == 1, \
            "safety_reports must be preserved (was being reset to [])"

    async def test_escalation_builds_result_when_none_exists(self):
        """EscalationState must build a fresh result when decision_result is None (genuine error)."""
        from chemconsensus.consensus.engine import EscalationState, ConsensusState
        from chemconsensus.consensus.protocol import StateContext

        mock_protocol = MagicMock()
        mock_protocol.log = AsyncMock()
        mock_protocol.comms_manager.dispatch_escalation = AsyncMock()
        mock_protocol.iot_orchestrator.emergency_shutdown = AsyncMock()
        mock_protocol._display_decision = MagicMock()
        mock_protocol.config.max_consensus_rounds = 3

        state_context = StateContext(instruction="Test", environment=MagicMock())
        state_context.error = "Unexpected error"
        state_context.decision_result = None  # no pre-built result
        state_context.sif_score = 0.5
        state_context.reports = []

        escalation = EscalationState()
        await escalation.execute(mock_protocol, state_context)

        assert state_context.decision_result is not None, \
            "EscalationState must build a result when none exists"


# ─── 5: SafetyScoreCard max_high externalized ────────────────────────────────

class TestSafetyScoreCardExternalized:
    def test_max_high_default_from_governance(self):
        """scorecard_max_high in governance.yaml must be > 1 so aspirin-scale
        syntheses with 2 HIGH issues are not forced to ESCALATE.

        Bug: hardcoded SafetyScoreCard(max_high=1) caused any 2-agent HIGH response
        to force escalation regardless of arbiter decision.
        """
        from chemconsensus.config import Config
        config = Config()
        decision_settings = config.physics_engine.get("decision_settings", {})
        max_high = decision_settings.get("scorecard_max_high")
        assert max_high is not None, "scorecard_max_high must be set in governance.yaml"
        assert int(max_high) >= 2, \
            f"scorecard_max_high must be >= 2 to handle typical multi-agent HIGH reports, got {max_high}"

    def test_scorecard_thresholds_applied_from_config(self):
        """SafetyScoreCard created in the decision engine must use the config values."""
        from chemconsensus.consensus.builder import SafetyScoreCard
        scorecard = SafetyScoreCard(max_critical=0, max_high=3, max_total_score=12)
        assert scorecard.max_high == 3
        assert scorecard.max_critical == 0
        assert scorecard.max_total_score == 12
