"""Digital Twin for Laboratory State Simulation."""

import time
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Dict
from chemconsensus.models.schemas import SpatialZone, ZoneStatus

logger = logging.getLogger(__name__)

@dataclass
class LabState:
    """Historical and current sensor data for the laboratory.

    Attributes:
        timestamp (datetime): The UTC time of the reading.
        temperature_c (float): Current reactor temperature in Celsius.
        pressure_bar (float): Current vessel pressure in bar.
        stir_rate_rpm (float): Current magnetic stirrer speed.
        is_active (bool): Operational status (False during emergency shutdown).
        cooling_power_w (float): Active cooling capacity in Watts.
        thermal_mass_j_k (float): Calibrated thermal mass of the reactor system.
    """
    timestamp: datetime = field(default_factory=datetime.now)
    temperature_c: float = 25.0
    pressure_bar: float = 1.0
    stir_rate_rpm: float = 0.0
    is_active: bool = True
    cooling_power_w: float = 0.0
    thermal_mass_j_k: float = 2000.0 * 4.18 # Default 2kg water equivalent
    spatial_status: Dict[SpatialZone, ZoneStatus] = field(
        default_factory=lambda: {z: ZoneStatus.OK for z in SpatialZone}
    )

class DigitalTwin:
    """Simulates physical state changes in the lab as reactions proceed.

    Maintains a high-fidelity state history and calculates thermodynamic
    trajectories based on reaction kinetics and thermal mass. Used back
    autonomous agents for safety auditing against physical constraints.
    """
    
    def __init__(self, config: Any | None = None):
        """Initialize the DigitalTwin with baseline conditions and physical constants."""
        self.config = config
        self.u_val = 5.0 # Global heat transfer coefficient (W/K)
        self.reset()
        self._lock = asyncio.Lock()

    def reset(self):
        """Reset the laboratory state and history to baseline conditions.
        
        This must be called at the start of every consensus round to ensure
        simulation isolation and prevent cross-contamination of states.
        """
        self.current_state = LabState()
        self.history: list[LabState] = [self.current_state]

    def get_full_history(self) -> list[dict]:
        """Return the complete simulation history as a list of dictionaries.
        
        Returns:
            list[dict]: A dump of all recorded LabState telemetry points.
        """
        return [vars(s) for s in self.history]

    async def calibrate(self, actual_temp: float, dt_seconds: float = 60.0):
        """Perform adaptive online calibration of physical constants.
        
        Adjusts the Heat Transfer Coefficient (U_VAL) based on the discrepancy
        between predicted and actual reactor temperature. This effectively
        closes the 'simulation-to-reality' gap via proportional feedback.

        Includes Sensor Sanity Checks to prevent calibration to faulty telemetry.
        
        Args:
            actual_temp (float): The actual temperature reading from the real-world sensor.
            dt_seconds (float): Observation window. Default: 60s.
        """
        # Sensor Sanity Check: Detect impossible values or jumps
        max_t = self.config.sensor_max_temp if self.config else 500.0
        min_t = self.config.sensor_min_temp if self.config else -50.0
        max_jump = self.config.sensor_max_jump if self.config else 50.0

        if actual_temp < min_t or actual_temp > max_t:
            logger.warning(f"Digital Twin: Calibration SKIPPED. Sensor value {actual_temp}C is physically impossible.")
            return

        async with self._lock:
            predicted_temp = self.current_state.temperature_c
            discrepancy = actual_temp - predicted_temp
            
            # Rate of change check: > 50C/min is likely a sensor glitch or catastrophic failure
            if abs(discrepancy) > max_jump:
                 logger.warning(f"Digital Twin: Calibration SKIPPED. Discrepancy {discrepancy}C exceeds safety rate-of-change limits.")
                 return

            # Learning rate for U_VAL adjustment
            ETA = 0.05 
            
            # If the reactor is hotter than predicted, we likely overestimated cooling
            # or underestimated heat transfer from ambient (if T_amb > T_curr).
            # We adjust U_VAL as a proxy for all modeled/unmodeled heat loss.
            # Simplified delta: shift U_VAL proportionally to discrepancy
            drift = abs(discrepancy) * ETA
            
            if discrepancy > 0: # Underpredicted heat
                self.u_val = max(0.1, self.u_val - drift)
            else: # Overpredicted heat
                self.u_val = min(50.0, self.u_val + drift)
                
            logger.info(f"Digital Twin Calibrated: Discrepancy={discrepancy:.2f}K, New U_VAL={self.u_val:.2f}")

    async def update_simulation(self, q_gen_w: float, cooling_w: float, duration_s: float):
        """Simulate temperature change over a period of time.
        
        Models heat generation, active cooling, and passive heat exchange
        with the laboratory environment (Newton's Law of Cooling).
        
        Args:
            q_gen_w: Heat generation power from the reaction (Watts).
            cooling_w: Active cooling power applied to the vessel (Watts).
            duration_s: Simulation time step in seconds.
        """
        async with self._lock:
            # Physical Constants
            AMBIENT_TEMP = 25.0
            
            thermal_mass = self.current_state.thermal_mass_j_k
            
            # 1. Internal Heat Sources/Sinks
            net_q_internal = q_gen_w - cooling_w
            
            # 2. Environmental Heat Exchange (Passive cooling/warming to 25C)
            # Q_env = U * (T_ambient - T_current)
            q_env = self.u_val * (AMBIENT_TEMP - self.current_state.temperature_c)
            
            # Total energy change
            total_net_q = net_q_internal + q_env
            
            delta_t = (total_net_q * duration_s) / thermal_mass
            
            new_temp = self.current_state.temperature_c + delta_t
            
            # Physical Clamps: prevent numerical divergence and 'cryogenic' bugs
            # Floor at -50C (unrealistic for lab but prevents catastrophic underflow)
            TEMP_FLOOR = -50.0 
            if new_temp < TEMP_FLOOR:
                new_temp = TEMP_FLOOR
            
            # Ensure we don't drop below active cooling limit or ambient if no excessive cooling
            if cooling_w == 0 and q_gen_w == 0:
                # If no active forces, exponentially decay towards ambient
                if abs(new_temp - AMBIENT_TEMP) < 0.1:
                    new_temp = AMBIENT_TEMP

            # Pressure proxy: simple ideal gas approximation for closed systems
            # Handle T=0K edge case
            t_curr_k = max(self.current_state.temperature_c + 273.15, 1.0)
            t_new_k = max(new_temp + 273.15, 1.0)
            new_pressure = self.current_state.pressure_bar * (t_new_k / t_curr_k)
            
            # ── Phase 10: Cascading Hazard Simulation ──
            # If temp exceeds critical thresholds, it might impact zones
            new_spatial_status = {k: v for k, v in self.current_state.spatial_status.items()}
            
            # Simple heat-based cascade: 
            # If reactor temp > 120C, the FUME_HOOD enters FIRE state
            if new_temp > 120.0:
                new_spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.FIRE
            elif new_temp > 80.0 and new_spatial_status[SpatialZone.FUME_HOOD] == ZoneStatus.OK:
                # Smoke at 80C+
                new_spatial_status[SpatialZone.FUME_HOOD] = ZoneStatus.SMOKE

            # Propagation logic: 
            # If FUME_HOOD is on FIRE, BENCH eventually becomes COMPROMISED
            if new_spatial_status[SpatialZone.FUME_HOOD] == ZoneStatus.FIRE:
                new_spatial_status[SpatialZone.BENCH] = ZoneStatus.COMPROMISED

            self.current_state = LabState(
                timestamp=datetime.now(),
                temperature_c=round(new_temp, 2),
                pressure_bar=round(new_pressure, 2),
                stir_rate_rpm=self.current_state.stir_rate_rpm,
                is_active=new_temp < 500.0 and new_temp > TEMP_FLOOR, # Shutdown at 500C
                spatial_status=new_spatial_status
            )
            self.history.append(self.current_state)
            logger.info(f"Digital Twin Updated: {new_temp:.1f} °C, {new_pressure:.2f} bar, Spatial: {new_spatial_status}")

    def get_latest_telemetry(self) -> dict:
        """Return the latest sensor readings for agent consumption.
        
        Returns:
            A dictionary containing 'temp', 'pressure', and 'status'.
        """
        return {
            "temp": self.current_state.temperature_c,
            "pressure": self.current_state.pressure_bar,
            "status": "RUNNING" if self.current_state.is_active else "EMERGENCY_SHUTDOWN",
            "spatial_status": self.current_state.spatial_status
        }
