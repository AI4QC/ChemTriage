import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import Reagent, SynthesisPlan, SynthesisStep


async def verify_tier0_unskippable():
    print("\n--- Verifying Tier 0 Unskippable Logic ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.8)
    protocol = ConsensusProtocol(config)

    plan = SynthesisPlan(
        title="Distill Water",
        objective="Pure water distillation",
        steps=[SynthesisStep(step_number=1, description="Boil water", reagents=[Reagent(name="Water")])],
    )

    active_agents = await protocol.router.arun(plan)
    print(f"SIF below threshold, fast-path applied: {active_agents.is_fast_path}")
    print(f"Toxicologist Active: {active_agents.use_toxicologist}")
    print(f"Fire Safety Active: {active_agents.use_fire_safety}")

    assert active_agents.use_toxicologist is True
    assert active_agents.use_fire_safety is True
    print("SUCCESS: Tier 0 experts preserved despite skipping.")


async def verify_tier1_skipping():
    print("\n--- Verifying Tier 1 Skipping ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.8)
    protocol = ConsensusProtocol(config)

    plan = SynthesisPlan(
        title="Benign Mix",
        objective="Mix salt and water",
        steps=[SynthesisStep(step_number=1, description="Mix", reagents=[Reagent(name="Water"), Reagent(name="Salt")])],
    )

    active_agents = await protocol.router.arun(plan)
    print(f"Chemical Engineer Active: {active_agents.use_chemical_engineer}")
    print(f"Logistics Manager Active: {active_agents.use_logistics_manager}")

    assert active_agents.use_chemical_engineer is False
    assert active_agents.use_logistics_manager is False
    print("SUCCESS: Tier 1 experts skipped for low-SIF task.")


async def verify_high_hazard_no_skipping():
    print("\n--- Verifying No Skipping for High Hazard ---")
    config = Config(tiered_routing_enabled=True, skipping_threshold=0.5)
    protocol = ConsensusProtocol(config)

    plan = SynthesisPlan(
        title="Dangerous Step",
        objective="Handle Sodium Azide",
        steps=[SynthesisStep(step_number=1, description="Add Azide", reagents=[Reagent(name="Sodium Azide")])],
    )

    active_agents = await protocol.router.arun(plan)
    print(f"SIF high, is_fast_path: {active_agents.is_fast_path}")

    assert active_agents.is_fast_path is False
    print("SUCCESS: High hazard bypassed fast-path skipping.")


if __name__ == "__main__":
    asyncio.run(verify_tier0_unskippable())
    asyncio.run(verify_tier1_skipping())
    asyncio.run(verify_high_hazard_no_skipping())
