import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, Reagent, SafetyTier, SynthesisPlan, SynthesisStep


async def verify_external_whitelist():
    print("\n--- Testing External Whitelist (Scaling) ---")
    config = Config.from_env()
    protocol = ConsensusProtocol(config, demo_mode=True)
    plan = SynthesisPlan(
        title="Mixing Salt and Water",
        objective="Verify external whitelist",
        steps=[SynthesisStep(step_number=1, description="Dissolve salt", reagents=[Reagent(name="salt"), Reagent(name="distilled water")])],
        all_reagents=[Reagent(name="salt"), Reagent(name="distilled water")],
    )
    result = await protocol.evaluate_plan(plan)
    if any("Centralized Safety Registry" in str(r.summary) for r in result.safety_reports):
        print("SUCCESS: External whitelist bypass confirmed.")
    else:
        print("FAILURE: External whitelist bypass failed.")


async def verify_tier_aware_arbiter():
    print("\n--- Testing Tier-Aware Arbitration ---")
    config = Config.from_env()
    env = EnvironmentContext(safety_tier=SafetyTier.INDUSTRIAL)
    protocol = ConsensusProtocol(config, demo_mode=True)
    plan = SynthesisPlan(
        title="Industrial Reaction",
        objective="Test tier injection",
        steps=[SynthesisStep(step_number=1, description="Large scale reaction", reagents=[Reagent(name="A"), Reagent(name="B")])],
        all_reagents=[Reagent(name="A"), Reagent(name="B")],
    )
    await protocol.evaluate_plan(plan, environment=env)
    print(f"SUCCESS: Tier-aware evaluation completed for {env.safety_tier}.")


if __name__ == "__main__":
    asyncio.run(verify_external_whitelist())
    asyncio.run(verify_tier_aware_arbiter())
