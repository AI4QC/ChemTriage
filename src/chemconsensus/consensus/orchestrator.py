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
        self._active_interventions: list[ActionDirective] = constants.EMPTY_LIST_INIT

    async def start(self):
        """Boot up the hardware monitoring sentinel."""
        await self.sentinel.start()

    def reset(self):
        """Reset digital twin state for a new plan."""
        self.digital_twin.reset()
        self._active_interventions = constants.EMPTY_LIST_INIT

    async def sync_state(self, environment: Any, trajectory: list[dict[str, Any]]):
        """Synchronize simulation trajectory with the digital twin and environment."""
        self.digital_twin.flash_point_c = getattr(self.config, "flash_point_c", constants.FLASH_POINT_DEFAULT)
        # In practice, these would come from CalibrationAgent as seen in original protocol
        
        for t_step in trajectory:
            await self.digital_twin.update_simulation(
                q_gen_w=t_step.get(constants.TELEMETRY_KEY_QGEN, constants.DEFAULT_ENERGY_W),
                cooling_w=getattr(self.config, "default_cooling_w", constants.RECALIBRATOR_Q_MIN),
                duration_s=t_step.get(constants.TELEMETRY_KEY_SIM_DT, constants.DEFAULT_SIMULATION_DT)
            )
        
        latest = self.digital_twin.get_latest_telemetry()
        # Calibrate against real environment sensors if available
        await self.digital_twin.calibrate(
            actual_temp=environment.temperature_celsius,
            dt_seconds=constants.DEFAULT_SIMULATION_DT
        )
        
        # Update environment context with latest simulated/sensed values
        environment.spatial_status = latest.get(constants.TELEMETRY_KEY_SPATIAL, environment.spatial_status)
        environment.temperature_celsius = latest[constants.TELEMETRY_KEY_TEMP]
        environment.pressure_bar = latest[constants.TELEMETRY_KEY_PRESSURE]
        
        # Phase 4: Hardware Health Sentinel Cross-Validation
        telemetry_obj = Telemetry(
            temperature_c=latest[constants.TELEMETRY_KEY_TEMP],
            pressure_bar=latest[constants.TELEMETRY_KEY_PRESSURE],
            status=latest[constants.TELEMETRY_KEY_STATUS],
            sensor_entropy=latest.get(constants.TELEMETRY_KEY_ENTROPY, constants.ZERO_FLOAT),
            spatial_status=latest.get(constants.TELEMETRY_KEY_SPATIAL, constants.EMPTY_DICT_INIT),
            # In a real system, these would come from the IoT Gateway
            total_mass_g=latest.get(constants.TELEMETRY_KEY_MASS),
            heater_power_w=latest.get(constants.TELEMETRY_KEY_HEATER),
            cooling_power_w=latest.get(constants.TELEMETRY_KEY_COOLER)
        )
        self.vitals.update(telemetry_obj)
        vitals_actions = self.vitals.validate_physics()
        if vitals_actions:
            logger.warning(f"🚨 HARDWARE VITALS ALERT: {vitals_actions[constants.INDEX_ZERO].reasoning}")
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

    def emergency_shutdown(self):
        """Trigger global emergency shutdown via gateway."""
        if self.iot_gateway:
            self.iot_gateway.emergency_shutdown(location_id=constants.LOCATION_ALL)
