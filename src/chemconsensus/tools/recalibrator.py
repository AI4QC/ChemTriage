"""Real-time Bayesian Recalibrator for Chemical Synthesis Digital Twin.

This module provides a mechanism to dynamically adjust physical parameters 
(like heat transfer coefficient U) based on the divergence between 
simulated and actual sensor data.
"""

from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

class RealTimeRecalibrator:
    """Uses a Bayesian-lite approach to adjust the heat transfer coefficient (u_val)."""
    
    def __init__(self, u_baseline: float = 5.0, learning_rate: float = 0.1):
        self.u_current = u_baseline
        self.learning_rate = learning_rate
        self.history = []

    def update(self, t_sim: float, t_actual: float, q_gen_w: float, mass_g: float, cp: float = 4.18) -> float:
        """Update U based on temperature divergence.
        
        Logic: 
        If T_sim > T_actual, it means the system is cooling faster than predicted -> Increase U.
        If T_sim < T_actual, it means the system is cooling slower than predicted -> Decrease U.
        
        Simplified update rule: Delta U = alpha * (T_sim - T_actual) / (Normalizing Factor)
        """
        if abs(q_gen_w) < 0.1:
            return self.u_current # No heat flux, hard to calibrate U reliably
            
        error = t_sim - t_actual
        # Normalize by temperature gradient and mass to keep learning stable
        # U is in Watts/(m^2 K) or similar proxy units here
        adjustment = self.learning_rate * error
        
        old_u = self.u_current
        self.u_current = max(0.1, min(100.0, self.u_current + adjustment))
        
        if abs(adjustment) > 0.01:
            logger.info(f"Bayesian Recalibration: U_val adjusted from {old_u:.2f} to {self.u_current:.2f} (Error: {error:.2f}°C)")
            
        self.history.append({
            "t_sim": t_sim,
            "t_actual": t_actual,
            "error": error,
            "u_val": self.u_current
        })
        
        return self.u_current

    def get_status(self) -> str:
        if not self.history:
            return "IDLE"
        last_error = self.history[-1]["error"]
        if abs(last_error) > 10.0:
            return "DIVERGENT (Possible Sensor Failure or Unknown Side Reaction)"
        return "STABLE"
