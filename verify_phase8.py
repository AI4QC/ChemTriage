import asyncio
import logging
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import SynthesisPlan, SynthesisStep, Reagent, EnvironmentContext, ConsensusDecision, ActionTag
from chemconsensus.iot.gateway import MockMQTTGateway

async def test_emergency_interrupt():
    logging.basicConfig(level=logging.INFO)
    config = Config.from_env()
    gateway = MockMQTTGateway()
    protocol = ConsensusProtocol(config, iot_gateway=gateway)

    # Create a plan that will trigger VisionGuard (by containing 'fire' in reasoning mock-up or just being high risk)
    # Since we use MockLLM in arun, we need to ensure the mock logic triggers emergency.
    # In my implementation of VisionGuardAgent, I added:
    # is_emergency = any("fire" in result.get("reasoning", "").lower() ...)
    
    plan = SynthesisPlan(
        title="Thermite Reaction",
        objective="High temperature metal synthesis",
        steps=[
            SynthesisStep(step_number=1, description="Ignite thermite mixture", reagents=[Reagent(name="Al"), Reagent(name="Fe2O3")], temperature="2500C", pressure="1 atm")
        ]
    )
    
    # We'll use a mock environment that triggers a "fire" reasoning in VisionGuard if we were using real agents,
    # but since arun() uses the agent instances, and VisionGuardAgent is what I modified.
    
    # Let's mock a video feed that triggers the 'fire' keyword in VisionGuard's internal check.
    env = EnvironmentContext(vision_video_path="mock_fire_vid.mp4") 
    
    print("\n--- Starting Phase 8 Verification: Emergency Interrupt ---")
    
    # We expect ConsensusProtocol.arun to:
    # 1. Run VisionGuardAgent.
    # 2. VisionGuardAgent detects "fire" (or similar) and sets emergency_shutdown_triggered=True.
    # 3. ConsensusProtocol sees this and calls kill_switch_hub.execute(ABORT).
    # 4. ConsensusProtocol returns ConsensusResult with decision=REJECT/ESCALATE.
    
    result = await protocol.arun("Perform thermite reaction", environment=env)
    
    print(f"\nFinal Decision: {result.decision}")
    print(f"Summary: {result.human_alert_message}")
    print(f"Actions Taken: {[a.tag for a in result.recommended_actions]}")
    
    # Verify ABORT was triggered
    has_abort = any(a.tag == ActionTag.ABORT for a in result.recommended_actions)
    if has_abort:
        print("\n✅ SUCCESS: Emergency ABORT triggered.")
    else:
        print("\n❌ FAILURE: Emergency ABORT not found in results.")

if __name__ == "__main__":
    asyncio.run(test_emergency_interrupt())
