"""IoT and Hardware Orchestration for ChemConsensus.

Coordinates between Digital Twin simulations, physical IoT sensors, 
and the hardware Sentinel to ensure safety alignment between code and lab.
"""

from __future__ import annotations

import logging
from typing import Any
from chemconsensus import constants
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
from chemconsensus.iot.digital_twin import DigitalTwin
from chemconsensus.iot.sentinel import Sentinel
from chemconsensus.models.schemas import ActionDirective, ActionTag, SentinelStatus, SpatialZone, ZoneStatus

logger = logging.getLogger(__name__)

class IoTOrchestrator:
    """Manages the lifecycle of hardware safety components."""

    def __init__(self, config: Any, iot_gateway: Any | None = None):
        self.config = config
        self.iot_gateway = iot_gateway
        self.kill_switch_hub = IoTKillSwitchHub(iot_gateway)
        self.digital_twin = DigitalTwin(config)
        self.sentinel = Sentinel(self.digital_twin, self.kill_switch_hub)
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
        self.digital_twin.flash_point_c = getattr(self.config, "flash_point_c", constants.FLASH_POINT_DEFAULT)
        # In practice, these would come from CalibrationAgent as seen in original protocol
        
        for t_step in trajectory:
            await self.digital_twin.update_simulation(
                q_gen_w=t_step.get("q_gen_W", constants.DEFAULT_ENERGY_W),
                cooling_w=getattr(self.config, "default_cooling_w", constants.RECALIBRATOR_Q_MIN),
                duration_s=t_step.get("simulation_dt", constants.DEFAULT_SIMULATION_DT)
            )
        
        latest = self.digital_twin.get_latest_telemetry()
        # Calibrate against real environment sensors if available
        await self.digital_twin.calibrate(
            actual_temp=environment.temperature_celsius,
            dt_seconds=constants.DEFAULT_SIMULATION_DT
        )
        
        # Update environment context with latest simulated/sensed values
        environment.spatial_status = latest.get("spatial_status", environment.spatial_status)
        environment.temperature_celsius = latest["temp"]
        environment.pressure_bar = latest["pressure"]
        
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

    def emergency_shutdown(self):
        """Trigger global emergency shutdown via gateway."""
        if self.iot_gateway:
            self.iot_gateway.emergency_shutdown(location_id="all")
