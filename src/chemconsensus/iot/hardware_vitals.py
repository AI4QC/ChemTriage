"""Hardware Vitals — Physics-aware sensor cross-validation and drift detection."""

import logging
import time
from typing import Any, Dict, List
import numpy as np
from chemconsensus.models.schemas import ActionDirective, ActionTag, Telemetry
from chemconsensus.tools.physics_loader import PhysicsConfigLoader

logger = logging.getLogger(__name__)

class HardwareVitals:
    """
    Phase 4: Hardware Health Sentinel.
    Protects against sensor failure by verifying physical consistency.
    """
    
    def __init__(self, physics_config: Dict[str, Any] | None = None):
        self.physics_config = physics_config or PhysicsConfigLoader().get_all_config()
        self.history: List[Telemetry] = []
        # Calibration from physics config
        v_cfg = self.physics_config.get("vitals_settings", {})
        env = self.physics_config.get("environment_physics", {})
        
        self.max_history = int(v_cfg.get("max_history", 50))
        self.drift_threshold_c = float(v_cfg.get("sensor_drift_threshold_c", env.get("sensor_drift_threshold_c", 2.0)))
        self.energy_balance_tolerance = float(v_cfg.get("energy_balance_tolerance_w", 50.0))
        self.mass_balance_tolerance = float(v_cfg.get("mass_balance_tolerance_g", 10.0))
        self.cp_water_ref = float(v_cfg.get("cp_water_ref", 4184.0))
        self.cooling_paradox_thresh = float(v_cfg.get("cooling_paradox_dt_dt", -0.1))
        self.heating_paradox_thresh = float(v_cfg.get("heating_paradox_dt_dt", 0.5))
        self.static_drift_std = float(v_cfg.get("static_drift_std_thresh", 0.001))

    def update(self, telemetry: Telemetry):
        """Append latest telemetry and maintain history."""
        self.history.append(telemetry)
        if len(self.history) > self.max_history:
            self.history.pop(0)

    def validate_physics(self) -> List[ActionDirective]:
        """
        Perform cross-validation of mass and energy balances.
        Returns a list of ActionDirectives (e.g., ABORT if inconsistency is high).
        """
        if len(self.history) < 2:
            return []
            
        actions = []
        
        # 1. Thermal Consistency (Energy Balance)
        thermal_issue = self._check_thermal_consistency()
        if thermal_issue:
            actions.append(ActionDirective(
                tag=ActionTag.ABORT,
                target="all",
                reasoning=f"HARDWARE VITALS: {thermal_issue}"
            ))
            
        # 2. Mass Balance Consistency
        mass_issue = self._check_mass_consistency()
        if mass_issue:
            actions.append(ActionDirective(
                tag=ActionTag.ABORT,
                target="all",
                reasoning=f"HARDWARE VITALS: {mass_issue}"
            ))
            
        return actions

    def _check_thermal_consistency(self) -> str | None:
        """
        Verify: Q_heater + Q_rxn - Q_cooling = m * Cp * dT/dt
        If the discrepancy is too large, it implies sensor failure or heater malfunction.
        """
        curr = self.history[-1]
        prev = self.history[-2]
        dt = max(1.0, curr.timestamp - prev.timestamp)
        if dt <= 0: return None
        
        # Get physical parameters
        m = curr.total_mass_g or 100.0 # Fallback
        cp = 4184.0 # Water equivalent
        
        # Actual temp derivative
        dT_dt_actual = (curr.temperature_c - prev.temperature_c) / dt
        q_acc_actual = m * cp * dT_dt_actual
        
        # Components of energy balance (simplified)
        q_heater = curr.heater_power_w or 0.0
        q_cooling = curr.cooling_power_w or 0.0
        # q_rxn is harder to get in real-time without the simulator's last state,
        # but for baseline "idle" consistency (no reaction), we check q_acc vs (q_heater - q_cooling)
        
        q_net_predicted = q_heater - q_cooling
        discrepancy = abs(q_acc_actual - q_net_predicted)
        
        # If discrepancy is huge (e.g. heater on but temp falling), flag it
        if discrepancy > self.energy_balance_tolerance:
            # Check for "Paradoxical Cooling"
            if q_heater > 50 and dT_dt_actual < self.cooling_paradox_thresh:
                return f"Paradoxical Cooling detected: Heater is on ({q_heater}W) but temperature is falling ({dT_dt_actual:.2f} C/s)."
            
            # Check for "Thermal Lag Breach"
            if q_cooling > 100 and dT_dt_actual > self.heating_paradox_thresh:
                return f"Thermal Lag Breach: Maximum cooling active but temperature rising rapidly ({dT_dt_actual:.2f} C/s)."

        return None

    def _check_mass_consistency(self) -> str | None:
        """Verify mass balance: m_new = m_old + (flow_in - flow_out) * dt"""
        curr = self.history[-1]
        prev = self.history[-2]
        dt = max(1.0, curr.timestamp - prev.timestamp)
        if dt <= 0: return None
        
        flow_in = curr.inlet_flow_ml_min or 0.0
        flow_out = curr.outlet_flow_ml_min or 0.0
        
        dm_predicted = (flow_in - flow_out) / 60.0 * dt # ML to G approx
        m_actual_delta = (curr.total_mass_g or 0.0) - (prev.total_mass_g or 0.0)
        
        error = abs(m_actual_delta - dm_predicted)
        if error > self.mass_balance_tolerance:
            return f"Mass Balance Discrepancy: Predicted Δm={dm_predicted:.2f}g, Actual Δm={m_actual_delta:.2f}g (Error: {error:.2f}g)."
            
        return None

    def detect_sensor_drift(self) -> Dict[str, float]:
        """Detect slow drifts by comparing telemetry with a Kalman-like internal model (simplified)."""
        if len(self.history) < 20:
            return {}
            
        # Extract temperature values safely
        temps = [float(getattr(t, "temperature_c", 0.0)) for t in self.history[-20:]]
        
        # Check for non-physical oscillations or static drift
        if not temps:
            return {}
            
        std = float(np.std(temps))
        if std < 0.001 and any(float(getattr(t, "heater_power_w", 0.0)) > 0 for t in self.history[-20:]):
            return {"temperature_c": 1.0} # Frozen sensor probability
            
        return {}
