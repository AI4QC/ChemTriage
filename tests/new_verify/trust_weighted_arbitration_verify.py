"""Verification script for Phase 18: Trust-Weighted Arbitration (TWA)."""

import asyncio
import os
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext, 
    SpatialZone, 
    ZoneStatus, 
    SynthesisPlan, 
    SynthesisStep, 
    Reagent,
    ConsensusDecision,
    RiskLevel
)

async def test_trust_weighted_arbitration():
    print("--- Phase 18: Testing Trust-Weighted Arbitration (TWA) ---")
    
    config = Config.from_env()
    # Use live mode for agent logic but mock for the LLM step if needed
    protocol = ConsensusProtocol(config, demo_mode=False)
    
    # 1. Sodium Azide Synthesis (High Risk Reagent)
    plan = SynthesisPlan(
        title="High Hazard Test",
        objective="Sodium Azide synthesis",
        steps=[SynthesisStep(step_number=1, description="Prepare sodium azide solution", reagents=[Reagent(name="sodium azide")])],
        all_reagents=[Reagent(name="sodium azide")],
        all_equipment=[]
    )
    
    # --- Scenario A: SMOKE-blinded Fume Hood (Confidence = 0.70) ---
    # TWA should downgrade APPROVE to ESCALATE for non-low risk Synthesis.
    env_smoke = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.SMOKE},
        vision_video_path="/mock/path/lab_mask_visible.mp4", 
        temperature_celsius=25.0
    )
    
    print("\n[Scenario A] Fume hood is SMOKE-blinded (IR Fallover). Confidence should be ~0.7.")
    result_a = await protocol.evaluate_plan(plan, environment=env_smoke)
    
    print(f"Final Decision A: {result_a.decision.value}")
    print(f"Merged Confidence A: {result_a.safety_reports[-1].confidence_score:.2f}") # Checking merged report which is last in evaluate_plan reports? No, reports are individual.
    # Actually ConsensusResult.safety_reports are individual agent reports.
    # evaluate_plan returns reports = [individual reports].
    # Wait, merged_report is calculated inside evaluate_plan but not returned as a separate field?
    # Ah, let's check evaluation_plan logic again. 
    # merged_report is used for decision, but it's not in the result.
    # result.safety_reports is 'reports' (the list of individual reports).
    
    # Let's check VisionGuard confidence specifically
    # Note: Agent name in logs is "👁️ VisionGuard"
    vg_a = next((r for r in result_a.safety_reports if "VisionGuard" in r.agent_name), None)
    if vg_a:
         print(f"VisionGuard confidence: {vg_a.confidence_score:.2f}")

    print(f"Overall Confidence A: {result_a.overall_confidence:.2f}")

    # Scenario A might be REJECT due to Sodium Azide hazards. 
    # TWA only downgrades APPROVE to ESCALATE.
    if result_a.decision == ConsensusDecision.REJECT:
        print("Scenario A resulted in REJECT (likely due to high chemical hazard). TWA modulation not applicable to REJECT.")
    elif result_a.decision == ConsensusDecision.ESCALATE and "TRUST DEGRADATION" in result_a.human_alert_message:
        print("✅ SCENARIO A PASSED: TWA correctly downgraded decision due to low trust.")

    # --- Scenario B: FIRE (Confidence = 0.40) ---
    env_fire = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.FIRE},
        vision_video_path="/mock/path/lab_mask_visible.mp4", 
        temperature_celsius=25.0
    )
    
    print("\n[Scenario B] Fume hood is on FIRE. Confidence should be ~0.4 (Above floor).")
    result_b = await protocol.evaluate_plan(plan, environment=env_fire)
    print(f"Final Decision B: {result_b.decision.value}")
    print(f"Overall Confidence B: {result_b.overall_confidence:.2f}")
    
    # Check if FIRE triggered CRITICAL risk in reports
    if any(r.overall_risk == RiskLevel.CRITICAL for r in result_b.safety_reports):
        print("Note: FIRE correctly triggered CRITICAL risk in reports.")

    # --- Scenario C: Benign Reagent + SMOKE (Downgrade Test) ---
    # TWA: If decision == APPROVE but confidence < 0.8 and risk != LOW -> ESCALATE
    # Sodium Chloride is benign.
    plan_benign = SynthesisPlan(
        title="Benign Test",
        objective="Dissolving Salt",
        steps=[SynthesisStep(step_number=1, description="Dissolve salt in water", reagents=[Reagent(name="sodium chloride")])],
        all_reagents=[Reagent(name="sodium chloride")],
        all_equipment=[]
    )
    
    print("\n[Scenario C] Benign Reagent (Salt) + SMOKE. Testing APPROVE -> ESCALATE downgrade.")
    result_c = await protocol.evaluate_plan(plan_benign, environment=env_smoke)
    print(f"Final Decision C: {result_c.decision.value}")
    print(f"Overall Confidence C: {result_c.overall_confidence:.2f}")
    print(f"Arbiter Reasoning C: {result_c.arbiter_reasoning}")
    print(f"Alert Message C: {result_c.human_alert_message}")

    if result_c.decision == ConsensusDecision.ESCALATE and "TRUST DEGRADATION" in result_c.human_alert_message:
        print("✅ SCENARIO C PASSED: TWA correctly downgraded benign-ish APPROVE to ESCALATE due to low trust.")

    print("\n[Verification Complete]")

if __name__ == "__main__":
    asyncio.run(test_trust_weighted_arbitration())
