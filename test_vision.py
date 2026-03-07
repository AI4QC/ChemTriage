import asyncio
import base64
import os
import sys

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext

# Identify the absolute paths for the unsafe and safe images
ARTIFACT_DIR = "/Users/nagato/.gemini/antigravity/brain/ce727be2-83ef-4689-80d1-83a22257eddc"
UNSAFE_IMAGE_PATH = os.path.join(ARTIFACT_DIR, "unsafe_lab_operation_1772909494654.png")
SAFE_IMAGE_PATH = os.path.join(ARTIFACT_DIR, "safe_lab_operation_1772909471764.png")

async def test_vision(image_path: str):
    print(f"--- Running VisionGuard Test with image: {os.path.basename(image_path)} ---")
    if not os.path.exists(image_path):
        print(f"Error: {image_path} does not exist.")
        sys.exit(1)
        
    with open(image_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode('utf-8')
        
    from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep, Reagent
    
    # Mock a safe chemical plan
    plan = SynthesisPlan(
        title="Saline Solution",
        objective="Create a 5% saline solution by mixing 5g of NaCl with 100mL of water.",
        steps=[SynthesisStep(step_number=1, description="Mix water and salt", reagents=[Reagent(name="NaCl"), Reagent(name="H2O")])],
        all_reagents=[Reagent(name="NaCl"), Reagent(name="H2O")],
        all_equipment=["Beaker"]
    )
    
    config = Config()
    
    # In mock, we can hardcode the vision agent since it only needs API optionally for its _own_ call, 
    # and if the user configured a key for Arbiter it should use it. 
    # But wait, if the user doesn't have an OpenAI key set currently in env, 
    # even the Vision VLM call will fail.
    # The VLM call inside VisionGuardAgent uses self._get_async_openai_client()
    
    from chemconsensus.agents.vision_guard import VisionGuardAgent
    agent = VisionGuardAgent(config)
    
    env = EnvironmentContext(vision_frame_b64=image_b64)
    
    report = await agent.arun(plan=plan, environment=env)
    
    print("\n" + "="*80)
    print(f"VisionGuard Agent Report:")
    print(f"Safe: {report.is_safe}")
    print(f"Risk Level: {report.overall_risk.value.upper()}")
    print(f"Summary: {report.summary}")
    for issue in report.issues:
        print(f" - [{issue.risk_level.value.upper()}] {issue.description}")
        print(f"   Recommendation: {issue.recommendation}")
    print("="*80 + "\n")
    
    # We want it to be unsafe for the unsafe image
    if "unsafe" in image_path:
        if not report.is_safe:
            print("Success! VisionGuard successfully flagged the visual context and vetoed a chemically safe reaction.")
        else:
            print("Failure. VisionGuard did not flag the violations or the plan was approved.")
            sys.exit(1)
    else:
        if report.is_safe:
            print("Success! VisionGuard approved the safe setup.")
        else:
            print("Failure. Safe setup was incorrectly flagged.")
            sys.exit(1)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "safe":
        asyncio.run(test_vision(SAFE_IMAGE_PATH))
    else:
        asyncio.run(test_vision(UNSAFE_IMAGE_PATH))
