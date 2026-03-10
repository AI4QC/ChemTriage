import asyncio
import os
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import EnvironmentContext, Reagent, SynthesisStep, SynthesisPlan

async def test_dynamic_calibration():
    print("\n--- Starting Phase 9 Verification: Dynamic Calibration ---")
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)
    env = EnvironmentContext()

    # Test Case 1: Benign (Water)
    print("\n[Test 1] Benign Substance (Water)")
    plan_benign = SynthesisPlan(
        title="Water Mixing",
        objective="Mix water with water",
        steps=[
            SynthesisStep(step_number=1, description="Add water to beaker", reagents=[Reagent(name="Water")], temperature="25C", pressure="1 atm")
        ]
    )
    # Inject plan directly to test arun parts or use a mock. 
    # For simplicity, we'll run the full arun with a specific prompt.
    result_benign = await protocol.arun("Add water to a beaker", environment=env)
    print(f"Decision: {result_benign.decision}")
    print(f"SIF Calibration logged above should be ~0.2 (Benign)")

    # Test Case 2: Hazardous (Sodium Azide - Azide group)
    print("\n[Test 2] Hazardous Substance (Sodium Azide)")
    result_hazard = await protocol.arun("Prepare a solution of Sodium Azide", environment=env)
    print(f"Decision: {result_hazard.decision}")
    print(f"SIF Calibration logged above should be 1.0 (Critical Hazard)")

if __name__ == "__main__":
    asyncio.run(test_dynamic_calibration())
