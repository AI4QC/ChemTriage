"""Verification script for Phase 17: Autonomous Safety Recovery."""

import asyncio
import os
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import EnvironmentContext, SpatialZone, ZoneStatus, SynthesisPlan, SynthesisStep, Reagent

async def test_blindness_recovery():
    print("--- Phase 17: Testing Autonomous Safety Recovery (Sensor Blindness) ---")
    
    # 1. Setup Config
    config = Config.from_env()
    # We use demo_mode=False so that we hit the actual agent.arun() logic
    # but the LLM calls will go to the configured provider.
    protocol = ConsensusProtocol(config, demo_mode=False)
    
    # 2. Construct a plan with a HAZARDOUS reagent to avoid any benign bypasses
    plan = SynthesisPlan(
        title="High Hazard Test",
        objective="Sodium Azide synthesis",
        steps=[SynthesisStep(step_number=1, description="Prepare sodium azide solution", reagents=[Reagent(name="sodium azide")])],
        all_reagents=[Reagent(name="sodium azide")],
        all_equipment=[]
    )
    
    # 3. Scenario: Fume Hood is blinded by SMOKE
    # But we provide a path that contains 'mask' to simulate a possible IR swap
    env = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.SMOKE},
        vision_video_path="/mock/path/lab_mask_visible.mp4", # Mock path
        temperature_celsius=25.0
    )
    
    print("\n[Scenario] Fume hood is SMOKE-blinded. VisionGuard should attempt IR failover.")
    result = await protocol.evaluate_plan(plan, environment=env)
    
    # Verify results
    print(f"\nFinal Decision: {result.decision.value}")
    
    # Check if any reports mention the IR fallback
    vg_report = next((r for r in result.safety_reports if r.agent_name == "VisionGuard"), None)
    if vg_report:
        print(f"VisionGuard Risk: {vg_report.overall_risk.value}")
        for issue in vg_report.issues:
            print(f" - Issue: {issue.description}")
            if "IR camera successful" in issue.description:
                print("✅ TEST PASSED: Autonomous failover detected in logs!")
    
    # Check for recovery SOP log
    print("\n[Verification Complete]")

if __name__ == "__main__":
    asyncio.run(test_blindness_recovery())
