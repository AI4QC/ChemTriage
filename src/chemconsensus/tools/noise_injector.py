"""Noise Injector — utility for robustness testing of the Sentinel and Digital Twin."""

import random
import time
import logging
from typing import Any
from chemconsensus import constants

logger = logging.getLogger(__name__)

class SensorNoiseInjector:
    """
    Simulates real-world laboratory interference:
    - Brownian noise (sensor drift)
    - Spike noise (electromagnetic interference)
    - Data dropouts (network lag)
    """

    def __init__(self, drift_std: float | None = None, spike_prob: float | None = None, dropout_prob: float | None = None):
        self.drift_std = drift_std if drift_std is not None else constants.DEFAULT_DRIFT_STD
        self.spike_prob = spike_prob if spike_prob is not None else constants.DEFAULT_SPIKE_PROB
        self.dropout_prob = dropout_prob if dropout_prob is not None else constants.DEFAULT_DROPOUT_PROB
        self.drift_accum = constants.ZERO_FLOAT

    def inject(self, value: float) -> float | None:
        """Apply noise to a single scalar sensor value."""
        # 1. Dropout check
        if random.random() < self.dropout_prob:
            return None # Simulated data loss
            
        # 2. Accumulated drift (Brownian)
        self.drift_accum += random.gauss(constants.ZERO_FLOAT, self.drift_std)
        
        # 3. Spike noise
        spike = constants.ZERO_FLOAT
        if random.random() < self.spike_prob:
            spike = random.gauss(constants.ZERO_FLOAT, constants.DEFAULT_SPIKE_MAGNITUDE) # Configurable spike magnitude
            
        return value + self.drift_accum + spike

    def wrap_telemetry(self, telemetry: dict[str, Any]) -> dict[str, Any]:
        """Wrap a telemetry dict with noise."""
        noisy = telemetry.copy()
        if constants.NOISE_KEY_TEMP in noisy:
            noisy[constants.NOISE_KEY_TEMP] = self.inject(noisy[constants.NOISE_KEY_TEMP])
        if constants.NOISE_KEY_PRESSURE in noisy:
            noisy[constants.NOISE_KEY_PRESSURE] = self.inject(noisy[constants.NOISE_KEY_PRESSURE])
        return noisy

if __name__ == "__main__":
    # Demo/Test
    injector = SensorNoiseInjector()
    val = constants.NOISE_INJECTOR_DEFAULT_VAL
    while constants.LITERAL_TRUE:
        print(constants.NOISE_DEMO_MSG.format(val=injector.inject(val), base=val))
        time.sleep(constants.NOISE_INJECTOR_SLEEP_S)
