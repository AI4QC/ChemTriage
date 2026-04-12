import asyncio
import logging

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import Reagent, SpatialZone, SynthesisPlan, SynthesisStep, ZoneStatus

logging.basicConfig(level=logging.INFO)


async def verify_property_feedback_and_persistent_damage():
    print("\n[Test] Property Feedback and Persistent Damage")
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)

    print("\n[Test 1] Ethanol real properties")
    plan_eth = SynthesisPlan(
        title="Ethanol Test",
        objective="Verify real properties",
        steps=[SynthesisStep(step_number=1, description="Room temp mix", reagents=[Reagent(name="ethanol", quantity="10ml")])],
        all_reagents=[Reagent(name="ethanol", quantity="10ml")],
    )

    calibration = await protocol.calibrator.arun(plan_eth)
    protocol.digital_twin.flash_point_c = calibration["flash_point_c"]
    protocol.digital_twin.autoignition_c = calibration["autoignition_temp_c"]

    print(
        f"Calibration: Flash={protocol.digital_twin.flash_point_c}C, "
        f"Auto={protocol.digital_twin.autoignition_c}C"
    )

    await protocol.digital_twin.update_simulation(q_gen_w=0, cooling_w=0, duration_s=1)
    telemetry = protocol.digital_twin.get_latest_telemetry()
    status = telemetry["spatial_status"][SpatialZone.FUME_HOOD]
    print(f"Temp: {telemetry['temp']}C | Status: {status.value}")

    if status == ZoneStatus.SMOKE:
        print("SUCCESS: Smoke triggered by ethanol flash point.")
    else:
        print(f"FAILURE: Smoke not triggered (Status: {status.value}).")

    print("\n[Test 2] Feedback loop after ventilation loss")
    u_init = protocol.digital_twin.u_val
    print(f"Current U_VAL: {u_init}")

    await protocol.digital_twin.update_simulation(q_gen_w=5000, cooling_w=0, duration_s=600)
    telemetry_fire = protocol.digital_twin.get_latest_telemetry()
    u_after = protocol.digital_twin.u_val
    print(f"Temp: {telemetry_fire['temp']}C | Status: {telemetry_fire['spatial_status'][SpatialZone.FUME_HOOD].value}")
    print(f"New U_VAL: {u_after}")

    if u_after < u_init:
        print("SUCCESS: U_VAL reduced after compromised ventilation.")
    else:
        print("FAILURE: U_VAL did not change.")

    print("\n[Test 3] Persistent damage after cooling")
    protocol.digital_twin.current_state.temperature_c = 10.0
    await protocol.digital_twin.update_simulation(q_gen_w=0, cooling_w=500, duration_s=600)
    telemetry_cool = protocol.digital_twin.get_latest_telemetry()
    status_cool = telemetry_cool["spatial_status"][SpatialZone.FUME_HOOD]

    print(f"Temp: {telemetry_cool['temp']}C | Status: {status_cool.value}")
    if status_cool == ZoneStatus.FIRE:
        print("SUCCESS: FIRE state persisted despite cooling.")
    else:
        print("FAILURE: FIRE state cleared unexpectedly.")


if __name__ == "__main__":
    asyncio.run(verify_property_feedback_and_persistent_damage())
