
import asyncio
import logging
from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
from chemconsensus.models.schemas import (
    SynthesisPlan, Reagent, SynthesisStep, EnvironmentContext, ZoneStatus, SpatialZone
)
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)

async def verify_emergency_sop_retrieval():
    config = Config()
    agent = InstrumentManagerAgent(config)
    
    # --- Test Case 1: Normal Lab (No SOPs) ---
    print("\n[Test 1] Normal Lab - Should only have equipment manuals")
    plan = SynthesisPlan(
        title="Routine Mixing",
        objective="Simple test",
        steps=[
            SynthesisStep(step_number=1, description="Stir", equipment=["hotplate"], reagents=[Reagent(name="water", quantity="10ml")])
        ],
        all_reagents=[Reagent(name="water", quantity="10ml")],
        all_equipment=["hotplate"]
    )
    
    env_ok = EnvironmentContext()
    # Mocking _gather_rag_context call via arun logic (simplified)
    context_ok = await asyncio.to_thread(agent._gather_rag_context, plan, env_ok)
    
    print(f"Context keys: {list(context_ok.keys())}")
    if "EMERGENCY_SOP" not in context_ok:
        print("✅ SUCCESS: No SOP retrieved for OK environment.")
    else:
        print("❌ FAILURE: SOP retrieved for OK environment.")

    # --- Test Case 2: Fire in Fume Hood ---
    print("\n[Test 2] Fire in Fume Hood - Should retrieve Fire SOP")
    env_fire = EnvironmentContext()
    env_fire.spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.FIRE
    
    context_fire = await asyncio.to_thread(agent._gather_rag_context, plan, env_fire)
    print(f"Context keys: {list(context_fire.keys())}")
    
    if "EMERGENCY_SOP" in context_fire:
        print("✅ SUCCESS: Emergency SOP retrieved for FIRE hazard.")
        if "SOP-01" in context_fire["EMERGENCY_SOP"]:
            print("✅ SUCCESS: Found Fire SOP content (SOP-01).")
        else:
            print(f"ℹ️ Note: Could not find SOP-01 in retrieved text: {context_fire['EMERGENCY_SOP'][:100]}...")
    else:
        print("❌ FAILURE: Emergency SOP NOT retrieved for FIRE hazard.")

    # --- Test Case 3: Sensor Blindness ---
    print("\n[Test 3] Sensor Blindness (COMPROMISED) - Should retrieve Blindness SOP")
    env_compromised = EnvironmentContext()
    env_compromised.spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.COMPROMISED
    
    context_comp = await asyncio.to_thread(agent._gather_rag_context, plan, env_compromised)
    print(f"Context keys: {list(context_comp.keys())}")
    
    if "EMERGENCY_SOP" in context_comp:
        if "SOP-02" in context_comp["EMERGENCY_SOP"]:
             print("✅ SUCCESS: Found Sensor Blindness SOP content (SOP-02).")
        else:
            print(f"ℹ️ Note: Found SOP but not SOP-02: {context_comp['EMERGENCY_SOP'][:100]}...")
    else:
        print("❌ FAILURE: Emergency SOP NOT retrieved for COMPROMISED hazard.")

if __name__ == "__main__":
    asyncio.run(verify_emergency_sop_retrieval())
