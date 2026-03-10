
import asyncio
from chemconsensus.config import Config
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.agents.arbiter import ArbiterAgent

async def verify_phase15_generality():
    print("\n[Test] Phase 15: Generality & Config-Driven Behavior")
    
    # 1. Test DigitalTwin initialization from Config
    print("\n--- Testing DigitalTwin Generality ---")
    custom_config = Config(
        ambient_temp=40.0,
        u_val_baseline=10.0,
        calibration_learning_rate=0.1
    )
    dt = DigitalTwin(custom_config)
    
    print(f"Config Ambient: {custom_config.ambient_temp}°C")
    print(f"Twin Initial Temp: {dt.current_state.temperature_c}°C")
    print(f"Twin U-Val: {dt.u_val_baseline}")
    
    assert dt.current_state.temperature_c == 40.0, "DigitalTwin failed to adopt custom ambient temp"
    assert dt.u_val_baseline == 10.0, "DigitalTwin failed to adopt custom U-Val baseline"
    
    # 2. Test Arbiter dynamic threshold injection
    print("\n--- Testing Arbiter Dynamic Prompting ---")
    arbiter_config = Config(mc_variance_threshold=25.0)
    arbiter = ArbiterAgent(arbiter_config)
    prompt = arbiter.get_system_prompt()
    
    print(f"Config Variance Threshold: {arbiter_config.mc_variance_threshold}°C")
    has_correct_threshold = f">{arbiter_config.mc_variance_threshold}C" in prompt
    print(f"Prompt has correct threshold: {has_correct_threshold}")
    
    assert has_correct_threshold, "Arbiter failed to inject dynamic threshold into prompt"

    print("\n✅ Phase 15 Generality Verification Complete.")

if __name__ == "__main__":
    asyncio.run(verify_phase15_generality())
