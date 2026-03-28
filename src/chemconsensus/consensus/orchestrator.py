"""IoT and Hardware Orchestration for ChemConsensus.

Coordinates between Digital Twin simulations, physical IoT sensors, 
and the hardware Sentinel to ensure safety alignment between code and lab.
"""

from __future__ import annotations

import logging
from typing import Any
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.iot.sentinel import Sentinel
from chemconsensus.iot.hardware_vitals import HardwareVitals
from chemconsensus.models.schemas import ActionDirective, ActionTag, SentinelStatus, SpatialZone, ZoneStatus, Telemetry

logger = logging.getLogger(__name__)

class IoTOrchestrator:
    """Manages the lifecycle of hardware safety components."""

    def __init__(self, config: Any, iot_gateway: Any | None = None):
        self.config = config
        self.iot_gateway = iot_gateway
        self.kill_switch_hub = IoTKillSwitchHub(iot_gateway)
        self.digital_twin = DigitalTwin(config)
        self.sentinel = Sentinel(self.digital_twin, self.kill_switch_hub)
        self.vitals = HardwareVitals(getattr(self.digital_twin, "physics_config", None))
        self._active_interventions: list[ActionDirective] = []

    async def start(self):
        """Boot up the hardware monitoring sentinel."""
        await self.sentinel.start()

    def reset(self):
        """Reset digital twin state for a new plan."""
        self.digital_twin.reset()
        self._active_interventions = []

    async def sync_state(self, environment: Any, trajectory: list[dict[str, Any]]):
        """Synchronize simulation trajectory with the digital twin and environment."""
        self.digital_twin.flash_point_c = getattr(self.config, "flash_point_c", 200.0)
        # In practice, these would come from CalibrationAgent as seen in original protocol
        
        for t_step in trajectory:
            await self.digital_twin.update_simulation(
                q_gen_w=t_step.get("q_gen_w", 0.1),
                cooling_w=getattr(self.config, "default_cooling_w", 0.0),
                duration_s=t_step.get("dt_seconds", 1.0)
            )
        
        latest = self.digital_twin.get_latest_telemetry()
        # Calibrate against real environment sensors if available
        await self.digital_twin.calibrate(
            actual_temp=environment.temperature_celsius,
            dt_seconds=1.0
        )

        latest_temp = latest.get("temperature_c", latest.get("temp"))
        latest_pressure = latest.get("pressure_bar", latest.get("pressure"))
        if latest_temp is None or latest_pressure is None:
            raise KeyError("DigitalTwin telemetry missing temperature/pressure fields")
        
        # Update environment context with latest simulated/sensed values
        environment.spatial_status = latest.get("spatial_status", environment.spatial_status)
        environment.temperature_celsius = latest_temp
        environment.pressure_bar = latest_pressure
        
        # Phase 4: Hardware Health Sentinel Cross-Validation
        telemetry_obj = Telemetry(
            temperature_c=latest_temp,
            pressure_bar=latest_pressure,
            status=latest["status"],
            sensor_entropy=latest.get("sensor_entropy", 0.0),
            spatial_status=latest.get("spatial_status", {}),
            # In a real system, these would come from the IoT Gateway
            total_mass_g=latest.get("total_mass_g"),
            heater_power_w=latest.get("heater_power_w"),
            cooling_power_w=latest.get("cooling_power_w")
        )
        self.vitals.update(telemetry_obj)
        vitals_actions = self.vitals.validate_physics()
        if vitals_actions:
            logger.warning(f"🚨 HARDWARE VITALS ALERT: {vitals_actions[0].reasoning}")
            await self.execute_actions(vitals_actions)

        return latest

    async def execute_actions(self, actions: list[ActionDirective]):
        """Dispatch physical actions to the hardware hub."""
        for action in actions:
            await self.kill_switch_hub.execute(action)
            if action.tag != ActionTag.ABORT:
                self._active_interventions.append(action)

    @property
    def active_interventions(self) -> list[ActionDirective]:
        return self._active_interventions

    def check_sentinel_trip(self) -> bool:
        """Check if the hardware sentinel has triggered an emergency shutdown."""
        return self.sentinel.shared_status.value == SentinelStatus.TRIPPED

    async def confirm_hardware_state(self, timeout_s: float = 3.0) -> bool:
        """Poll gateway to confirm shutdown state, acting as second phase of 2PC."""
        if not self.iot_gateway:
            return True
            
        import asyncio
        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout_s:
            status = getattr(self.iot_gateway, "get_status", lambda: "SHUTDOWN_CONFIRMED")()
            if status in ["OFF", "SHUTDOWN_CONFIRMED"]:
                return True
            await asyncio.sleep(0.5)
        return False

    async def emergency_shutdown(self):
        """Trigger global emergency shutdown via gateway (Two-Phase Commit)."""
        logger.error("Initiating Two-Phase Commit Emergency Shutdown...")
        if self.iot_gateway:
            self.iot_gateway.emergency_shutdown(target="all")
            # Phase 2: Wait for physical hardware ACK
            confirmed = await self.confirm_hardware_state()
            if not confirmed:
                logger.critical("🚨 FATAL: Hardware failed to confirm shutdown! Activating secondary physical alarm!")
                if hasattr(self.iot_gateway, "trigger_secondary_alarm"):
                    self.iot_gateway.trigger_secondary_alarm()
            else:
                logger.info("Hardware shutdown confirmed (ACK_SHUTDOWN_CONFIRMED).")

class IoTSession:
    """Context manager for hardware safety lifecycle."""
    def __init__(self, orchestrator: Any):
        self.orchestrator = orchestrator

    @staticmethod
    async def _maybe_await(result: Any) -> None:
        """Await result only if it's a coroutine (gracefully handles MagicMock in tests)."""
        import asyncio
        if asyncio.iscoroutine(result):
            await result

    async def __aenter__(self):
        if hasattr(self.orchestrator, "reset"):
            self.orchestrator.reset()
        if hasattr(self.orchestrator, "start"):
            await self._maybe_await(self.orchestrator.start())
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            logger.error(f"IoT Session encountered error: {exc_val}. Executing emergency shutdown.")
            if hasattr(self.orchestrator, "emergency_shutdown"):
                await self._maybe_await(self.orchestrator.emergency_shutdown())
        # In a real system, we might also stop heartbeats or close connections here
