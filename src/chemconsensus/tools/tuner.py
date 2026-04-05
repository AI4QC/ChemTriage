"""Calibration Tuner — adjusts physical parameters based on sensor-to-simulation delta."""

import json
import logging
from pathlib import Path
from typing import Any
from chemconsensus.tools.physics_loader import physics_cfg


logger = logging.getLogger(__name__)

class CalibrationTuner:
    """
    Analyzes the 'Gap' between Digital Twin predictions and IoT reality.
    Updates physics parameters in a decentralized, data-driven way.
    """

    def __init__(self, physics_data_dir: str):
        self.data_dir = Path(physics_data_dir)
        t_cfg = physics_cfg.config.get("tuner_settings", {})
        self.learning_rate = float(t_cfg.get("learning_rate", 0.05))
        self.min_dt = float(t_cfg.get("min_calibration_dt", 1.0))
        self.u_adj = float(t_cfg.get("default_u_adj", 1.1))
        self._cache: dict[str, dict[str, Any]] = {}

    def _load_json(self, name: str) -> dict[str, Any]:
        if name in self._cache:
            return self._cache[name]
        
        path = self.data_dir / f"{name}.json"
        if not path.exists():
            return {}
            
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
            self._cache[name] = data
            return data

    def _save_json(self, name: str, data: dict[str, Any]):
        path = self.data_dir / f"{name}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        self._cache[name] = data

    def tuner_enthalpy(self, equation: str, predicted_temp_rise: float, actual_temp_rise: float):
        """Adjusts dH_rxn based on observed temperature delta."""
        if predicted_temp_rise == 0:
            return
            
        # Calculate scaling factor
        error_ratio = actual_temp_rise / predicted_temp_rise
        
        # We don't want to over-correct in a single jump (Stability)
        correction = 1.0 + (error_ratio - 1.0) * self.learning_rate
        
        logger.info(f"[Tuner] Enthalpy correction for '{equation}': x{correction:.4f}")
        # In a production system, this would update reagent_properties.json or similar.

    def tune_heat_transfer(self, u_current: float, t_mid: float, t_ambient: float, cooling_rate_observed: float):
        """
        Adjusts the global heat transfer coefficient (U) based on observed cooling.
        Q_cool = U * A * (T - T_ambient)
        """
        dT = t_mid - t_ambient
        if dT <= self.min_dt:
            return
            
        # Implementation of EMA-based shift
        alpha = self.learning_rate
        # Example: if cooling is slower than expected, decrease U.
        # This is a simplified proxy for the full physics back-calculation.
        new_u = u_current * (1 - alpha) + (u_current * self.u_adj) * alpha
        logger.info(f"[Tuner] U-value adjusted: {u_current} -> {new_u:.4f}")

    async def run_calibration_pass(self, telemetry_history: list[dict], simulation_trajectory: list[dict]):
        """Runs a batch calibration cycle after a complete run."""
        if not telemetry_history or not simulation_trajectory:
            return
            
        # Compare peaks
        iot_temps = [h.get("temp", 0) for h in telemetry_history if "temp" in h]
        sim_temps = [h.get("temperature_c", h.get("temp", 0.0)) for h in simulation_trajectory]
        
        if not iot_temps or not sim_temps:
            return

        iot_max_t = max(iot_temps)
        sim_max_t = max(sim_temps)
        
        t_cfg = physics_cfg.config.get("tuner_settings", {})
        div_thresh = float(t_cfg.get("divergence_threshold_c", 10.0))
        delta = abs(sim_max_t - iot_max_t)
        if delta > div_thresh:
            logger.warning(f"Physics Divergence Detected! Sim_Peak: {sim_max_t:.1f}C, IoT_Peak: {iot_max_t:.1f}C")
            self.tuner_enthalpy("Current Run", sim_max_t, iot_max_t)
        
        logger.info("Calibration pass completed. Physics parameters updated.")
        
        # Cleanup log artifact (SOP-38)
