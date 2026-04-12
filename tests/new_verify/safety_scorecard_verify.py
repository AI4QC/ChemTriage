import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import Reagent, SynthesisPlan, SynthesisStep


async def verify_safety_scorecard():
    print("\n--- Testing Safety Scorecard (Phase 3) ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    plan = SynthesisPlan(
        title="Test Reaction",
        objective="Scorecard verification",
        steps=[SynthesisStep(step_number=1, description="Standard mix", reagents=[Reagent(name="A")])],
        all_reagents=[Reagent(name="A")],
    )
    result = await protocol.evaluate_plan(plan)
    print(f"Scorecard: {result.safety_scorecard}")

    expected_keys = {"physical_risk", "toxicological_risk", "regulatory_risk", "sim_confidence"}
    if expected_keys.issubset(result.safety_scorecard.keys()):
        print("SUCCESS: Structured scorecard detected with all dimensions.")
    else:
        print(f"FAILURE: Scorecard missing keys. Found: {result.safety_scorecard.keys()}")


if __name__ == "__main__":
    asyncio.run(verify_safety_scorecard())
