"""Noise Injector — utility for robustness testing of the Sentinel and Digital Twin."""

import logging
from typing import Any
from chemconsensus.tools.physics_loader import physics_cfg
from chemconsensus.randomness import current_rng

logger = logging.getLogger(__name__)

class SensorNoiseInjector:
    """
    Simulates real-world laboratory interference:
    - Brownian noise (sensor drift)
    - Spike noise (electromagnetic interference)
    - Data dropouts (network lag)
    """

    def __init__(self, drift_std: float | None = None, spike_prob: float | None = None, dropout_prob: float | None = None):
        n_params = physics_cfg.config.get("noise_settings", physics_cfg.config.get("noise_simulation_parameters", {}))
        self.drift_std = drift_std if drift_std is not None else float(n_params.get("drift_std_default", 0.01))
        self.spike_prob = spike_prob if spike_prob is not None else float(n_params.get("spike_prob_default", 0.05))
        self.dropout_prob = dropout_prob if dropout_prob is not None else float(n_params.get("dropout_prob_default", 0.02))
        self.spike_mag = float(n_params.get("spike_magnitude_gauss_std", 10.0))
        self.pulse_interval = float(n_params.get("pulse_interval_s", 1.0))
        self.drift_accum = 0.0

    def inject(self, value: float) -> float | None:
        """Apply noise to a single scalar sensor value."""
        # 1. Dropout check
        rng = current_rng("physics:noise")
        if rng.random() < self.dropout_prob:
            return None # Simulated data loss
            
        # 2. Accumulated drift (Brownian)
        self.drift_accum += rng.gauss(0.0, self.drift_std)
        value += self.drift_accum
        
        # 3. Spike noise
        spike = 0.0
        if rng.random() < self.spike_prob:
            spike = rng.gauss(0.0, self.spike_mag)
            
        return value + spike

    def wrap_telemetry(self, telemetry: dict[str, Any]) -> dict[str, Any]:
        """Wrap a telemetry dict with noise."""
        noisy = telemetry.copy()
        if "temp" in noisy:
            noisy["temp"] = self.inject(noisy["temp"])
        if "pressure" in noisy:
            noisy["pressure"] = self.inject(noisy["pressure"])
        return noisy

# Expose a default instance for backward compatibility where appropriate
noise_injector = SensorNoiseInjector()
