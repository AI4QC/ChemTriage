
import asyncio
import logging
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    SynthesisPlan, Reagent, SynthesisStep, EnvironmentContext, 
    SpatialZone, ZoneStatus
)
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)

async def verify_dynamic_decoupling():
    config = Config()
    # Ensure verification thresholds are known
    config.fire_threshold_c = 120.0 
    config.smoke_threshold_c = 80.0
    config.zone_recovery_temp_drop = 10.0
    
    protocol = ConsensusProtocol(config, demo_mode=True)

    # --- Test Case 1: Sodium Azide (Critical Hazard) ---
    print("\n[Test 1] Sodium Azide - Should lower fire threshold to 60C (120 * 0.5)")
    plan_azide = SynthesisPlan(
        title="Azide Test",
        objective="Verify dynamic fire threshold",
        steps=[
            SynthesisStep(step_number=1, description="Heat to 70C", reagents=[Reagent(name="sodium azide", quantity="1g")], temperature="70 C")
        ],
        all_reagents=[Reagent(name="sodium azide", quantity="1g")]
    )
    
    # We manually trigger a simulation step in the twin to see the effect
    calibration = await protocol.calibrator.arun(plan_azide)
    f_mod = calibration.get("fire_threshold_modifier", 1.0)
    protocol.digital_twin.fire_threshold_modifier = f_mod
    
    print(f"Calibration Modifier: {f_mod}")
    
    # Update simulation to 70C (we need ~35C rise, 500W * 600s / 8360 ~= 35.8C)
    await protocol.digital_twin.update_simulation(q_gen_w=500, cooling_w=0.0, duration_s=600)
    telemetry = protocol.digital_twin.get_latest_telemetry()
    status = telemetry["spatial_status"][SpatialZone.FUME_HOOD]
    
    print(f"Temp: {telemetry['temp']}C | Hood Status: {status.value}")
    if status == ZoneStatus.FIRE and f_mod == 0.5:
        print("✅ SUCCESS: Fire triggered at 70C due to azide modifier.")
    else:
        print("❌ FAILURE: Fire not triggered correctly.")

    # --- Test Case 2: Recovery ---
    print("\n[Test 2] Recovery - Cooling down to 30C")
    # Reset and cool
    await protocol.digital_twin.update_simulation(q_gen_w=0, cooling_w=100, duration_s=1200)
    telemetry_cool = protocol.digital_twin.get_latest_telemetry()
    status_cool = telemetry_cool["spatial_status"][SpatialZone.FUME_HOOD]
    
    print(f"Temp: {telemetry_cool['temp']}C | Hood Status: {status_cool.value}")
    if status_cool == ZoneStatus.OK:
        print("✅ SUCCESS: Zone recovered after cooling.")
    else:
        print("❌ FAILURE: Zone did not recover.")

if __name__ == "__main__":
    asyncio.run(verify_dynamic_decoupling())
