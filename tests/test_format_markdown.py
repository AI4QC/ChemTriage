import pytest
from chemconsensus.models.schemas import ConsensusResult, ConsensusDecision

def test_format_markdown_approve():
    result = ConsensusResult(
        decision=ConsensusDecision.APPROVE,
        rounds_taken=1,
        arbiter_reasoning="All safe."
    )
    md = result.format_markdown()
    assert "✅" in md
    assert "APPROVE" in md
    
def test_format_markdown_detailed_cost():
    result = ConsensusResult(
        decision=ConsensusDecision.ESCALATE,
        rounds_taken=2,
        estimated_cost_usd=0.05,
        actual_cost_usd=0.03
    )
    md = result.format_markdown(detailed=True)
    assert "$0.0500" in md
    assert "$0.0300" in md
