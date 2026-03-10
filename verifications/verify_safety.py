import asyncio
import os
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, SafetyTier, SynthesisPlan, Reagent, SynthesisStep

async def test_external_whitelist():
    print("\n--- Testing External Whitelist (Scaling) ---")
    config = Config.from_env()
    protocol = ConsensusProtocol(config, demo_mode=True)
    plan = SynthesisPlan(
        title="Mixing Salt and Water",
        objective="Verify external whitelist",
        steps=[SynthesisStep(step_number=1, description="Dissolve salt", reagents=[Reagent(name="salt"), Reagent(name="distilled water")])],
        all_reagents=[Reagent(name="salt"), Reagent(name="distilled water")]
    )
    result = await protocol.evaluate_plan(plan)
    # Check for "Centralized Safety Registry" or the expedited summary
    if any("Centralized Safety Registry" in str(r.summary) for r in result.safety_reports):
        print("✅ External whitelist bypass confirmed.")
    else:
        print("❌ External whitelist bypass failed.")

async def test_tier_aware_arbiter():
    print("\n--- Testing Tier-Aware Arbitration ---")
    config = Config.from_env()
    env = EnvironmentContext(safety_tier=SafetyTier.INDUSTRIAL)
    protocol = ConsensusProtocol(config, demo_mode=True)
    plan = SynthesisPlan(
        title="Industrial Reaction",
        objective="Test tier injection",
        steps=[SynthesisStep(step_number=1, description="Large scale reaction", reagents=[Reagent(name="A"), Reagent(name="B")])],
        all_reagents=[Reagent(name="A"), Reagent(name="B")]
    )
    result = await protocol.evaluate_plan(plan, environment=env)
    print(f"✅ Tier-Aware evaluation completed for {env.safety_tier}.")

async def test_monte_carlo():
    print("\n--- Testing Monte Carlo Uncertainty (Sim-to-Reality) ---")
    config = Config.from_env()
    protocol = ConsensusProtocol(config, demo_mode=True)
    
    # A plan that might trigger high variance
    plan = SynthesisPlan(
        title="Acid Base Neutralization",
        objective="Trigger high variance",
        steps=[
            SynthesisStep(step_number=1, description="Add sulfuric acid to sodium hydroxide", reagents=[Reagent(name="sulfuric acid"), Reagent(name="sodium hydroxide")])
        ],
        all_reagents=[Reagent(name="sulfuric acid"), Reagent(name="sodium hydroxide")]
    )
    
    result = await protocol.evaluate_plan(plan)
    has_uncertainty = any("MONTE CARLO ALERT" in i.description for r in result.safety_reports for i in r.issues)
    
    if has_uncertainty:
        print("✅ Monte Carlo uncertainty flag detected.")
    else:
        print("ℹ️ No uncertainty detected (expected behavior if exotherm is stable in simulation).")

if __name__ == "__main__":
    asyncio.run(test_external_whitelist())
    asyncio.run(test_tier_aware_arbiter())
    asyncio.run(test_monte_carlo())
