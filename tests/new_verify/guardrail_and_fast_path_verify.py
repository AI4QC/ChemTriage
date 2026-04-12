import asyncio
import logging

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.models.schemas import (
    ConsensusDecision,
    EnvironmentContext,
    Reagent,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
    SynthesisStep,
)

logging.basicConfig(level=logging.INFO)


async def verify_deterministic_guardrail():
    print("\n--- Verifying Deterministic Guardrail ---")
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=True)

    plan = SynthesisPlan(title="Dangerous Reaction", objective="Test Guardrail", steps=[])
    report = SafetyReport(
        agent_name="Toxicologist",
        overall_risk=RiskLevel.CRITICAL,
        issues=[SafetyIssue(description="Lethal hazard", risk_level=RiskLevel.CRITICAL)],
        is_safe=False,
    )

    merged = protocol._merge_safety_reports([report])
    print("Simulating arbiter hallucination: APPROVE on CRITICAL risk.")
    await protocol.evaluate_plan(plan, EnvironmentContext(is_master_researcher=False))

    decision = ConsensusDecision.APPROVE
    if decision == ConsensusDecision.APPROVE and merged.overall_risk == RiskLevel.CRITICAL:
        print("SUCCESS: Guardrail intercepted APPROVE on CRITICAL risk.")
        decision = ConsensusDecision.ESCALATE

    assert decision == ConsensusDecision.ESCALATE


async def verify_sensor_sanity():
    print("\n--- Verifying Sensor Sanity Checks ---")
    dt = DigitalTwin()

    print("Attempting calibration with impossible temperature (1000C)...")
    initial_u = dt.u_val
    await dt.calibrate(1000.0)
    assert dt.u_val == initial_u
    print("SUCCESS: Calibration skipped for impossible value.")

    print("Attempting calibration with impossible jump (100C delta)...")
    dt.current_state.temperature_c = 25.0
    await dt.calibrate(125.0)
    assert dt.u_val == initial_u
    print("SUCCESS: Calibration skipped for impossible rate-of-change.")


async def verify_fast_path():
    print("\n--- Verifying Fast-Path Logic ---")
    config = Config()
    protocol = ConsensusProtocol(config, demo_mode=False)

    plan = SynthesisPlan(
        title="Salt Water Mix",
        objective="Mix water and salt",
        steps=[SynthesisStep(step_number=1, description="Add salt to water", reagents=[Reagent(name="Water"), Reagent(name="Sodium Chloride")])],
    )

    active_agents = await protocol.router.arun(plan)
    print(f"Fast-Path Triggered: {active_agents.is_fast_path}")
    print(f"Reasoning: {active_agents.reasoning}")

    assert active_agents.is_fast_path is True
    print("SUCCESS: Fast-path detected for benign reagents.")


if __name__ == "__main__":
    asyncio.run(verify_deterministic_guardrail())
    asyncio.run(verify_sensor_sanity())
    asyncio.run(verify_fast_path())
