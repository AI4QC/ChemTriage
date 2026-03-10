
import asyncio
import json
import logging
from unittest.mock import MagicMock, AsyncMock
from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, RiskLevel
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)

async def verify_phase12():
    config = Config()
    agent = VisionGuardAgent(config)

    # Mock the VLM call to simulate different scenarios
    # scenario 1: Emergency Stop Gesture
    mock_response_gesture = {
        "compliant": False,
        "emergency_shutdown_triggered": True,
        "violations": [
            {
                "description": "User displayed open palm 'STOP' gesture to camera",
                "affected_frame": 1,
                "is_gesture": True
            }
        ],
        "reasoning": "Step 4: Emergency Stop signal detected. Triggering immediate halt."
    }

    # scenario 2: Normal compliant run
    mock_response_ok = {
        "compliant": True,
        "emergency_shutdown_triggered": False,
        "violations": [],
        "reasoning": "1. Operator wearing PPE. 2. Actions match plan. 3. No hazards."
    }

    plan = SynthesisPlan(title="VLM Test", objective="Test gesture detection", steps=[], all_reagents=[])
    env = EnvironmentContext(vision_video_frames_b64=["base64_mock"])

    # Test Scenario 1
    print("\n[Test 1] Emergency Gesture Recognition")
    agent.acall_multimodal_llm = AsyncMock(return_value=json.dumps(mock_response_gesture))
    report_gesture = await agent.arun(plan, env)
    
    print(f"Overall Risk: {report_gesture.overall_risk}")
    print(f"Emergency Triggered: {report_gesture.emergency_shutdown_triggered}")
    print(f"Summary: {report_gesture.summary}")
    
    if report_gesture.emergency_shutdown_triggered and "STOP" in report_gesture.issues[0].description:
        print("✅ SUCCESS: VisionGuard correctly identified emergency gesture and triggered shutdown.")
    else:
        print("❌ FAILURE: Gesture recognition logic failed.")

    # Test Scenario 2
    print("\n[Test 2] Compliant Visual Monitoring")
    agent.acall_multimodal_llm = AsyncMock(return_value=json.dumps(mock_response_ok))
    report_ok = await agent.arun(plan, env)
    
    if report_ok.is_safe and not report_ok.emergency_shutdown_triggered:
        print("✅ SUCCESS: Compliant sequence passed.")
    else:
        print("❌ FAILURE: Compliant sequence wrongly flagged.")

if __name__ == "__main__":
    asyncio.run(verify_phase12())
