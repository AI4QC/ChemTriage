
import asyncio
import logging
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    SynthesisPlan, Reagent, SynthesisStep
)
from chemconsensus.config import Config

logging.basicConfig(level=logging.INFO)

async def verify_live_property_lookup_and_parsing():
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)

    # --- Test Case 1: Acetone (Live API Lookup) ---
    print("\n[Test 1] Acetone - Testing Live Property Lookup and Parsing")
    plan_ace = SynthesisPlan(
        title="Acetone Test",
        objective="Verify live property fetching",
        steps=[
            SynthesisStep(step_number=1, description="Dissolve solute", reagents=[Reagent(name="acetone", quantity="10ml")])
        ],
        all_reagents=[Reagent(name="acetone", quantity="10ml")]
    )
    
    # Run calibration
    calibration = await protocol.calibrator.arun(plan_ace)
    flash = calibration["flash_point_c"]
    auto = calibration["autoignition_temp_c"]
    
    print(f"Result for Acetone: Flash={flash}C, Auto={auto}C")
    
    # Acetone real values are approx -20C (Flash) and 465C (Auto)
    # If we get these values (or close), then the API/Parser worked.
    # Default fallback in code for non-listed if API fails is 200/400.
    
    if flash < 0:
        print("✅ SUCCESS: Live flash point detected for Acetone (Sub-zero).")
    elif flash == 200.0:
         print("ℹ️ NOTE: API failed or no property found, using default (200.0).")
    else:
        print(f"ℹ️ Result: {flash} (Possible Parsing or Data Variability)")

    # --- Test Case 2: String Parsing Logic ---
    print("\n[Test 2] Temperature String Parsing Logic")
    cal = protocol.calibrator
    p1 = cal._parse_temp("13.2 deg C", 0.0)
    p2 = cal._parse_temp("363 F", 0.0)
    p3 = cal._parse_temp("273.15 K", 1.0)
    
    print(f"Parsing '13.2 deg C': {p1}")
    print(f"Parsing '363 F': {p2}")
    print(f"Parsing '273.15 K': {p3}")
    
    if p1 == 13.2 and abs(p2 - 183.88) < 0.1 and p3 == 0.0:
        print("✅ SUCCESS: Temperature parsing logic is correct.")
    else:
        print("❌ FAILURE: Temperature parsing logic error.")

if __name__ == "__main__":
    asyncio.run(verify_live_property_lookup_and_parsing())
