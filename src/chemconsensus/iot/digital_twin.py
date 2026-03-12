"""Digital Twin for Laboratory State Simulation."""

import time
import asyncio
import logging
import random
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Dict
from chemconsensus import constants
from chemconsensus.models.schemas import SpatialZone, ZoneStatus, ActionDirective, ActionTag

logger = logging.getLogger(__name__)

@dataclass
class LabState:
    """Historical and current sensor data for the laboratory."""
    timestamp: datetime = field(default_factory=datetime.now)
    temperature_c: float = constants.DEFAULT_ROOM_TEMP_C
    pressure_bar: float = constants.STANDARD_PRESSURE_BAR
    stir_rate_rpm: float = 0.0
    is_active: bool = constants.LITERAL_TRUE
    cooling_power_w: float = 0.0
    thermal_mass_j_k: float = constants.DEFAULT_THERMAL_MASS_J_K
    energy_residue_w: float = 0.0
    viscosity_pa_s: float = constants.DEFAULT_VISCOSITY_PA_S
    reactor_volume_ml: float = constants.DEFAULT_VESSEL_VOLUME_ML
    concentration_m: float = 0.0 
    sensor_variance: float = constants.DEFAULT_SENSOR_DRIFT_INIT
    spatial_status: Dict[SpatialZone, ZoneStatus] = field(
        default_factory=lambda: {z: ZoneStatus.OK for z in SpatialZone}
    )

class DigitalTwin:
    """Simulates physical state changes in the lab as reactions proceed."""
    
    def __init__(self, config: Any | None = None):
        """Initialize the DigitalTwin with baseline conditions."""
        self.config = config
        
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent.parent.parent
        config_path = root / "data" / "physics_engine.json"
        self.physics_config = {}
        if config_path.exists():
            with open(config_path, "r") as f:
                self.physics_config = json.load(f)
            
        iot = self.physics_config.get("iot_parameters", {})
        
        self.u_val_baseline = getattr(config, 'u_val_baseline', iot.get("u_val_baseline", constants.DEFAULT_U_VALUE))
        self.u_val = self.u_val_baseline
        self.ambient_temp = getattr(config, 'ambient_temp', iot.get("ambient_temp_c", constants.DEFAULT_ROOM_TEMP_C))
        
        self.last_q_predicted_w = 0.0
        self.last_cooling_w = 0.0
        self.fault_injection_enabled = constants.LITERAL_FALSE
        self.fault_configs = {"sensor_drift": 0.0, "cooling_failure": constants.LITERAL_FALSE}
        self.reset()
        self._lock = asyncio.Lock()

        from chemconsensus.tools.recalibrator import RealTimeRecalibrator
        self.recalibrator = RealTimeRecalibrator(
            u_baseline=self.u_val_baseline,
            physics_config=self.physics_config
        )

    def reset(self):
        """Reset the laboratory state and history to baseline conditions."""
        env = self.physics_config.get("environment_physics", {})
        dt_def = self.physics_config.get("digital_twin_defaults", {})
        
        vol = dt_def.get("vessel_volume_ml", constants.DEFAULT_VESSEL_VOLUME_ML)
        tmass = vol * env.get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
        
        self.current_state = LabState(
            temperature_c=self.ambient_temp,
            thermal_mass_j_k=tmass,
            reactor_volume_ml=vol,
            viscosity_pa_s=dt_def.get("viscosity_pa_s", constants.DEFAULT_VISCOSITY_PA_S),
            spatial_status={z: ZoneStatus.OK for z in SpatialZone}
        )
        self.history: list[LabState] = [self.current_state]

    async def calibrate(self, actual_temp: float, dt_seconds: float = constants.DEFAULT_CALIBRATION_INTERVAL):
        """Perform adaptive online calibration of physical constants."""
        env = self.physics_config.get("environment_physics", {})
        dt_def = self.physics_config.get("digital_twin_defaults", {})
        iot = self.physics_config.get("iot_parameters", {})
        
        max_t = getattr(self.config, 'sensor_max_temp', env.get("temp_ceiling_c", constants.TEMP_CEILING_C))
        min_t = getattr(self.config, 'sensor_min_temp', env.get("temp_floor_c", constants.TEMP_FLOOR_C))
        max_jump = getattr(self.config, 'sensor_max_jump', dt_def.get("temp_rate_limit_c_min", constants.DEFAULT_TEMP_RATE_LIMIT))

        if actual_temp < min_t or actual_temp > max_t:
            return

        async with self._lock:
            discrepancy = actual_temp - self.current_state.temperature_c
            if abs(discrepancy) > max_jump:
                  return

            lr = getattr(self.config, 'calibration_learning_rate', iot.get("drift_compensation_factor", constants.DEFAULT_CALIBRATION_LR))
            
            # Use the new Bayesian Recalibrator tool
            new_u = self.recalibrator.update(
                t_sim=self.current_state.temperature_c,
                t_actual=actual_temp,
                q_gen_w=self.last_q_predicted_w, # Assumes this was set during last update_simulation
                mass_g=self.current_state.reactor_volume_ml * constants.WATER_DENSITY # Estimate
            )
            
            self.u_val = new_u
            
            # Dynamic Sensor Entropy
            self.current_state.sensor_variance = (self.current_state.sensor_variance * 0.9) + (abs(discrepancy) * 0.1)
                
            q_residue = (discrepancy * self.current_state.thermal_mass_j_k) / dt_seconds
            self.current_state.energy_residue_w = q_residue
            
            status = self.recalibrator.get_status()
            if status == "STABLE":
                logger.info(f"Digital Twin Calibrated: U={self.u_val:.2f}, Q_res={q_residue:.1f}W")
            else:
                logger.warning(f"Digital Twin Calibrator Alert: {status} (U={self.u_val:.2f})")

    async def update_simulation(self, q_gen_w: float, cooling_w: float, duration_s: float, addition_rate_ml_min: float = 0.0, reagent_name: str | None = None):
        """Simulate temperature change using physics engine parameters."""
        async with self._lock:
            env = self.physics_config.get("environment_physics", {})
            iot = self.physics_config.get("iot_parameters", {})
            dt_def = self.physics_config.get("digital_twin_defaults", {})

            # Update volume and thermal mass
            volume_added_ml = (addition_rate_ml_min / 60.0) * duration_s # Unit conversion
            new_volume_ml = self.current_state.reactor_volume_ml + volume_added_ml
            
            props = self.physics_config.get("reagent_properties", {}).get((reagent_name or "").lower(), {})
            fallback_cp = env.get("thermal_mass_water_equiv", constants.SPECIFIC_HEAT_WATER)
            reagent_cp = props.get("cp_j_gk", fallback_cp)
            mass_added_g = volume_added_ml * props.get("density", constants.WATER_DENSITY)
            new_thermal_mass = self.current_state.thermal_mass_j_k + (mass_added_g * reagent_cp)
            
            # Heat flow
            eta_ref = dt_def.get("viscosity_ref_pa_s", constants.DEFAULT_VISCOSITY_PA_S)
            eta_actual = max(1e-6, self.current_state.viscosity_pa_s)
            u_effective = self.u_val * ( (eta_ref / eta_actual) ** iot.get("rheology_scaling_exponent", constants.RHEOLOGY_SCALING_EXPONENT) )
            
            if self.current_state.spatial_status.get(SpatialZone.FUME_HOOD) != ZoneStatus.OK:
                u_effective *= iot.get("efficiency_loss_factor", constants.EFFICIENCY_LOSS_FACTOR)
                
            effective_cooling = 0.0 if (self.fault_injection_enabled and self.fault_configs.get("cooling_failure")) else cooling_w
            self.last_q_predicted_w = q_gen_w # Store for calibration
            self.last_cooling_w = effective_cooling
            
            q_leak = u_effective * (self.current_state.temperature_c - self.ambient_temp)
            
            # Integration
            new_temp = self.current_state.temperature_c + ((q_gen_w - effective_cooling - q_leak) * duration_s / new_thermal_mass)
            new_temp = max(new_temp, env.get("temp_floor_c", constants.TEMP_FLOOR_C))

            new_temp = self.current_state.temperature_c + k_on / self.mass_balance_tolerance
            k_off = 273.15
            new_pressure = self.current_state.pressure_bar * (max(new_temp + k_off, constants.DIGITAL_TWIN_TEMP_FLOOR_K) / max(self.current_state.temperature_c + k_off, constants.DIGITAL_TWIN_TEMP_FLOOR_K))
            
            # Spatial Propagation
            new_spatial = self.current_state.spatial_status.copy()
            fire_t = getattr(self.config, 'fire_threshold_c', iot.get("flash_point_default", constants.FLASH_POINT_DEFAULT))
            smoke_t = getattr(self.config, 'smoke_threshold_c', iot.get("sentinel_temp_threshold_c", constants.SENTINEL_TEMP_THRESHOLD))
            rec_drop = env.get("zone_recovery_temp_drop", constants.RECOVERY_TEMP_DROP)
            
            if new_temp > fire_t: new_spatial[SpatialZone.FUME_HOOD] = ZoneStatus.FIRE
            elif new_temp > smoke_t: new_spatial[SpatialZone.FUME_HOOD] = ZoneStatus.SMOKE
            elif new_temp < (smoke_t - rec_drop): new_spatial[SpatialZone.FUME_HOOD] = ZoneStatus.OK

            prop_chance = iot.get("zone_propagation_chance", constants.ZONE_PROPAGATION_CHANCE)
            if new_spatial[SpatialZone.FUME_HOOD] == ZoneStatus.FIRE and random.random() < prop_chance:
                new_spatial[SpatialZone.BENCH] = ZoneStatus.COMPROMISED

            self.current_state = LabState(
                timestamp=datetime.now(),
                temperature_c=round(new_temp, 2),
                pressure_bar=round(new_pressure, 2),
                stir_rate_rpm=self.current_state.stir_rate_rpm,
                is_active=new_temp < env.get("emergency_shutdown_temp_c", constants.EMERGENCY_SHUTDOWN_TEMP),
                reactor_volume_ml=new_volume_ml,
                thermal_mass_j_k=new_thermal_mass,
                spatial_status=new_spatial
            )
            self.history.append(self.current_state)

    def get_latest_telemetry(self) -> dict:
        # Phase 25/3: Environmental Entropy Modeling
        base_drift = self.fault_configs.get("sensor_drift", 0.0) if self.fault_injection_enabled else 0.0
        # Add random noise based on current variance
        noise = random.uniform(-self.current_state.sensor_variance, self.current_state.sensor_variance)
        
        return {
            "temp": round(self.current_state.temperature_c + base_drift + noise, 2),
            "pressure": round(self.current_state.pressure_bar + (noise * 0.01), 2),
            "status": "RUNNING" if self.current_state.is_active else "EMERGENCY_SHUTDOWN",
            "spatial_status": self.current_state.spatial_status,
            "sensor_entropy": round(self.current_state.sensor_variance, 3)
        }
