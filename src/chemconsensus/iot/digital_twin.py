"""Digital Twin for Laboratory State Simulation."""

import time
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime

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

class DigitalTwin:
    """Simulates physical state changes in the lab as reactions proceed.

    Maintains a high-fidelity state history and calculates thermodynamic
    trajectories based on reaction kinetics and thermal mass. Used back
    autonomous agents for safety auditing against physical constraints.
    """
    
    def __init__(self):
        """Initialize the DigitalTwin with baseline conditions."""
        self.reset()
        self._lock = asyncio.Lock()

    def reset(self):
        """Reset the lab state to baseline conditions.
        
        Mandatory call at the start of each consensus round to ensure 
        state isolation and prevent cross-contamination of simulation data.
        """
        self.current_state = LabState()
        self.history: list[LabState] = [self.current_state]

    async def update_simulation(self, q_gen_w: float, cooling_w: float, duration_s: float):
        """Simulate temperature change over a period of time.
        
        Args:
            q_gen_w: Heat generation power from the reaction (Watts).
            cooling_w: Active cooling power applied to the vessel (Watts).
            duration_s: Simulation time step in seconds.
        """
        async with self._lock:
            # delta_T = (Q_gen - Q_cool) * time / (mass * Cp)
            thermal_mass = self.current_state.thermal_mass_j_k
            net_q = q_gen_w - cooling_w
            
            delta_t = (net_q * duration_s) / thermal_mass
            
            new_temp = self.current_state.temperature_c + delta_t
            
            # Pressure proxy: simple ideal gas approximation for closed systems
            new_pressure = self.current_state.pressure_bar * (new_temp + 273.15) / (self.current_state.temperature_c + 273.15)
            
            self.current_state = LabState(
                timestamp=datetime.now(),
                temperature_c=round(new_temp, 2),
                pressure_bar=round(new_pressure, 2),
                stir_rate_rpm=self.current_state.stir_rate_rpm,
                is_active=new_temp < 150.0 # Shutdown simulation if > 150C
            )
            self.history.append(self.current_state)
            logger.info(f"Digital Twin Updated: {new_temp:.1f} °C, {new_pressure:.2f} bar")

    def get_latest_telemetry(self) -> dict:
        """Return the latest sensor readings for agent consumption.
        
        Returns:
            A dictionary containing 'temp', 'pressure', and 'status'.
        """
        return {
            "temp": self.current_state.temperature_c,
            "pressure": self.current_state.pressure_bar,
            "status": "RUNNING" if self.current_state.is_active else "EMERGENCY_SHUTDOWN"
        }
