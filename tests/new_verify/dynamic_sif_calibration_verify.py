import asyncio

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext


async def verify_dynamic_sif_calibration():
    print("\n--- Verifying Dynamic SIF Calibration ---")
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)
    env = EnvironmentContext()

    print("\n[Test 1] Benign substance")
    result_benign = await protocol.arun("Add water to a beaker", environment=env)
    print(f"Decision: {result_benign.decision}")
    print("Expected calibration should stay near benign baseline.")

    print("\n[Test 2] Hazardous substance")
    result_hazard = await protocol.arun("Prepare a solution of Sodium Azide", environment=env)
    print(f"Decision: {result_hazard.decision}")
    print("Expected calibration should rise to critical hazard behavior.")


if __name__ == "__main__":
    asyncio.run(verify_dynamic_sif_calibration())
