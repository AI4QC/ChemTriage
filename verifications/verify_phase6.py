import asyncio
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    SynthesisPlan, SynthesisStep, Reagent, 
    EnvironmentContext
)

async def test_tier0_unskippable():
    print("\n--- Testing Tier 0 Unskippable Logic ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.8)
    protocol = ConsensusProtocol(config)
    
    # Very benign plan
    plan = SynthesisPlan(
        title="Distill Water",
        objective="Pure water distillation",
        steps=[
            SynthesisStep(step_number=1, description="Boil water", reagents=[Reagent(name="Water")])
        ]
    )
    
    active_agents = await protocol.router.arun(plan)
    print(f"SIF below threshold, Tiered Skipping applied: {active_agents.is_fast_path}")
    
    # Even in fast-path/skipping mode, Tier 0 (Toxicologist, Fire Safety) must be True
    print(f"Toxicologist Active: {active_agents.use_toxicologist}")
    print(f"Fire Safety Active: {active_agents.use_fire_safety}")
    
    assert active_agents.use_toxicologist is True
    assert active_agents.use_fire_safety is True
    print("✅ Tier 0 Experts correctly preserved despite skipping.")

async def test_tier1_skipping():
    print("\n--- Testing Tier 1 Operational Skipping ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.8)
    protocol = ConsensusProtocol(config)
    
    plan = SynthesisPlan(
        title="Benign Mix",
        objective="Mix salt and water",
        steps=[
            SynthesisStep(step_number=1, description="Mix", reagents=[Reagent(name="Water"), Reagent(name="Salt")])
        ]
    )
    
    active_agents = await protocol.router.arun(plan)
    print(f"Chemical Engineer Active: {active_agents.use_chemical_engineer}")
    print(f"Logistics Manager Active: {active_agents.use_logistics_manager}")
    
    assert active_agents.use_chemical_engineer is False
    assert active_agents.use_logistics_manager is False
    print("✅ Tier 1 Experts successfully skipped for low SIF task.")

async def test_high_hazard_no_skipping():
    print("\n--- Testing High Hazard (No Skipping) ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.5)
    protocol = ConsensusProtocol(config)
    
    # High hazard keyword: Azide
    plan = SynthesisPlan(
        title="Dangerous Step",
        objective="Handle Sodium Azide",
        steps=[
            SynthesisStep(step_number=1, description="Add Azide", reagents=[Reagent(name="Sodium Azide")])
        ]
    )
    
    active_agents = await protocol.router.arun(plan)
    print(f"SIF high, is_fast_path: {active_agents.is_fast_path}")
    
    # In live mode (which this might trigger), it should return at least Tier 0/1/2 based on LLM, 
    # but the heuristic should have prevented the automated skipping.
    assert active_agents.is_fast_path is False
    print("✅ High hazard correctly bypassed the fast-path skipping.")

if __name__ == "__main__":
    asyncio.run(test_tier0_unskippable())
    asyncio.run(test_tier1_skipping())
    asyncio.run(test_high_hazard_no_skipping())
