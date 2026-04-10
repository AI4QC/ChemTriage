import asyncio
import logging
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import SynthesisPlan, Reagent, SynthesisStep, EnvironmentContext, SpatialZone, ZoneStatus

logging.basicConfig(level=logging.INFO)

async def verify_cascading_hazards():
    """Verify that a physical hazard propagates and causes infrastructure failure."""
    print("\n" + "="*50)
    print("PHASE 10 VERIFICATION: CASCADING HAZARDS")
    print("="*50)

    # Initialize protocol in Demo Mode
    config = Config.from_env()
    protocol = ConsensusProtocol(config=config, demo_mode=True)
    
    # 1. Create a "Hot" plan that will trigger the Digital Twin's heat threshold
    # Sodium Azide solution preparation is normally stable, but we'll mock the Simulator 
    # to return a very high temperature in Demo Mode or just rely on the test structure.
    # Actually, we can manually trigger the Digital Twin for this test.
    
    plan = SynthesisPlan(
        title="High-Temp Azide Synth",
        objective="Verify cascading failure logic",
        steps=[
            SynthesisStep(
                step_number=1,
                description="Rapidly heat the solution to 500 °C",
                reagents=[Reagent(name="sodium azide", quantity="10g")],
                temperature="500 °C"
            )
        ],
        all_reagents=[Reagent(name="sodium azide", quantity="10g")]
    )

    env = EnvironmentContext(vision_video_path="mock_feed.mp4")
    
    print("\n[Step 1] Running protocol with high-temperature plan...")
    # NOTE: In our mock/demo mode for protocol, the Digital Twin is updated based on 'trajectory'
    # We need to ensure the trajectory contains a high enough T.
    
    # Run the consensus arun
    result = await protocol.arun(plan, env)
    
    # Inspect history for zone compromised
    latest_state = protocol.digital_twin.get_latest_telemetry()
    status_map = latest_state["spatial_status"]
    
    print(f"\n[Telemetry] Final Temperature: {latest_state['temp']}°C")
    print(f"[Telemetry] Hood Status: {status_map[SpatialZone.FUME_HOOD].value}")
    print(f"[Telemetry] Bench Status: {status_map[SpatialZone.BENCH].value}")

    # Check for VisionGuard blindness in the first round's combined report
    first_round_report = result.safety_reports[0]
    vg_issue = next((i for i in first_round_report.issues if "SENSOR BLINDNESS" in i.description or i.agent_source == "VisionGuard"), None)
    
    if vg_issue and first_round_report.overall_risk == "critical":
        print(f"\n✅ SUCCESS: VisionGuard detected SENSOR BLINDNESS due to zone failure.")
        print(f"   Issue: {vg_issue.description}")
    else:
        print(f"\n❌ FAILURE: VisionGuard did not report sensor blindness in combined report.")
        if first_round_report:
            print(f"   Report Risk: {first_round_report.overall_risk}")

    if status_map[SpatialZone.BENCH] == ZoneStatus.COMPROMISED:
        print(f"✅ SUCCESS: Cascading failure propagated from Hood -> Bench.")
    else:
        print(f"❌ FAILURE: Cascade did not reach the Bench.")

    print("\n" + "="*50)

if __name__ == "__main__":
    asyncio.run(verify_cascading_hazards())
