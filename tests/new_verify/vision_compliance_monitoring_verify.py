import asyncio
import json
import logging
from unittest.mock import AsyncMock

from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import EnvironmentContext, SynthesisPlan

logging.basicConfig(level=logging.INFO)


async def verify_vision_compliance_monitoring():
    config = Config()
    agent = VisionGuardAgent(config)

    mock_response_ok = {
        "compliant": True,
        "emergency_shutdown_triggered": False,
        "violations": [],
        "reasoning": "Operator wearing PPE and actions match plan.",
    }

    plan = SynthesisPlan(title="VLM Test", objective="Test compliant visual monitoring", steps=[], all_reagents=[])
    env = EnvironmentContext(vision_video_frames_b64=["base64_mock"])

    print("\n[Test] Compliant Visual Monitoring")
    agent.acall_multimodal_llm = AsyncMock(return_value=json.dumps(mock_response_ok))
    report_ok = await agent.arun(plan, env)

    if report_ok.is_safe and not report_ok.emergency_shutdown_triggered:
        print("SUCCESS: Compliant sequence passed.")
    else:
        print("FAILURE: Compliant sequence wrongly flagged.")


if __name__ == "__main__":
    asyncio.run(verify_vision_compliance_monitoring())
