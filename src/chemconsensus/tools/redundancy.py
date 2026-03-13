"""Sensor Redundancy Manager — handles sensor health monitoring and failover."""

import logging
from typing import Any, Dict, Optional
from chemconsensus.models.schemas import SpatialZone, ZoneStatus
from chemconsensus.tools.physics_loader import physics_cfg

logger = logging.getLogger(__name__)

class SensorRedundancyManager:
    """Manages laboratory sensor health and orchestrates automatic failovers.
    
    This manager tracks the status of various sensors (cameras, IR, thermocouples)
    across laboratory zones and provides methods to 'hot-swap' data feeds when
    primary sensors are blinded or compromised.
    """

    def __init__(self, redundancy_config: dict[str, Any] | None = None):
        self.config = redundancy_config or physics_cfg.config.get("redundancy_settings", {})
        self.sensor_registry: Dict[SpatialZone, Dict[str, Any]] = {}
        # Simple health mapping for demo/simulation
        self.health_history: Dict[SpatialZone, list[ZoneStatus]] = {}

    def report_health(self, zone: SpatialZone, status: ZoneStatus):
        """Update the health status of a specific zone."""
        if zone not in self.health_history:
            self.health_history[zone] = []
        self.health_history[zone].append(status)
        logger.info(f"Zone {zone.value} health update: {status.value}")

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
            logger.warning(f"CRITICAL: Vision failure in zone {zone.value}. Initiating IR failover (SOP-02).")
            
            # Simulation logic: if it's the mock clip, we return the 'ir' version
            if current_path and "mock_clip" in current_path.lower():
                return current_path.replace("mock_clip", "mock_clip_ir")
            
            # Generic fallback naming convention
            if current_path and "visible" in current_path:
                return current_path.replace("visible", "ir")
                
        return current_path

    def get_sensor_integrity(self, zone: SpatialZone) -> float:
        """
        Returns the quantified reliability of the sensor stream [0.0 - 1.0].
        A failover to IR or secondary sensors results in a docked integrity score.
        """
        latest_status = self.health_history.get(zone, [ZoneStatus.OK])[-1]
        if latest_status == ZoneStatus.OK:
            return 1.0
        
        # Implementation of Sop-02 degradation rules
        elif latest_status == ZoneStatus.SMOKE:
            fact = self.config.get("smoke_factor")
            if fact is None: raise ValueError("Absolute Zero Violation: 'smoke_factor' missing.")
            return float(fact)
        elif latest_status == ZoneStatus.FIRE:
            fact = self.config.get("heat_factor")
            if fact is None: raise ValueError("Absolute Zero Violation: 'heat_factor' missing.")
            return float(fact)
        elif latest_status == ZoneStatus.COMPROMISED:
            fact = self.config.get("blockage_factor")
            if fact is None: raise ValueError("Absolute Zero Violation: 'blockage_factor' missing.")
            return float(fact)
        return 1.0 # Default

    def suggest_recovery_action(self, zone: SpatialZone) -> Optional[str]:
        """Suggests a physical recovery action based on SOP-02."""
        latest_status = self.health_history.get(zone, [ZoneStatus.OK])[-1]
        
        if latest_status == ZoneStatus.COMPROMISED:
            return "Manual cleaning of primary lens with IPA required."
        elif latest_status == ZoneStatus.SMOKE:
            return "Deploy external ventilator to clear smoke profile."
        
        return None
