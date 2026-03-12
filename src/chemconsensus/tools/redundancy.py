"""Sensor Redundancy Manager — handles sensor health monitoring and failover."""

import logging
from typing import Any, Dict, Optional
from chemconsensus import constants
from chemconsensus.models.schemas import SpatialZone, ZoneStatus

logger = logging.getLogger(__name__)

class SensorRedundancyManager:
    """Manages laboratory sensor health and orchestrates automatic failovers.
    
    This manager tracks the status of various sensors (cameras, IR, thermocouples)
    across laboratory zones and provides methods to 'hot-swap' data feeds when
    primary sensors are blinded or compromised.
    """

    def __init__(self):
        self.sensor_registry: Dict[SpatialZone, Dict[str, Any]] = {}
        # Simple health mapping for demo/simulation
        self.health_history: Dict[SpatialZone, list[ZoneStatus]] = {}

    def report_health(self, zone: SpatialZone, status: ZoneStatus):
        """Update the health status of a specific zone."""
        if zone not in self.health_history:
            self.health_history[zone] = []
        self.health_history[zone].append(status)
        logger.info(constants.RED_HEALTH_LOG.format(zone=zone.value, status=status.value))

    def get_failover_video(self, zone: SpatialZone, current_path: Optional[str]) -> Optional[str]:
        """
        Calculates a fallback video path based on the zone status and SOP-02.
        
        If primary vision is blinded, this initiates a failover to IR-spectrum
        or secondary cameras.
        """
        # Logic for SOP-02: Sensor Blindness fallback
        history = self.health_history.get(zone, [])
        if not history:
            return current_path
            
        latest_status = history[-1]
        if latest_status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
            logger.warning(constants.RED_FAILOVER_LOG.format(zone=zone.value))
            
            # Simulation logic: if it's the mock clip, we return the 'ir' version
            if current_path and constants.REDUNDANCY_FILENAME_MASK in current_path.lower():
                return current_path.replace(constants.REDUNDANCY_FILENAME_MASK, constants.REDUNDANCY_FILENAME_IR)
            
            # Generic fallback naming convention
            if current_path and constants.REDUNDANCY_FILENAME_VISIBLE in current_path:
                return current_path.replace(constants.REDUNDANCY_FILENAME_VISIBLE, constants.REDUNDANCY_FILENAME_IR_SUFFIX)
                
        return current_path

    def get_sensor_integrity(self, zone: SpatialZone) -> float:
        """
        Returns the quantified reliability of the sensor stream [0.0 - 1.0].
        A failover to IR or secondary sensors results in a docked integrity score.
        """
        latest_status = self.health_history.get(zone, [ZoneStatus.OK])[-1]
        if latest_status == ZoneStatus.OK:
            return constants.MAX_AGREEMENT
        
        # Implementation of Sop-02 degradation rules
        # ... (other logic)
        elif latest_status == ZoneStatus.SMOKE:
            return constants.REDUNDANCY_SMOKE_FACTOR  # IR through smoke has artifacts
        elif latest_status == ZoneStatus.FIRE:
            return constants.REDUNDANCY_HEAT_FACTOR  # Heat turbulence distorts IR
        elif latest_status == ZoneStatus.COMPROMISED:
            return constants.REDUNDANCY_BLOCKAGE_FACTOR  # Partial blockage
        return constants.MAX_AGREEMENT # Default

    def suggest_recovery_action(self, zone: SpatialZone) -> Optional[str]:
        """Suggests a physical recovery action based on SOP-02."""
        latest_status = self.health_history.get(zone, [ZoneStatus.OK])[-1]
        
        if latest_status == ZoneStatus.COMPROMISED:
            return constants.REDUNDANCY_IPA_CLEANING_MSG
        elif latest_status == ZoneStatus.SMOKE:
            return constants.REDUNDANCY_ROBOT_MSG
        
        return None
