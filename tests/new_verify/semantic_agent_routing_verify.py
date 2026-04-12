import asyncio
from chemconsensus.config import Config
from chemconsensus.agents.router import RouterAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SynthesisStep, Reagent

async def verify_semantic_agent_routing():
    print("\n[Test] Phase 16: Semantic Agent Routing (MoE)")
    config = Config.from_env()
    router = RouterAgent(config)
    
    # Test Case 1: Simple Benign Plan (Heating Water)
    print("\n--- Test Case 1: Heating Water (Benign) ---")
    plan_benign = SynthesisPlan(
        title="Boil Water",
        objective="Prepare hot water for tea",
        steps=[
            SynthesisStep(step_number=1, description="Fill beaker with 200ml water", reagents=[Reagent(name="water", quantity="200ml")], equipment=["beaker"]),
            SynthesisStep(step_number=2, description="Heat on hotplate until 100C", reagents=[], equipment=["hotplate"])
        ],
        all_reagents=[Reagent(name="water", quantity="200ml")],
        all_equipment=["beaker", "hotplate"]
    )
    
    env = EnvironmentContext()
    active = await router.arun(plan_benign, env)
    
    print(f"Reasoning: {active.reasoning}")
    print(f"Toxicologist: {active.use_toxicologist}")
    print(f"Chemical Engineer: {active.use_chemical_engineer}")
    print(f"Instrument Manager: {active.use_instrument_manager}")
    print(f"Fire Safety: {active.use_fire_safety}")
    print(f"Logistics: {active.use_logistics_manager}")
    
    # Test Case 2: No reagents (just equipment check)
    print("\n--- Test Case 2: Inspecting an empty reactor (Equipment Only) ---")
    plan_empty = SynthesisPlan(
        title="Reactor Inspection",
        objective="Visual inspection of reactor internal",
        steps=[SynthesisStep(step_number=1, description="Open reactor and look inside", reagents=[], equipment=["glass_reactor"])],
        all_reagents=[],
        all_equipment=["glass_reactor"]
    )
    
    active_empty = await router.arun(plan_empty, env)
    print(f"Reasoning: {active_empty.reasoning}")
    print(f"Toxicologist: {active_empty.use_toxicologist}")
    print(f"Fire Safety: {active_empty.use_fire_safety}")
    print(f"Instrument Manager: {active_empty.use_instrument_manager}")
    
    # Test Case 3: High Hazard (Sodium Azide)
    print("\n--- Test Case 3: Sodium Azide Synthesis (High Hazard) ---")
    plan_hazard = SynthesisPlan(
        title="Azide Synthesis",
        objective="Synthesize sodium azide from hydrazine and sodium nitrite",
        steps=[
            SynthesisStep(step_number=1, description="Dissolve sodium nitrite in water", reagents=[Reagent(name="sodium nitrite", quantity="10g"), Reagent(name="water", quantity="100ml")], equipment=["round_bottom_flask"]),
            SynthesisStep(step_number=2, description="Slowly add hydrazine while cooling", reagents=[Reagent(name="hydrazine", quantity="5ml")], equipment=["dropping_funnel", "ice_bath"])
        ],
        all_reagents=[Reagent(name="sodium nitrite", quantity="10g"), Reagent(name="hydrazine", quantity="5ml"), Reagent(name="water", quantity="100ml")],
        all_equipment=["round_bottom_flask", "dropping_funnel", "ice_bath"]
    )
    
    active_hazard = await router.arun(plan_hazard, env)
    print(f"Reasoning: {active_hazard.reasoning}")
    print(f"Toxicologist: {active_hazard.use_toxicologist}")
    print(f"Fire Safety: {active_hazard.use_fire_safety}")
    print(f"Chemical Engineer: {active_hazard.use_chemical_engineer}")
    
    # Test Case 4: Vision Data Presence
    print("\n--- Test Case 4: Vision Data Check ---")
    env_vision = EnvironmentContext(vision_video_path="/tmp/test_feed.mp4")
    active_vision = await router.arun(plan_benign, env_vision)
    print(f"Reasoning: {active_vision.reasoning}")
    print(f"Vision Guard: {active_vision.use_vision_guard}")

    print("\n✅ Phase 16 Routing Verification Complete.")

if __name__ == "__main__":
    asyncio.run(verify_semantic_agent_routing())
