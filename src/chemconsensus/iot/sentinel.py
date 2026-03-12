"""Sentinel Layer - Sub-second reflexive safety intervention.

Monitors Digital Twin telemetry and triggers immediate hardware aborts
on threshold violations, bypassing the LLM consensus delay.
"""

import asyncio
import logging
import multiprocessing
import time
from dataclasses import dataclass
from typing import Any

from chemconsensus import constants
from chemconsensus.models.schemas import ActionDirective, ActionTag, RiskLevel, SentinelStatus
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
from chemconsensus.iot.digital_twin import DigitalTwin


logger = logging.getLogger(__name__)

class SentinelProcess(multiprocessing.Process):
    """
    Dedicated subprocess for safety monitoring. 
    Bypasses Python's GIL and main-loop latency.
    """
    def __init__(
        self, 
        shared_temp: multiprocessing.Value,
        shared_pressure: multiprocessing.Value,
        shared_status: multiprocessing.Value,
        temp_threshold: float,
        pressure_threshold: float,
        check_interval: float,
        near_margin: float = constants.SENTINEL_NEAR_MARGIN,
        freq_divisor: float = constants.SENTINEL_ADAPTIVE_FREQ_DIVISOR, # This is a frequency ratio
        adaptive_safety_margin: float = constants.SENTINEL_ADAPTIVE_MARGIN
    ):
        super().__init__(daemon=constants.LITERAL_TRUE)
        self.shared_temp = shared_temp
        self.shared_pressure = shared_pressure
        self.shared_status = shared_status
        self.temp_threshold = temp_threshold
        self.pressure_threshold = pressure_threshold
        self.base_interval = check_interval
        self.near_margin = near_margin
        self.freq_divisor = freq_divisor
        self.adaptive_safety_margin = adaptive_safety_margin

    def run(self):
        """Worker loop with frequency adaptation and watchdog heartbeats."""
        from chemconsensus.iot.gateway import MockMQTTGateway
        gateway = MockMQTTGateway()
        
        import socket
        pulse_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        socket_path = constants.DEFAULT_WATCHDOG_SOCKET_PATH
        
        import gc
        gc.disable()
        
        while self.shared_status.value == SentinelStatus.RUNNING: 
            try:
                temp = self.shared_temp.value
                pressure = self.shared_pressure.value
                
                try:
                    pulse_sock.sendto(b"PULSE", socket_path)
                except Exception:
                    pass 

                # --- Frequency Adaptation (Phase 44) ---
                near_temp = temp > (self.temp_threshold * self.near_margin)
                near_press = pressure > (self.pressure_threshold * self.near_margin)
                
                interval = self.base_interval / self.freq_divisor if (near_temp or near_press) else self.base_interval
                
                # --- Adaptive Thresholding (Phase 50) ---
                # If data is missing (NaN/None) or behaving erratically, 
                # we reduce the threshold to be safer.
                current_temp_limit = self.temp_threshold
                current_press_limit = self.pressure_threshold
                
                if temp is None or pressure is None:
                    # Conservative fallback if sync fails
                    logger.warning(f"Sentinel: Missing telemetry. Applying {int((1-self.adaptive_safety_margin)*100)}% safety margin.")
                    current_temp_limit *= self.adaptive_safety_margin
                    current_press_limit *= self.adaptive_safety_margin
                    # Use last known values or defaults
                    temp = temp or 0.0
                    pressure = pressure or 0.0
                
                violation = None
                if temp > current_temp_limit:
                    violation = f"Temperature Breach: {temp}C > {current_temp_limit}C"
                elif pressure > current_press_limit:
                    violation = f"Pressure Breach: {pressure}bar > {current_press_limit}bar"

                if violation:
                    gateway.emergency_shutdown(target="all")
                    self.shared_status.value = SentinelStatus.TRIPPED
                    break
                    
                time.sleep(interval)
            except Exception:
                time.sleep(self.base_interval)
        
        gc.enable()

class Sentinel:
    """The Sentinel monitor: High-availability reflex circuit for laboratory safety."""

    def __init__(
        self, 
        twin: DigitalTwin, 
        hub: IoTKillSwitchHub,
        temp_threshold_c: float | None = None,
        pressure_threshold_bar: float | None = None,
        check_interval_s: float | None = None
    ):
        self.twin = twin
        self.hub = hub
        iot = getattr(twin, "physics_config", {}).get("iot_parameters", {})
        self.temp_threshold = temp_threshold_c if temp_threshold_c is not None else iot.get("sentinel_temp_threshold_c", constants.SENTINEL_TEMP_THRESHOLD)
        self.pressure_threshold = pressure_threshold_bar if pressure_threshold_bar is not None else iot.get("sentinel_pressure_threshold_bar", constants.SENTINEL_PRESSURE_LIMIT_BAR)
        self.interval = check_interval_s if check_interval_s is not None else iot.get("sentinel_check_interval_s", constants.SENTINEL_CHECK_INTERVAL_S)
        
        # New Parameters from IoT Config (Phase 44)
        self.near_margin = iot.get("sentinel_near_threshold_margin", constants.SENTINEL_NEAR_MARGIN)
        self.freq_divisor = iot.get("sentinel_adaptive_frequency_divisor", constants.SENTINEL_ADAPTIVE_FREQ_DIVISOR)
        self.adaptive_safety_margin = iot.get("sentinel_adaptive_safety_margin", constants.SENTINEL_ADAPTIVE_MARGIN)

        # Shared memory for inter-process communication
        self.shared_temp = multiprocessing.Value('d', constants.DEFAULT_ROOM_TEMP_C)
        self.shared_pressure = multiprocessing.Value('d', constants.STANDARD_PRESSURE_BAR)
        self.shared_status = multiprocessing.Value('i', SentinelStatus.RUNNING)
        
        self._proc: SentinelProcess | None = None
        self._sync_task: asyncio.Task | None = None

    async def start(self):
        """Start the dedicated monitoring process."""
        if self._proc and self._proc.is_alive():
            return
            
        telemetry = self.twin.get_latest_telemetry()
        self.shared_temp.value = telemetry.get("temp", constants.DEFAULT_ROOM_TEMP_C)
        self.shared_pressure.value = telemetry.get("pressure", constants.STANDARD_PRESSURE_BAR)
        self.shared_status.value = SentinelStatus.RUNNING
        
        self._proc = SentinelProcess(
            shared_temp=self.shared_temp,
            shared_pressure=self.shared_pressure,
            shared_status=self.shared_status,
            temp_threshold=self.temp_threshold,
            pressure_threshold=self.pressure_threshold,
            check_interval=self.interval,
            near_margin=self.near_margin,
            freq_divisor=self.freq_divisor,
            adaptive_safety_margin=self.adaptive_safety_margin
        )
        self._proc.start()
        
        self._sync_task = asyncio.create_task(self._sync_loop())
        logger.info(constants.SENTINEL_LOG_STARTED.format(pid=self._proc.pid))

    async def stop(self):
        """Gracefully stop the sentinel process and sync task."""
        self.shared_status.value = SentinelStatus.STOPPED
        if self._sync_task:
            self._sync_task.cancel()
            
        if self._proc:
            self._proc.join(timeout=constants.WATCHDOG_TIMEOUT_S)
            if self._proc.is_alive():
                self._proc.terminate()
        logger.info(constants.SENTINEL_LOG_STOPPED)

    async def _sync_loop(self):
        """Periodically pushes updates from the main process DigitalTwin to shared memory."""
        while self.shared_status.value == SentinelStatus.RUNNING:
            telemetry = self.twin.get_latest_telemetry()
            self.shared_temp.value = telemetry.get("temp", self.shared_temp.value)
            self.shared_pressure.value = telemetry.get("pressure", self.shared_pressure.value)
            
            if self.shared_status.value == SentinelStatus.TRIPPED:
                logger.warning(constants.SENTINEL_WARN_TRIP)
                from chemconsensus.models.schemas import ActionDirective, ActionTag
                await self.hub.execute(ActionDirective(
                    tag=ActionTag.ABORT,
                    target="all",
                    reasoning="INTERNAL SENTINEL OVERRIDE (Sync Task)"
                ))
                break
                
            await asyncio.sleep(self.interval / constants.SENTINEL_INTERVAL_DIVISOR)

class VisualSentinel:
    """
    Phase 45: Semantic Vision 2.0.
    Monitors pixel-level variations with background subtraction and semantic hooks.
    """
    
    def __init__(self, threshold: float | None = None, physics_config: dict | None = None):
        cfg = physics_config.get("iot_parameters", {}) if physics_config else {}
        self.threshold = threshold if threshold is not None else cfg.get("visual_entropy_threshold_default", constants.VISUAL_ENTROPY_THRESH)
        self._backSub = None 

    def _get_backsub(self):
        """Lazy initialization of MOG2 background subtractor (Phase 45)."""
        import cv2
        if self._backSub is None:
            self._backSub = cv2.createBackgroundSubtractorMOG2(history=constants.VISUAL_MOG2_HISTORY, varThreshold=constants.VISUAL_MOG2_VAR_THRESH, detectShadows=constants.LITERAL_TRUE)
        return self._backSub

    def calculate_visual_entropy(self, frames_b64: list[str]) -> float:
        """ Calculates entropy using MOG2 background subtraction for noise immunity. """
        import base64
        import numpy as np
        if not frames_b64 or len(frames_b64) < constants.VISUAL_MIN_FRAMES:
            return 0.0
            
        try:
            import cv2
        except ImportError:
            logger.warning(constants.SENTINEL_WARN_CV2_MISSING)
            return 0.0
        
        def b64_to_gray(b64: str) -> np.ndarray | None:
            try:
                if "," in b64:
                    b64 = b64.split(",")[1]
                img_data = base64.b64decode(b64)
                nparr = np.frombuffer(img_data, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_GRAYSCALE)
                return img
            except Exception as e:
                logger.error(constants.VISUAL_ERROR_DECODE_FRAME.format(error=e))
                return None

        subtractor = self._get_backsub()
        motion_scores = []
        
        for b64 in frames_b64:
            frame = b64_to_gray(b64)
            if frame is None: continue
            fg_mask = subtractor.apply(frame)
            _, fg_mask = cv2.threshold(fg_mask, constants.VISUAL_FG_MASK_THRESH, constants.VISUAL_FG_MASK_MAXVAL, cv2.THRESH_BINARY)
            motion_scores.append(np.mean(fg_mask) / constants.VISUAL_NORM_FACTOR)
            
        return float(np.max(motion_scores)) if motion_scores else 0.0

    async def analyze_behavior(self, frames_b64: list[str]) -> list[ActionDirective]:
        """ Analyzes behavior with both statistical entropy and semantic hazard hooks. """
        entropy = self.calculate_visual_entropy(frames_b64)
        logger.info(constants.VISUAL_LOG_ENTROPY_ANALYSIS.format(entropy=entropy, threshold=self.threshold))
        
        actions = []
        from chemconsensus.agents.vision_model import SemanticVisionEngine
        engine = SemanticVisionEngine()
        semantic_report = await engine.analyze_sequence(frames_b64)
        
        hazards = semantic_report.get("hazards", [])
        is_breached = entropy > self.threshold or any(h in ["fire", "smoke"] for h in hazards)
        
        if is_breached:
            reason = f"CRITICAL: Visual anomaly detected (Entropy: {entropy:.2f})"
            if hazards: reason += f" - Semantic Hazards: {', '.join(hazards)}"
            actions.append(ActionDirective(tag=ActionTag.ABORT, target="all", intensity=1.0, reasoning=reason))
            # If entropy exists and is above threshold, force immediate shutdown
            if entropy is not None and entropy > constants.VISUAL_ENTROPY_THRESH:
                actions.append(ActionDirective(tag=ActionTag.PURGE, target="fume_hood", intensity=1.0, reasoning="Automated purge for fire/smoke mitigation."))
            if "fire" in hazards or "smoke" in hazards or entropy > constants.VISUAL_CRITICAL_THRESH:
                actions.append(ActionDirective(tag=ActionTag.PURGE, target="fume_hood", intensity=1.0, reasoning="Automated purge for fire/smoke mitigation."))
            
        return actions
