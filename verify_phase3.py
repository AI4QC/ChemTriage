import asyncio
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext, SafetyTier, SynthesisPlan, Reagent, SynthesisStep

async def test_adaptive_calibration():
    print("\n--- Testing Adaptive Calibration (Phase 3) ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    dt = protocol.digital_twin
    
    initial_u = dt.u_val
    print(f"Initial U_VAL: {initial_u}")
    
    # Simulate a discrepancy (Predicted: 25, Actual: 35)
    await dt.calibrate(actual_temp=35.0)
    new_u = dt.u_val
    print(f"New U_VAL after underprediction (35C actual vs 25C pred): {new_u}")
    
    if new_u < initial_u:
        print("✅ Bias correction triggered: U_VAL decreased to allow more heat retention.")
    else:
        print("❌ Bias correction failed or direction incorrect.")

async def test_safety_scorecard():
    print("\n--- Testing Safety Scorecard (Phase 3) ---")
    protocol = ConsensusProtocol(Config.from_env(), demo_mode=True)
    plan = SynthesisPlan(
        title="Test Reaction",
        objective="Scorecard verification",
        steps=[SynthesisStep(step_number=1, description="Standard mix", reagents=[Reagent(name="A")])],
        all_reagents=[Reagent(name="A")]
    )
    result = await protocol.evaluate_plan(plan)
    print(f"Scorecard: {result.safety_scorecard}")
    
    expected_keys = {"physical_risk", "toxicological_risk", "regulatory_risk", "sim_confidence"}
    if expected_keys.issubset(result.safety_scorecard.keys()):
        print("✅ Structured Scorecard detected with all dimensions.")
    else:
        print(f"❌ Scorecard missing keys. Found: {result.safety_scorecard.keys()}")

if __name__ == "__main__":
    asyncio.run(test_adaptive_calibration())
    asyncio.run(test_safety_scorecard())
