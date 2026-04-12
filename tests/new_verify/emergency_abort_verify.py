import asyncio
import logging

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.iot.gateway import MockMQTTGateway
from chemconsensus.models.schemas import ActionTag, EnvironmentContext


async def verify_emergency_abort():
    logging.basicConfig(level=logging.INFO)
    config = Config.from_env()
    gateway = MockMQTTGateway()
    protocol = ConsensusProtocol(config, iot_gateway=gateway)

    env = EnvironmentContext(vision_video_path="mock_fire_vid.mp4")

    print("\n--- Verifying Emergency Abort ---")
    result = await protocol.arun("Perform thermite reaction", environment=env)

    print(f"\nFinal Decision: {result.decision}")
    print(f"Summary: {result.human_alert_message}")
    print(f"Actions Taken: {[a.tag for a in result.recommended_actions]}")

    has_abort = any(a.tag == ActionTag.ABORT for a in result.recommended_actions)
    if has_abort:
        print("\nSUCCESS: Emergency ABORT triggered.")
    else:
        print("\nFAILURE: Emergency ABORT not found in results.")


if __name__ == "__main__":
    asyncio.run(verify_emergency_abort())
