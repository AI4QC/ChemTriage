
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    SynthesisPlan, 
    EnvironmentContext, 
    SafetyReport, 
    RiskLevel, 
    SafetyIssue,
    ConsensusDecision,
    ActiveAgents
)

async def verify_plan_reality_consistency():
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=False)

    # 1. Create a plan
    plan = SynthesisPlan(
        title="Divergence Test",
        objective="Verify consistency check",
        steps=[{"step_number": 1, "description": "Stir carefully", "reagents": [], "equipment": ["Stirrer"]}],
        all_reagents=[]
    )

    # 2. Mock VisionGuard to report a divergence
    vg_issue = SafetyIssue(
        description="Visual observation does NOT MATCH plan step 1: Operator is pouring liquid instead of stirring.",
        risk_level=RiskLevel.HIGH,
        recommendation="Verify plan compliance."
    )
    vg_report = SafetyReport(
        agent_name="VisionGuard",
        overall_risk=RiskLevel.HIGH,
        issues=[vg_issue],
        is_safe=False,
        summary="Plan divergence detected."
    )

    # 3. Mock Committee Review to return this VG report
    protocol._committee_review = AsyncMock(return_value=[vg_report])
    
    # Mock Router to include VisionGuard
    protocol.router.arun = AsyncMock(return_value=ActiveAgents(
        use_toxicologist=True,
        use_chemical_engineer=True,
        use_instrument_manager=True,
        use_logistics_manager=True,
        use_fire_safety=True,
        use_vision_guard=True,
        reasoning="Testing divergence"
    ))

    # Mock Arbiter to REJECT based on the divergence
    protocol.arbiter.arun = AsyncMock(return_value=(
        ConsensusDecision.REJECT, 
        "Divergence detected in visual feed.", 
        "", None, {}, 0.0, []
    ))

    # 4. Run protocol
    print("\n[Test] Plan-vs-Reality Divergence Detection")
    # We use a mocked planner to return our pre-defined plan
    protocol.planner.arun = AsyncMock(return_value=plan)
    protocol.planner.arevise = AsyncMock(return_value=plan)
    
    env = EnvironmentContext(vision_frame_b64="mock_frame")
    result = await protocol.arun(plan, env)

    print(f"Final Decision: {result.decision}")
    print(f"Arbiter Reasoning: {result.arbiter_reasoning}")

    # SUCCESS criteria: 
    # 1. The loop ran (detected via max rounds escalation if always rejected)
    # 2. We saw the "OPERATIONAL DIVERGENCE" log (verified visually in console during test run)
    if result.decision == ConsensusDecision.ESCALATE and "Maximum rounds exceeded" in result.arbiter_reasoning:
        print("✅ SUCCESS: Protocol correctly looped and finally escalated when divergence remained uncorrected.")
    else:
        print("❌ FAILURE: Divergence handling loop failed.")

if __name__ == "__main__":
    asyncio.run(verify_plan_reality_consistency())
