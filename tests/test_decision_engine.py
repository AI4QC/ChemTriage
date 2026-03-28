import pytest
from unittest.mock import AsyncMock, patch
from chemconsensus.consensus.decision import DecisionEngine
from chemconsensus.models.schemas import SafetyReport, SafetyIssue, RiskLevel, ConsensusDecision, PhysicsConfidence

def test_twa_floor_confidence():
    config = {"decision_settings": {"twa_floor_confidence": 0.4}}
    engine = DecisionEngine(config)
    report = SafetyReport(agent_name="Toxicologist", agent_key="toxicologist", overall_risk=RiskLevel.LOW, issues=[], is_safe=True)
    report.confidence_score = 0.3 # Average with weighted_confidence
    
    # 0.3 + 0.3 / 2 = 0.3 (below floor 0.4)
    decision, reasoning, alert = engine.apply_twa(ConsensusDecision.APPROVE, "ok", "ok", report, 0.3)
    assert decision == ConsensusDecision.ESCALATE
    assert "trust failure" in reasoning.lower()

def test_twa_redline_expert_veto():
    config = {}
    engine = DecisionEngine(config)
    report = SafetyReport(agent_name="Merged", agent_key="merged", overall_risk=RiskLevel.LOW, issues=[], is_safe=False)
    # Give it a sub-report with critical risk
    sub = SafetyReport(agent_name="Toxicologist", agent_key="toxicologist", overall_risk=RiskLevel.CRITICAL, issues=[], is_safe=False)
    report.sub_reports = [sub]
    report.confidence_score = 0.9
    
    decision, reasoning, alert = engine.apply_twa(ConsensusDecision.APPROVE, "ok", "ok", report, 0.9)
    assert decision == ConsensusDecision.ESCALATE
    assert "redline veto" in reasoning.lower()

def test_twa_infrastructure_blindness():
    from chemconsensus.models.schemas import SafetyIssue
    config = {"decision_settings": {"blindbox_penalty_factor": 0.5}}
    engine = DecisionEngine(config)
    
    issue = SafetyIssue(description="Testing with sensor blocked during operation", risk_level=RiskLevel.LOW, recommendation="")
    report = SafetyReport(agent_name="Merged", agent_key="merged", overall_risk=RiskLevel.LOW, issues=[issue], is_safe=True)
    report.confidence_score = 0.7
    
    # 0.7 (merged score) + 0.8 (weighted score) / 2.0 = 0.75 base confidence.
    # Penalty applies: 0.75 * 0.5 = 0.375. Floor = 0.4
    decision, reasoning, alert = engine.apply_twa(ConsensusDecision.APPROVE, "ok", "ok", report, 0.8)
    assert decision == ConsensusDecision.ESCALATE


def test_physics_skepticism_boost_triggers():
    """Low physics confidence should raise TWA skepticism, causing borderline APPROVE → ESCALATE."""
    config = {
        "decision_settings": {
            "twa_floor_confidence": 0.3,
            "twa_skepticism_threshold": 0.7,
            "physics_skepticism_trigger": 0.6,
            "physics_skepticism_boost": 0.1,
        }
    }
    engine = DecisionEngine(config)

    issue = SafetyIssue(description="Minor thermal risk", risk_level=RiskLevel.MEDIUM, recommendation="Monitor")
    report = SafetyReport(
        agent_name="Merged", agent_key="merged",
        overall_risk=RiskLevel.MEDIUM, issues=[issue], is_safe=True,
    )
    report.confidence_score = 0.75

    low_physics = PhysicsConfidence(overall_score=0.5)

    # Without physics skepticism: confidence = (0.75 + 0.75) / 2 = 0.75 > 0.7 → APPROVE
    decision_no_phys, _, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, 0.75, physics_confidence=None,
    )
    assert decision_no_phys == ConsensusDecision.APPROVE

    # With low physics: skepticism = 0.7 + 0.1 = 0.8 > 0.75 → ESCALATE
    decision_with_phys, reasoning, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, 0.75, physics_confidence=low_physics,
    )
    assert decision_with_phys == ConsensusDecision.ESCALATE
    assert "conservative modulation" in reasoning.lower()


def test_physics_skepticism_no_boost_when_confidence_high():
    """High physics confidence should NOT raise skepticism."""
    config = {
        "decision_settings": {
            "twa_floor_confidence": 0.3,
            "twa_skepticism_threshold": 0.7,
            "physics_skepticism_trigger": 0.6,
            "physics_skepticism_boost": 0.1,
        }
    }
    engine = DecisionEngine(config)

    issue = SafetyIssue(description="Minor issue", risk_level=RiskLevel.MEDIUM, recommendation="Monitor")
    report = SafetyReport(
        agent_name="Merged", agent_key="merged",
        overall_risk=RiskLevel.MEDIUM, issues=[issue], is_safe=True,
    )
    report.confidence_score = 0.75

    high_physics = PhysicsConfidence(overall_score=0.8)

    # confidence = 0.75 > skepticism 0.7 → stays APPROVE
    decision, _, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, 0.75, physics_confidence=high_physics,
    )
    assert decision == ConsensusDecision.APPROVE
