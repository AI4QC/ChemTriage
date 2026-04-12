import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, Reagent, SpatialZone, SynthesisPlan, SynthesisStep, ZoneStatus


async def verify_vision_failover_recovery():
    print("--- Verifying Vision Failover Recovery ---")

    config = Config.from_env()
    protocol = ConsensusProtocol(config, demo_mode=False)

    plan = SynthesisPlan(
        title="High Hazard Test",
        objective="Sodium Azide synthesis",
        steps=[SynthesisStep(step_number=1, description="Prepare sodium azide solution", reagents=[Reagent(name="sodium azide")])],
        all_reagents=[Reagent(name="sodium azide")],
        all_equipment=[],
    )

    env = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.SMOKE},
        vision_video_path="/mock/path/lab_mask_visible.mp4",
        temperature_celsius=25.0,
    )

    print("\n[Scenario] Fume hood is smoke-blinded; VisionGuard should attempt failover.")
    result = await protocol.evaluate_plan(plan, environment=env)
    print(f"\nFinal Decision: {result.decision.value}")

    vg_report = next((r for r in result.safety_reports if r.agent_name == "VisionGuard"), None)
    if vg_report:
        print(f"VisionGuard Risk: {vg_report.overall_risk.value}")
        for issue in vg_report.issues:
            print(f" - Issue: {issue.description}")
            if "IR camera successful" in issue.description:
                print("SUCCESS: Autonomous failover detected in logs.")

    print("\nVision failover recovery verification complete.")


if __name__ == "__main__":
    asyncio.run(verify_vision_failover_recovery())
