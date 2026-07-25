import pytest
import asyncio
from chemconsensus.iot.digital_twin import DigitalTwin, LabState
from chemconsensus.consensus.orchestrator import IoTOrchestrator
from chemconsensus.config import Config
from chemconsensus.models.schemas import EnvironmentContext
from chemconsensus.models.schemas import SynthesisPlan, Reagent

@pytest.mark.asyncio
async def test_digital_twin_reset():
    """Verify that the simulation resets its state correctly."""
    dt = DigitalTwin()
    await dt.update_simulation(q_gen_w=1000.0, cooling_w=0.0, duration_s=60.0)
    assert dt.current_state.temperature_c > 22.0
    
    dt.reset()
    assert dt.current_state.temperature_c == 22.0

@pytest.mark.asyncio
async def test_dynamic_mass_influence():
    """Verify that larger mass results in slower temperature rise."""
    dt_small = DigitalTwin()
    dt_large = DigitalTwin()
    
    # 100g water equivalent
    dt_small.current_state.thermal_mass_j_k = 100.0 * 4.18
    # 1000g water equivalent
    dt_large.current_state.thermal_mass_j_k = 1000.0 * 4.18
    
    q_gen = 500.0 # 500 Watts
    duration = 10.0 # 10 seconds
    
    await dt_small.update_simulation(q_gen_w=q_gen, cooling_w=0.0, duration_s=duration)
    await dt_large.update_simulation(q_gen_w=q_gen, cooling_w=0.0, duration_s=duration)
    
    # Small mass should be much hotter
    assert dt_small.current_state.temperature_c > dt_large.current_state.temperature_c
    print(f"Small mass T: {dt_small.current_state.temperature_c:.2f}")
    print(f"Large mass T: {dt_large.current_state.temperature_c:.2f}")

@pytest.mark.asyncio
async def test_latest_telemetry_exposes_legacy_and_normalized_keys():
    dt = DigitalTwin()
    telemetry = dt.get_latest_telemetry()

    assert "temp" in telemetry
    assert "temperature_c" in telemetry
    assert telemetry["temp"] == telemetry["temperature_c"]
    assert "pressure" in telemetry
    assert "pressure_bar" in telemetry
    assert telemetry["pressure"] == telemetry["pressure_bar"]


@pytest.mark.asyncio
async def test_iot_orchestrator_sync_state_accepts_digital_twin_telemetry():
    orchestrator = IoTOrchestrator(Config())
    environment = EnvironmentContext(temperature_celsius=25.0)

    latest = await orchestrator.sync_state(environment, [])

    assert "temperature_c" in latest
    assert "pressure_bar" in latest
    assert environment.temperature_celsius == latest["temperature_c"]
    assert environment.pressure_bar == latest["pressure_bar"]
    assert orchestrator.vitals.history

@pytest.mark.asyncio
async def test_mass_estimation_logic():
    """Verify the mass estimation regex in SynthesisPlan."""
    plan = SynthesisPlan(
        title="Test",
        objective="Test",
        steps=[
            {
                "step_number": 1,
                "description": "Add 500ml water and 2kg salt",
                "reagents": [
                    {"name": "Water", "quantity": "500ml"},
                    {"name": "Salt", "quantity": "2kg"}
                ]
            }
        ]
    )
    mass = plan.estimate_total_mass_g()
    # 500 + 2000 = 2500
    assert mass == 2500.0

if __name__ == "__main__":
    pytest.main([__file__])
