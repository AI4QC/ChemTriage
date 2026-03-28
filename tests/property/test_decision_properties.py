"""Property-based tests for the DecisionEngine (Trust-Weighted Arbitration).

Invariants verified:
  - TWA never approves when confidence < floor
  - Expert veto always escalates regardless of other inputs
  - Blind penalty always reduces confidence
"""

from hypothesis import given, settings, assume
from hypothesis import strategies as st
import pytest

from chemconsensus.consensus.decision import DecisionEngine
from chemconsensus.models.schemas import (
    ConsensusDecision,
    PhysicsConfidence,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)


def _build_engine(floor: float = 0.4, skeptic: float = 0.7) -> DecisionEngine:
    return DecisionEngine({
        "decision_settings": {
            "twa_floor_confidence": floor,
            "twa_skepticism_threshold": skeptic,
            "blindbox_penalty_factor": 0.5,
            "physics_skepticism_trigger": 0.6,
            "physics_skepticism_boost": 0.1,
        }
    })


def _build_report(risk: RiskLevel, confidence: float, issues: list[SafetyIssue] | None = None) -> SafetyReport:
    return SafetyReport(
        agent_name="Merged",
        agent_key="merged",
        overall_risk=risk,
        issues=issues or [],
        confidence_score=confidence,
    )


@given(
    report_confidence=st.floats(0.0, 1.0),
    weighted_confidence=st.floats(0.0, 1.0),
    floor=st.floats(0.01, 0.99),
)
@settings(max_examples=100)
def test_never_approve_below_floor(report_confidence, weighted_confidence, floor):
    """TWA must never approve when average confidence < floor."""
    avg_confidence = (report_confidence + weighted_confidence) / 2.0
    assume(avg_confidence < floor)

    engine = _build_engine(floor=floor)
    report = _build_report(RiskLevel.LOW, report_confidence)

    decision, _, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, weighted_confidence,
    )
    assert decision != ConsensusDecision.APPROVE


@given(
    report_confidence=st.floats(0.5, 1.0),
    weighted_confidence=st.floats(0.5, 1.0),
)
@settings(max_examples=50)
def test_expert_veto_always_escalates(report_confidence, weighted_confidence):
    """A CRITICAL sub-report from a redline expert must always produce ESCALATE."""
    engine = _build_engine()
    report = _build_report(RiskLevel.LOW, report_confidence)

    critical_sub = SafetyReport(
        agent_name="Toxicologist",
        agent_key="toxicologist",
        overall_risk=RiskLevel.CRITICAL,
        issues=[],
    )
    report.sub_reports = [critical_sub]

    decision, _, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, weighted_confidence,
    )
    assert decision == ConsensusDecision.ESCALATE


@given(
    physics_score=st.floats(0.0, 1.0),
)
@settings(max_examples=50)
def test_physics_confidence_only_boosts_skepticism_when_low(physics_score):
    """Physics skepticism boost should only apply when score < trigger."""
    engine = _build_engine()
    report = _build_report(RiskLevel.MEDIUM, 0.75)

    physics_conf = PhysicsConfidence(overall_score=physics_score)

    decision, reasoning, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, 0.75,
        physics_confidence=physics_conf,
    )

    if physics_score >= 0.6:
        # No boost → skepticism stays at 0.7. Confidence 0.75 > 0.7 → approve
        assert decision == ConsensusDecision.APPROVE
    else:
        # Boost → skepticism = 0.8 > 0.75 → escalate for MEDIUM risk
        assert decision == ConsensusDecision.ESCALATE


@given(
    report_confidence=st.floats(0.0, 1.0),
    weighted_confidence=st.floats(0.0, 1.0),
)
@settings(max_examples=50)
def test_blind_penalty_reduces_effective_confidence(report_confidence, weighted_confidence):
    """Infrastructure blindness penalty must always reduce effective confidence."""
    engine = _build_engine(floor=0.01)
    blind_issue = SafetyIssue(
        description="Sensor blocked during operation",
        risk_level=RiskLevel.LOW,
        recommendation="Fix sensor",
    )
    report = _build_report(RiskLevel.LOW, report_confidence, [blind_issue])

    # For LOW risk + APPROVE, the only way to escalate is if confidence < floor
    # With blind penalty (0.5x), the effective confidence is halved
    base_avg = (report_confidence + weighted_confidence) / 2.0
    penalized_avg = base_avg * 0.5

    decision, _, _ = engine.apply_twa(
        ConsensusDecision.APPROVE, "ok", "ok", report, weighted_confidence,
    )

    if penalized_avg < 0.01:
        assert decision == ConsensusDecision.ESCALATE
