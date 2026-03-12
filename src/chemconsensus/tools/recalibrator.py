"""Real-time Bayesian Recalibrator for Chemical Synthesis Digital Twin.

This module provides a mechanism to dynamically adjust physical parameters 
(like heat transfer coefficient U) based on the divergence between 
simulated and actual sensor data.
"""

from __future__ import annotations
import logging
import json
from pathlib import Path

from chemconsensus import logging
import math
from chemconsensus import constants

logger = logging.getLogger(__name__)

class RealTimeRecalibrator:
    """Uses a Bayesian-lite approach to adjust the heat transfer coefficient (u_val)."""
    
    def __init__(self, u_baseline: float = constants.RECALIBRATOR_U_BASE, learning_rate: float = constants.RECALIBRATOR_LR, physics_config: dict | None = None):
        if physics_config is None:
            config_path = Path(__file__).resolve().parent.parent.parent / "data" / "physics_engine.json"
            if config_path.exists():
                with open(config_path, "r") as f:
                    physics_config = json.load(f)
            else:
                physics_config = {}
        
        self.physics_config = physics_config
        self.u_current = u_baseline
        self.learning_rate = learning_rate
        self.history = []

    def update(self, t_sim: float, t_actual: float, q_gen_w: float, mass_g: float, cp: float = constants.SPECIFIC_HEAT_WATER) -> float:
        """Update U based on temperature divergence."""
        r_thresh = self.physics_config.get("recalibrator_thresholds", {})
        q_min = r_thresh.get("q_gen_w_min", constants.RECALIBRATOR_Q_MIN)
        
        if abs(q_gen_w) < q_min:
            return self.u_current # No significant heat flux, calibration unreliable
            
        error = t_sim - t_actual
        adjustment = self.learning_rate * error
        
        old_u = self.u_current
        u_min = r_thresh.get("u_min", constants.RECALIBRATOR_Q_MIN)
        u_max = r_thresh.get("u_max", constants.RECALIBRATOR_U_MAX)
        
        self.u_current = max(u_min, min(u_max, self.u_current + adjustment))
        
        log_thresh = r_thresh.get("adjustment_log_threshold", constants.RECALIBRATOR_ADJ_LOG_THRESH)
        if abs(adjustment) > log_thresh:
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
        
        r_thresh = self.physics_config.get("recalibrator_thresholds", {})
        div_thresh = r_thresh.get("error_divergence_threshold", constants.RECALIBRATOR_DIV_THRESH)
        
        last_error = self.history[-1]["error"]
        if abs(last_error) > div_thresh:
            return "DIVERGENT (Possible Sensor Failure or Unknown Side Reaction)"
        return "STABLE"
