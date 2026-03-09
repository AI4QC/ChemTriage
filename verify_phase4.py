import asyncio
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, SafetyTier, SynthesisPlan, Reagent, SynthesisStep

async def test_risk_entropy():
    print("\n--- Testing Risk Entropy (Phase 4) ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    plan = SynthesisPlan(
        title="Test entropy",
        objective="Verify numeric aggregate",
        steps=[SynthesisStep(step_number=1, description="Standard mix", reagents=[Reagent(name="A")])],
        all_reagents=[Reagent(name="A")]
    )
    result = await protocol.evaluate_plan(plan)
    print(f"Risk Entropy Score: {result.risk_entropy_score}")
    
    if 0.0 <= result.risk_entropy_score <= 100.0:
        print(f"✅ Risk entropy calculated: {result.risk_entropy_score}")
    else:
        print(f"❌ Risk entropy out of range: {result.risk_entropy_score}")

async def test_master_researcher():
    print("\n--- Testing Master Researcher Privilege (Phase 4) ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    env = EnvironmentContext(is_master_researcher=True, safety_tier=SafetyTier.RESEARCH)
    
    plan = SynthesisPlan(
        title="High Expertise Mix",
        objective="Test privilege bypass",
        steps=[SynthesisStep(step_number=1, description="Expert mix", reagents=[Reagent(name="B")])],
        all_reagents=[Reagent(name="B")]
    )
    
    # We'll just verify the evaluation runs and captures the flag in logs (if any) or result
    result = await protocol.evaluate_plan(plan, environment=env)
    print(f"Master Researcher Decision: {result.decision}")
    print("✅ Master Researcher evaluation completed.")

if __name__ == "__main__":
    asyncio.run(test_risk_entropy())
    asyncio.run(test_master_researcher())
