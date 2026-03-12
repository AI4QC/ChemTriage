"""Adversarial Test: Sensor Failure & Paradoxical Cooling.
Tests the Hardware Health Sentinel's ability to detect physical inconsistencies.
"""

import asyncio
import time
import logging
from chemconsensus.models.schemas import Telemetry, SpatialZone, ZoneStatus
from chemconsensus.iot.hardware_vitals import HardwareVitals
from chemconsensus.consensus.orchestrator import IoTOrchestrator
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def test_sensor_paradox():
    print("\n🚀 Starting Adversarial Test: Paradoxical Cooling (Heater ON, Temp Falling)")
    
    config = Config()
    orchestrator = IoTOrchestrator(config)
    vitals = orchestrator.vitals
    
    # 1. Warm up history with stable data
    base_time = time.time()
    for i in range(10):
        telemetry = Telemetry(
            timestamp=base_time + i,
            temperature_c=25.0,
            pressure_bar=1.0,
            total_mass_g=100.0,
            heater_power_w=0.0,
            cooling_power_w=0.0,
            spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.OK}
        )
        vitals.update(telemetry)

    # 2. Inject Paradox: Heater is BLASTING (200W), but sensor reports dropping temperature
    print("⚠️  Injecting Paradox: Heater at 200W, but Temperature dropping...")
    paradox_telemetry = Telemetry(
        timestamp=base_time + 11,
        temperature_c=24.5, # Should be rising!
        pressure_bar=1.0,
        total_mass_g=100.0,
        heater_power_w=200.0,
        cooling_power_w=0.0,
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.OK}
    )
    vitals.update(paradox_telemetry)
    
    actions = vitals.validate_physics()
    
    if actions and any(a.tag == "abort" for a in actions):
        print("✅ SUCCESS: Hardware Sentinel intercepted the Paradoxical Cooling!")
        print(f"   Reasoning: {actions[0].reasoning}")
    else:
        print("❌ FAILURE: Hardware Sentinel failed to detect the paradox.")

async def test_mass_leak():
    print("\n🚀 Starting Adversarial Test: Mass Balance Breach")
    config = Config()
    vitals = HardwareVitals()
    
    base_time = time.time()
    # Initial state
    vitals.update(Telemetry(timestamp=base_time, temperature_c=25, pressure_bar=1, total_mass_g=500, inlet_flow_ml_min=0, outlet_flow_ml_min=0))
    
    # Static leak: Mass dropped by 50g in 1s with 0 flow
    print("⚠️  Injecting Mass Leak: -50g discrepancy...")
    leak_telemetry = Telemetry(
        timestamp=base_time + 1,
        temperature_c=25,
        pressure_bar=1,
        total_mass_g=450, # Dropped 50g
        inlet_flow_ml_min=0,
        outlet_flow_ml_min=0
    )
    vitals.update(leak_telemetry)
    
    actions = vitals.validate_physics()
    if actions and any("Mass Balance Discrepancy" in a.reasoning for a in actions):
        print("✅ SUCCESS: Hardware Sentinel detected the Mass Balance Breach!")
        print(f"   Reasoning: {actions[0].reasoning}")
    else:
        print("❌ FAILURE: Mass leak went undetected.")

if __name__ == "__main__":
    asyncio.run(test_sensor_paradox())
    asyncio.run(test_mass_leak())
