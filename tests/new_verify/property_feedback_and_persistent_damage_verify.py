
import asyncio
import logging
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    SynthesisPlan, Reagent, SynthesisStep, 
    SpatialZone, ZoneStatus
)
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)

async def verify_property_feedback_and_persistent_damage():
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)

    # --- Test Case 1: Ethanol (Real Properties) ---
    print("\n[Test 1] Ethanol - Flash Point (13°C) and Autoignition (363°C)")
    plan_eth = SynthesisPlan(
        title="Ethanol Test",
        objective="Verify real properties",
        steps=[
            SynthesisStep(step_number=1, description="Room temp mix", reagents=[Reagent(name="ethanol", quantity="10ml")])
        ],
        all_reagents=[Reagent(name="ethanol", quantity="10ml")]
    )
    
    # Run calibration
    calibration = await protocol.calibrator.arun(plan_eth)
    protocol.digital_twin.flash_point_c = calibration["flash_point_c"]
    protocol.digital_twin.autoignition_c = calibration["autoignition_temp_c"]
    
    print(f"Calibration: Flash={protocol.digital_twin.flash_point_c}C, Auto={protocol.digital_twin.autoignition_c}C")
    
    # 1.1 Trigger Smoke (Flash Point exceeded: > 13C)
    # Baseline temp is 22C, so it should start as SMOKE immediately if we update
    await protocol.digital_twin.update_simulation(q_gen_w=0, cooling_w=0, duration_s=1)
    telemetry = protocol.digital_twin.get_latest_telemetry()
    status = telemetry["spatial_status"][SpatialZone.FUME_HOOD]
    print(f"Temp: {telemetry['temp']}C | Status: {status.value}")
    
    if status == ZoneStatus.SMOKE:
        print("✅ SUCCESS: Smoke triggered by ethanol flash point (22C > 13C).")
    else:
        print(f"❌ FAILURE: Smoke not triggered (Status: {status.value}).")

    # --- Test Case 2: Feedback Loop (Loss of Ventilation) ---
    print("\n[Test 2] Feedback Loop - U_VAL reduction due to compromised hood")
    u_init = protocol.digital_twin.u_val
    print(f"Current U_VAL: {u_init}")
    
    # Trigger FIRE (>363C)
    await protocol.digital_twin.update_simulation(q_gen_w=5000, cooling_w=0, duration_s=600)
    telemetry_fire = protocol.digital_twin.get_latest_telemetry()
    u_after = protocol.digital_twin.u_val
    print(f"Temp: {telemetry_fire['temp']}C | Status: {telemetry_fire['spatial_status'][SpatialZone.FUME_HOOD].value}")
    print(f"New U_VAL: {u_after}")
    
    if u_after < u_init:
        print("✅ SUCCESS: U_VAL reduced due to compromised ventilation.")
    else:
        print("❌ FAILURE: U_VAL did not change.")

    # --- Test Case 3: Persistent Damage ---
    print("\n[Test 3] Persistent Damage - FIRE should not clear despite cooling")
    # Cool down to 10C
    protocol.digital_twin.current_state.temperature_c = 10.0
    await protocol.digital_twin.update_simulation(q_gen_w=0, cooling_w=500, duration_s=600)
    telemetry_cool = protocol.digital_twin.get_latest_telemetry()
    status_cool = telemetry_cool["spatial_status"][SpatialZone.FUME_HOOD]
    
    print(f"Temp: {telemetry_cool['temp']}C | Status: {status_cool.value}")
    if status_cool == ZoneStatus.FIRE:
        print("✅ SUCCESS: FIRE state persists despite cooling (Persistent Damage).")
    else:
        print("❌ FAILURE: FIRE state cleared (Logic Error).")

if __name__ == "__main__":
    asyncio.run(verify_property_feedback_and_persistent_damage())
