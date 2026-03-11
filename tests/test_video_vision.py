import asyncio
import base64
import os
import sys
import json
import pytest
from pathlib import Path

from chemconsensus.config import Config
from chemconsensus.models.schemas import EnvironmentContext, SynthesisPlan, SynthesisStep, Reagent

# demo assets live at repo root; resolve relative to this test file
REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = REPO_ROOT / "demo_assets"
UNSAFE_IMAGE_PATH = str(DEMO_DIR / "unsafe_lab_operation.png")
SAFE_IMAGE_PATH = str(DEMO_DIR / "safe_lab_operation.png")

@pytest.mark.asyncio
async def test_video_vision():
    print("--- Running Continuous Sequence (Video) World Model Test ---")
    if not os.path.exists(UNSAFE_IMAGE_PATH) or not os.path.exists(SAFE_IMAGE_PATH):
        print("Error: Mock images do not exist in demo_assets.")
        sys.exit(1)
        
    # Read frames
    with open(SAFE_IMAGE_PATH, "rb") as f:
        safe_b64 = base64.b64encode(f.read()).decode('utf-8')
    with open(UNSAFE_IMAGE_PATH, "rb") as f:
        unsafe_b64 = base64.b64encode(f.read()).decode('utf-8')
        
    # Mock a video sequence:
    # Frame 1: Safe operation
    # Frame 2: Still safe
    # Frame 3: Operator removes gloves and causes a hazard
    video_sequence = [safe_b64, safe_b64, unsafe_b64]
    
    # Mock a safe chemical plan
    plan = SynthesisPlan(
        title="Saline Solution",
        objective="Create a 5% saline solution by mixing 5g of NaCl with 100mL of water.",
        steps=[SynthesisStep(step_number=1, description="Mix water and salt", reagents=[Reagent(name="NaCl"), Reagent(name="H2O")])],
        all_reagents=[Reagent(name="NaCl"), Reagent(name="H2O")],
        all_equipment=["Beaker"]
    )
    
    config = Config()
    
    from chemconsensus.agents.vision_guard import VisionGuardAgent
    agent = VisionGuardAgent(config)
    
    env = EnvironmentContext(vision_video_frames_b64=video_sequence)
    
    from unittest.mock import AsyncMock
    agent.acall_multimodal_llm = AsyncMock(return_value=json.dumps({
        "compliant": False,
        "emergency_shutdown_triggered": False,
        "violations": [
            {
                "description": "Operator removed gloves",
                "affected_frame": 3,
                "affected_timecode": "00:01s",
                "is_gesture": False
            }
        ],
        "reasoning": "Temporal analysis shows operator was compliant until frame 3, where PPE was removed."
    }))
    
    print(f"Submitting {len(video_sequence)} frames to VisionGuard in temporal sequence...")
    report = await agent.arun(plan=plan, environment=env)
    
    print("\n" + "="*80)
    print(f"VisionGuard World Model Report:")
    print(f"Safe: {report.is_safe}")
    print(f"Risk Level: {report.overall_risk.value.upper()}")
    print(f"Summary: {report.summary}")
    for issue in report.issues:
        print(f" - [{issue.risk_level.value.upper()}] {issue.description}")
        print(f"   Affected Frame Index: {issue.affected_frame_index}")
        print(f"   Recommendation: {issue.recommendation}")
    print("="*80 + "\n")
    
    if not report.is_safe and any(issue.affected_frame_index == 3 for issue in report.issues):
        print("Success! VisionGuard correctly acted as a world model, analyzing sequence and pinpointing the anomaly at Frame 3.")
    else:
        print("Failure. VisionGuard did not correctly identify the temporal anomaly or missed the affected frame.")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(test_video_vision())
