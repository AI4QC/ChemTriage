"""Tests for ReputationManager — adversarial bonus, slug handling, persistence."""

import pytest
from unittest.mock import MagicMock
from chemconsensus.consensus.reputation import ReputationManager
from chemconsensus.models.schemas import (
    SafetyReport, SafetyIssue, RiskLevel, ConsensusDecision,
)


def _make_physics_config(**overrides):
    base = {
        "reputation_settings": {
            "slug_method": "hash",
            "min_score": 10.0,
            "max_score": 200.0,
            "initial_reputation": 100.0,
            "increment_good_catch": 10.0,
            "bonus_unique_multiplier": 1.5,
            "bonus_redundant_multiplier": 1.0,
            "penalty_miss": 8.0,
            "penalty_alarmist": 2.0,
            "increment_alignment": 5.0,
        },
    }
    base["reputation_settings"].update(overrides)
    return base


def _make_report(agent_name: str, agent_key: str, issues: list[SafetyIssue]) -> SafetyReport:
    return SafetyReport(
        agent_name=agent_name,
        agent_key=agent_key,
        overall_risk=max((i.risk_level for i in issues), default=RiskLevel.LOW),
        issues=issues,
        confidence_score=0.9,
        summary="Test report",
    )


class TestMakeSlug:
    def test_hash_method_consistent(self):
        rm = ReputationManager(_make_physics_config())
        slug_a = rm._make_slug("Cyanide compounds")
        slug_b = rm._make_slug("Cyanide compounds")
        assert slug_a == slug_b

    def test_hash_avoids_collision(self):
        rm = ReputationManager(_make_physics_config())
        slug_a = rm._make_slug("Cyanide compounds")
        slug_b = rm._make_slug("Cyanide exposure")
        assert slug_a != slug_b

    def test_truncate_method(self):
        rm = ReputationManager(_make_physics_config(slug_method="truncate"))
        slug = rm._make_slug("Cyanide compounds test")
        assert len(slug) <= 8

    def test_empty_description(self):
        rm = ReputationManager(_make_physics_config())
        slug = rm._make_slug("")
        assert isinstance(slug, str)


class TestAdversarialBonus:
    def test_unique_finding_gives_bonus(self):
        physics_config = _make_physics_config()
        rm = ReputationManager(physics_config)
        rm.reputations = {"agent_a": 100.0}

        unique_issue = SafetyIssue(
            title="Unique finding",
            description="Only agent_a found this",
            risk_level=RiskLevel.HIGH,
        )
        report_a = _make_report("AgentA", "agent_a", [unique_issue])

        rm.update_reputations([report_a], ConsensusDecision.REJECT)
        assert rm.reputations["agent_a"] > 100.0

    def test_no_bonus_on_approve(self):
        physics_config = _make_physics_config()
        rm = ReputationManager(physics_config)
        rm.reputations = {"agent_a": 100.0}

        issue = SafetyIssue(
            title="Finding",
            description="Some issue",
            risk_level=RiskLevel.HIGH,
        )
        report = _make_report("AgentA", "agent_a", [issue])

        rm.update_reputations([report], ConsensusDecision.APPROVE)
        # On approve with HIGH issue → alarmist penalty, should decrease
        assert rm.reputations["agent_a"] < 100.0

    def test_reputation_capped_at_max(self):
        physics_config = _make_physics_config()
        rm = ReputationManager(physics_config)
        rm.reputations = {"agent_a": 199.0}

        issue = SafetyIssue(
            title="Critical find",
            description="Critical issue",
            risk_level=RiskLevel.CRITICAL,
        )
        report = _make_report("AgentA", "agent_a", [issue])

        rm.update_reputations([report], ConsensusDecision.REJECT)
        assert rm.reputations["agent_a"] <= 200.0

    def test_reputation_floored_at_min(self):
        physics_config = _make_physics_config()
        rm = ReputationManager(physics_config)
        rm.reputations = {"agent_a": 11.0}

        # Approve when agent raised high risk → penalty (alarmist penalty)
        issue = SafetyIssue(
            title="False alarm",
            description="Not real",
            risk_level=RiskLevel.HIGH,
        )
        report = _make_report("AgentA", "agent_a", [issue])

        rm.update_reputations([report], ConsensusDecision.APPROVE)
        assert rm.reputations["agent_a"] >= 10.0


class TestPersistence:
    def test_save_and_load_roundtrip(self, tmp_path):
        physics_config = _make_physics_config()
        rm = ReputationManager(physics_config)
        rm.reputations = {"agent_a": 2.5, "agent_b": 1.3}

        filepath = tmp_path / "rep.json"
        rm.save_reputations(str(filepath))

        rm2 = ReputationManager(physics_config)
        rm2.load_reputations(str(filepath))
        assert rm2.reputations["agent_a"] == 2.5
        assert rm2.reputations["agent_b"] == 1.3
