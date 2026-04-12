import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, Reagent, SafetyTier, SynthesisPlan, SynthesisStep


async def verify_risk_entropy():
    print("\n--- Verifying Risk Entropy ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    plan = SynthesisPlan(
        title="Test entropy",
        objective="Verify numeric aggregate",
        steps=[SynthesisStep(step_number=1, description="Standard mix", reagents=[Reagent(name="A")])],
        all_reagents=[Reagent(name="A")],
    )
    result = await protocol.evaluate_plan(plan)
    print(f"Risk Entropy Score: {result.risk_entropy_score}")

    if 0.0 <= result.risk_entropy_score <= 100.0:
        print(f"SUCCESS: Risk entropy calculated: {result.risk_entropy_score}")
    else:
        print(f"FAILURE: Risk entropy out of range: {result.risk_entropy_score}")


async def verify_master_researcher_privilege():
    print("\n--- Verifying Master Researcher Privilege ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    env = EnvironmentContext(is_master_researcher=True, safety_tier=SafetyTier.RESEARCH)

    plan = SynthesisPlan(
        title="High Expertise Mix",
        objective="Test privilege bypass",
        steps=[SynthesisStep(step_number=1, description="Expert mix", reagents=[Reagent(name="B")])],
        all_reagents=[Reagent(name="B")],
    )

    result = await protocol.evaluate_plan(plan, environment=env)
    print(f"Master Researcher Decision: {result.decision}")
    print("SUCCESS: Master researcher evaluation completed.")


if __name__ == "__main__":
    asyncio.run(verify_risk_entropy())
    asyncio.run(verify_master_researcher_privilege())
