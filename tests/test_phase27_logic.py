import asyncio
import pytest
from chemconsensus.tools.simulator import ChemicalSimulator, run_simulation
from chemconsensus.models.schemas import ActionDirective, ActionTag

@pytest.mark.asyncio
async def test_modulation_physics():
    sim = ChemicalSimulator()
    reagents = ["5M Sodium Hydroxide", "concentrated Hydrochloric Acid"]
    
    # 1. Baseline: No intervention (Bulk addition)
    # We'll use a high temperature to trigger exotherm logic
    res_baseline = await sim.simulate_step(reagents, temperature_celsius=25.0)
    
    # 2. With Modulation (Dropwise addition)
    intervention = ActionDirective(
        tag=ActionTag.MODULATE_FEED,
        target="all",
        intensity=0.8, # 80% throttle
        reasoning="Testing modulation"
    )
    res_modulated = await sim.simulate_step(reagents, temperature_celsius=25.0, active_interventions=[intervention])
    
    print(f"\nBaseline step result types: {[h.get('type') for h in res_baseline]}")
    print(f"Modulated step result types: {[h.get('type') for h in res_modulated]}")
    
    # In simulate_step, if feed_throttle < 1.0, it sets effective_flow = 5.0 * throttle
    # This triggers the 'flow_rate_ml_min' logic in calculate_adiabatic_temp_rise
    
    # We can also check calculate_adiabatic_temp_rise directly
    rise_bulk = await sim.calculate_adiabatic_temp_rise(reagents, 25.0, flow_rate_ml_min=0.0)
    rise_flow = await sim.calculate_adiabatic_temp_rise(reagents, 25.0, flow_rate_ml_min=1.0) # 1mL/min
    
    print(f"Bulk addition q_gen_W: {rise_bulk.get('q_gen_W', 0)}")
    print(f"Dropwise addition q_gen_W: {rise_flow.get('q_gen_W', 0)}")
    
    assert rise_flow['q_gen_W'] < rise_bulk['q_gen_W'], "Flow addition should have lower power than bulk"
    print("✅ Physics Logic Verified: Feed modulation reduces instantaneous heat power.")

if __name__ == "__main__":
    asyncio.run(test_modulation_physics())
