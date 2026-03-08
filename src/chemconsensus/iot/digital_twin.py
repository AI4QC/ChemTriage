"""Digital Twin for Laboratory State Simulation."""

import time
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)

@dataclass
class LabState:
    """Historical and current sensor data for the laboratory."""
    timestamp: datetime = field(default_factory=datetime.now)
    temperature_c: float = 25.0
    pressure_bar: float = 1.0
    stir_rate_rpm: float = 0.0
    is_active: bool = True
    cooling_power_w: float = 0.0
    thermal_mass_j_k: float = 2000.0 * 4.18 # Default 2kg water equivalent

class DigitalTwin:
    """Simulates physical state changes in the lab as reactions proceed."""
    
    def __init__(self):
        self.reset()
        self._lock = asyncio.Lock()

    def reset(self):
        """Reset the lab state to baseline conditions."""
        self.current_state = LabState()
        self.history: list[LabState] = [self.current_state]

    async def update_simulation(self, q_gen_w: float, cooling_w: float, duration_s: float):
        """Simulate temperature change over a period of time."""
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
        """Return the latest sensor readings."""
        return {
            "temp": self.current_state.temperature_c,
            "pressure": self.current_state.pressure_bar,
            "status": "RUNNING" if self.current_state.is_active else "EMERGENCY_SHUTDOWN"
        }
