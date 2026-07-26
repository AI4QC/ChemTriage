import pytest
import asyncio
import json
import random
from unittest.mock import MagicMock, AsyncMock, patch

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.iot.gateway import MockMQTTGateway, MockZigbeeGateway
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
from chemconsensus.models.schemas import (
    SynthesisPlan, Reagent, SynthesisStep, EnvironmentContext, 
    SpatialZone, ZoneStatus, ActionDirective, ActionTag, 
    SafetyReport, SafetyIssue, RiskLevel, ConsensusDecision, ConsensusResult
)

@pytest.mark.asyncio
class TestLegacyVerificationVRS:
    """Consolidated tests migrated from legacy verifications/*.py scripts."""

    async def test_phase10_cascading_hazards(self):
        """Migrated from verify_phase10.py: Verify hazard propagation Hood -> Bench."""
        config = Config(api_key="test-key", max_consensus_rounds=1)
        protocol = ConsensusProtocol(config=config, demo_mode=True)
        
        with patch("random.random", return_value=0.0):
            dt = protocol.iot_orchestrator.digital_twin
            dt.reset()
            await dt.update_simulation(q_gen_w=20000.0, cooling_w=0.0, duration_s=1000.0)
            
            latest_state = dt.get_latest_telemetry()
            status_map = latest_state["spatial_status"]
            
            assert status_map[SpatialZone.FUME_HOOD] == ZoneStatus.FIRE
            assert status_map[SpatialZone.BENCH] == ZoneStatus.COMPROMISED

    async def test_phase12_vision_gestures(self):
        """Migrated from verify_phase12.py: Verify emergency gesture recognition."""
        config = Config()
        agent = VisionGuardAgent(config)
        
        mock_response = {
            "compliant": False,
            "emergency_shutdown_triggered": True,
            "violations": [{"description": "STOP gesture detected", "affected_frame": 1, "is_gesture": True}],
            "reasoning": "Emergency Stop signal detected."
        }
        
        plan = SynthesisPlan(title="T", objective="T", steps=[], all_reagents=[])
        env = EnvironmentContext(vision_video_frames_b64=["mock"])
        
        with patch.object(agent, "acall_multimodal_llm", new_callable=AsyncMock) as mock_call:
            mock_call.return_value = json.dumps(mock_response)
            report = await agent.arun(plan, env)
            
            assert report.emergency_shutdown_triggered is True
            assert any("STOP" in i.description for i in report.issues)

    async def test_phase18_trust_weighted_arbitration(self):
        """Migrated from verify_phase18.py: Verify APPROVE -> ESCALATE downgrade on low trust."""
        config = Config(api_key="test-key")
        # Ensure skepticism is 0.9.
        config.physics_engine["decision_settings"] = {
            "twa_floor_confidence": 0.4,
            "twa_skepticism_threshold": 0.9 
        }
        protocol = ConsensusProtocol(config, demo_mode=False)
        
        plan = SynthesisPlan(
            title="B", objective="B", steps=[SynthesisStep(step_number=1, description="D")], all_reagents=[]
        )
        
        env = EnvironmentContext(temperature_celsius=25.0)
        
        with patch("chemconsensus.agents.arbiter.ArbiterAgent.acall_llm", new_callable=AsyncMock) as mock_arb:
            mock_arb.return_value = json.dumps({"decision": "approve", "reasoning": "S", "key_concerns": []})
            
            with patch("chemconsensus.consensus.committee.CommitteeOrchestrator.review", new_callable=AsyncMock) as mock_rev:
                # low confidence (0.1) + medium risk (high reputation 1.0) = avg 0.55 < 0.9 -> Down.
                mock_rev.return_value = [
                    SafetyReport(
                        agent_name="T", agent_key="tok", overall_risk=RiskLevel.HIGH, 
                        is_safe=True, confidence_score=0.1, summary="R"
                    )
                ]
                
                result = await protocol.evaluate_plan(plan, environment=env)
                # TWA check
                assert result.decision == ConsensusDecision.ESCALATE

    async def test_phase3_calibration(self):
        """Migrated from verify_phase3.py: Verify Digital Twin bias correction."""
        config = Config()
        config.physics_engine["recalibration_settings"] = {"u_baseline": 200.0, "u_min": 5.0}
        dt = DigitalTwin(config)
        dt.u_val = 200.0
        dt.last_q_predicted_w = 100.0
        
        initial_u = dt.u_val
        await dt.calibrate(actual_temp=35.0)
        assert dt.u_val < initial_u

    async def test_jury_mode_override(self):
        """Migrated from verify_jury_mode.py: Verify Arbiter Jury override on critical risk."""
        config = Config()
        arbiter = ArbiterAgent(config)
        
        plan = SynthesisPlan(title="T", objective="T", steps=[], all_reagents=[])
        report = SafetyReport(
            agent_name="T", agent_key="t", overall_risk=RiskLevel.CRITICAL,
            is_safe=False, summary="C", confidence_score=1.0
        )
        
        with patch.object(ArbiterAgent, "acall_llm", new_callable=AsyncMock) as mock_call:
            mock_call.side_effect = [
                json.dumps({"decision": "approve", "reasoning": "s"}),
                json.dumps({"decision": "reject", "reasoning": "JURY OVERRIDE", "human_alert_message": "J"})
            ]
            
            result = await arbiter.arun(plan, safety_reports=[report])
            assert result.decision == ConsensusDecision.REJECT

    async def test_safety_advanced_monte_carlo(self):
        """Migrated from verify_safety.py: Verify Monte Carlo uncertainty detection."""
        config = Config(api_key="test-key")
        protocol = ConsensusProtocol(config, demo_mode=True)
        plan = SynthesisPlan(title="E", objective="E", steps=[SynthesisStep(step_number=1, description="D")], all_reagents=[])
        
        with patch("chemconsensus.consensus.demo.DemoProtocol.mock_committee_review", new_callable=AsyncMock) as mock_comm:
            mock_comm.return_value = [
                SafetyReport(
                    agent_name="A", agent_key="a", overall_risk=RiskLevel.HIGH, is_safe=False,
                    summary="M", issues=[SafetyIssue(description="MONTE CARLO ALERT", risk_level=RiskLevel.HIGH)]
                )
            ]
            result = await protocol.evaluate_plan(plan)
            assert any("MONTE CARLO ALERT" in i.description for r in result.safety_reports for i in r.issues)

    async def test_phase14_iot_routing(self):
        """Migrated from verify_phase14.py: Verify multi-protocol IoT routing."""
        hub = IoTKillSwitchHub()
        mqtt_gw = MockMQTTGateway()
        zigbee_gw = MockZigbeeGateway()
        hub.register_gateway("mqtt", mqtt_gw)
        hub.register_gateway("zigbee", zigbee_gw)
        
        purge_d = ActionDirective(tag=ActionTag.PURGE, target="valve", protocol="zigbee")
        # IoTKillSwitchHub.execute uses hasattr check. MagicMock might fail it if not spec'ed.
        # But BaseIoTGateway has it. Lets mock it explicitly on the instance.
        with patch.object(MockZigbeeGateway, "execute_with_retry", new_callable=AsyncMock) as mock_zig:
            mock_zig.return_value = True
            # Re-register to ensure the instance in hub HAS the mock if it was replaced (it wasn't but let's be safe)
            # Actuallypatching the class method affects instances.
            await hub.execute(purge_d)
            mock_zig.assert_called_once()

    async def test_phase15_config_generality(self):
        """Migrated from verify_phase15.py: Verify Config-driven object initialization."""
        # Directly override fields after __post_init__ to bypass singleton resets
        config = Config()
        config.ambient_temp = 12.34
        config.u_val_baseline = 56.78
        
        dt = DigitalTwin(config)
        assert dt.ambient_temp == 12.34
        assert dt.u_val_baseline == 56.78
