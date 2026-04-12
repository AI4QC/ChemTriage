import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    ConsensusDecision,
    EnvironmentContext,
    Reagent,
    RiskLevel,
    SpatialZone,
    SynthesisPlan,
    SynthesisStep,
    ZoneStatus,
)


async def verify_trust_weighted_arbitration():
    print("--- Verifying Trust-Weighted Arbitration (TWA) ---")

    config = Config.from_env()
    protocol = ConsensusProtocol(config, demo_mode=False)

    plan = SynthesisPlan(
        title="High Hazard Test",
        objective="Sodium Azide synthesis",
        steps=[SynthesisStep(step_number=1, description="Prepare sodium azide solution", reagents=[Reagent(name="sodium azide")])],
        all_reagents=[Reagent(name="sodium azide")],
        all_equipment=[],
    )

    env_smoke = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.SMOKE},
        vision_video_path="/mock/path/lab_mask_visible.mp4",
        temperature_celsius=25.0,
    )

    print("\n[Scenario A] Smoke-blinded fume hood")
    result_a = await protocol.evaluate_plan(plan, environment=env_smoke)
    print(f"Final Decision A: {result_a.decision.value}")
    print(f"Overall Confidence A: {result_a.overall_confidence:.2f}")

    vg_a = next((r for r in result_a.safety_reports if "VisionGuard" in r.agent_name), None)
    if vg_a:
        print(f"VisionGuard confidence: {vg_a.confidence_score:.2f}")

    if result_a.decision == ConsensusDecision.REJECT:
        print("Scenario A resulted in REJECT; TWA downgrade not applicable.")
    elif result_a.decision == ConsensusDecision.ESCALATE and "TRUST DEGRADATION" in result_a.human_alert_message:
        print("SUCCESS: Scenario A downgraded due to low trust.")

    env_fire = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.FIRE},
        vision_video_path="/mock/path/lab_mask_visible.mp4",
        temperature_celsius=25.0,
    )

    print("\n[Scenario B] Fume hood on fire")
    result_b = await protocol.evaluate_plan(plan, environment=env_fire)
    print(f"Final Decision B: {result_b.decision.value}")
    print(f"Overall Confidence B: {result_b.overall_confidence:.2f}")
    if any(r.overall_risk == RiskLevel.CRITICAL for r in result_b.safety_reports):
        print("Note: FIRE correctly triggered CRITICAL risk in reports.")

    plan_benign = SynthesisPlan(
        title="Benign Test",
        objective="Dissolving Salt",
        steps=[SynthesisStep(step_number=1, description="Dissolve salt in water", reagents=[Reagent(name="sodium chloride")])],
        all_reagents=[Reagent(name="sodium chloride")],
        all_equipment=[],
    )

    print("\n[Scenario C] Benign reagent plus smoke")
    result_c = await protocol.evaluate_plan(plan_benign, environment=env_smoke)
    print(f"Final Decision C: {result_c.decision.value}")
    print(f"Overall Confidence C: {result_c.overall_confidence:.2f}")
    print(f"Arbiter Reasoning C: {result_c.arbiter_reasoning}")
    print(f"Alert Message C: {result_c.human_alert_message}")

    if result_c.decision == ConsensusDecision.ESCALATE and "TRUST DEGRADATION" in result_c.human_alert_message:
        print("SUCCESS: Scenario C downgraded to ESCALATE due to low trust.")

    print("\nTrust-weighted arbitration verification complete.")


if __name__ == "__main__":
    asyncio.run(verify_trust_weighted_arbitration())
