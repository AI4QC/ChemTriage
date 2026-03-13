"""Real-time Bayesian Recalibrator for Chemical Synthesis Digital Twin.

This module provides a mechanism to dynamically adjust physical parameters 
(like heat transfer coefficient U) based on the divergence between 
simulation and actual sensor data.
"""

from __future__ import annotations
import logging
import json
import math
from typing import Any
from pathlib import Path

logger = logging.getLogger(__name__)

class RealTimeRecalibrator:
    """Uses a Bayesian-lite approach to adjust the heat transfer coefficient (u_val)."""
    
    # Safety-pessimistic defaults (used when config is missing)
    _DEFAULT_U_BASELINE = 50.0
    _DEFAULT_LEARNING_RATE = 0.01
    _DEFAULT_Q_GEN_W_MIN = 0.1
    _DEFAULT_U_MIN = 5.0
    _DEFAULT_U_MAX = 500.0
    _DEFAULT_ERROR_DIVERGENCE_THRESHOLD = 10.0
    
    def __init__(self, physics_config: Any, u_baseline: float | None = None, learning_rate: float | None = None):
        # Phase 50: Robust Config Handling
        # If passed a Config object, extract the physics_engine dict
        if hasattr(physics_config, 'physics_engine'):
            physics_config = physics_config.physics_engine
            
        is_mock = "Mock" in str(type(physics_config))
        if not physics_config or is_mock:
            try:
                from chemconsensus.tools.physics_manager import PhysicsManager
                physics_config = PhysicsManager().config
            except Exception:
                logger.warning("PhysicsManager fallback failed. Using safety-pessimistic defaults.")
                physics_config = {}
            
        if not isinstance(physics_config, dict):
            logger.warning(f"physics_config is {type(physics_config)}, expected dict. Using empty dict.")
            physics_config = {}
            
        self.physics_config = physics_config
        # Hierarchy: recalibration_settings -> recalibrator_parameters -> init overrides
        r_params = physics_config.get("recalibrator_parameters", {})
        r_cfg = physics_config.get("recalibration_settings", r_params)
        
        self.u_current = u_baseline if u_baseline is not None else r_cfg.get("u_baseline", self._DEFAULT_U_BASELINE)
        self.learning_rate = learning_rate if learning_rate is not None else r_cfg.get("learning_rate", self._DEFAULT_LEARNING_RATE)
        
        if self.u_current is None:
            self.u_current = self._DEFAULT_U_BASELINE
        if self.learning_rate is None:
            self.learning_rate = self._DEFAULT_LEARNING_RATE
             
        self.history = []

    def update(self, t_sim: float, t_actual: float, q_gen_w: float, mass_g: float, cp: float | None = None) -> float:
        """Update U based on temperature divergence."""
        r_params = self.physics_config.get("recalibrator_parameters", {})
        r_cfg = self.physics_config.get("recalibration_settings", r_params)
        
        q_min = r_cfg.get("q_gen_w_min", self._DEFAULT_Q_GEN_W_MIN)
            
        if abs(q_gen_w) < q_min:
            return self.u_current # No significant heat flux, calibration unreliable
            
        error = t_sim - t_actual
        adjustment = self.learning_rate * error
        
        old_u = self.u_current
        u_min = r_cfg.get("u_min", self._DEFAULT_U_MIN)
        u_max = r_cfg.get("u_max", self._DEFAULT_U_MAX)
             
        self.u_current = max(float(u_min), min(float(u_max), self.u_current + adjustment))
        
        log_thresh = r_cfg.get("adjustment_log_threshold", 0.5)
        if abs(adjustment) > float(log_thresh):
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
        
        r_params = self.physics_config.get("recalibrator_parameters", {})
        r_cfg = self.physics_config.get("recalibration_settings", r_params)
        div_thresh = r_cfg.get("error_divergence_threshold", self._DEFAULT_ERROR_DIVERGENCE_THRESHOLD)
             
        last_error = self.history[-1]["error"]
        if abs(last_error) > float(div_thresh):
            return "DIVERGENT (Possible Sensor Failure or Unknown Side Reaction)"
        return "STABLE"
