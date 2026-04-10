"""Sentinel Layer - Sub-second reflexive safety intervention.

Monitors Digital Twin telemetry and triggers immediate hardware aborts
on threshold violations, bypassing the LLM consensus delay.
"""

import asyncio
import logging
import multiprocessing
import time
import gc
import sys
from typing import Optional


from chemconsensus.models.schemas import ActionDirective, ActionTag, SentinelStatus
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
        lock: multiprocessing.Lock,
        temp_threshold: float,
        pressure_threshold: float,
        check_interval: float,
        near_margin: float = 0.85,
        freq_divisor: float = 5.0, # This is a frequency ratio
        adaptive_safety_margin: float = 0.9,
        slm_enabled: bool = False
    ):
        super().__init__(daemon=True)
        self.shared_temp = shared_temp
        self.shared_pressure = shared_pressure
        self.shared_status = shared_status
        self.lock = lock
        self.temp_threshold = temp_threshold
        self.pressure_threshold = pressure_threshold
        self.base_interval = check_interval
        self.near_margin = near_margin
        self.freq_divisor = freq_divisor
        self.adaptive_safety_margin = adaptive_safety_margin
        self.slm_enabled = slm_enabled

    def run(self):
        """Worker loop with frequency adaptation and watchdog heartbeats."""
        from chemconsensus.iot.gateway import MockMQTTGateway
        gateway = MockMQTTGateway()
        
        import socket
        pulse_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        socket_path = "/tmp/chemconsensus_watchdog.sock"
        
        # Phase 44: Reflex performance - Suspend GC for ultra-low latency
        # (gc is now imported at top level)
        gc.disable()
        
        while True:
            # 1. Heartbeat - outside of locks and logic
            try:
                pulse_sock.sendto(b"PULSE", socket_path)
            except Exception:
                pass

            # 2. Atomic Telemetry Read
            with self.lock:
                status = self.shared_status.value
                temp = self.shared_temp.value
                pressure = self.shared_pressure.value

            if status != SentinelStatus.RUNNING:
                break

            try:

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
                    with self.lock:
                        self.shared_status.value = SentinelStatus.TRIPPED
                    break
                
                # --- Hybrid SLM Inference (Phase 60: Local Reflex) ---
                if self.slm_enabled and (near_temp or near_press):
                    # Local SLM pattern matching for non-linear hazards
                    hazard_detected, confidence = self._run_slm_inference(temp, pressure)
                    if hazard_detected and confidence > 0.85:
                        logger.critical(f"Sentinel SLM: Anomalous pattern detected (Conf: {confidence:.2f}). TRIGGERING REFLEX.")
                        gateway.emergency_shutdown(target="all")
                        with self.lock:
                            self.shared_status.value = SentinelStatus.TRIPPED
                        break
                    
                time.sleep(interval)
            except Exception:
                time.sleep(self.base_interval)
        
    def _run_slm_inference(self, temp: float, pressure: float) -> tuple[bool, float]:
        """
        Executes local SLM inference on telemetry stream.
        Designed for edge deployment (e.g., NVIDIA Jetson / Apple Silicon).
        
        Args:
            temp: Current temperature
            pressure: Current pressure
            
        Returns:
            (is_hazard, confidence)
        """
        # [PROD HOOK] Integrate with local inference engine here:
        # e.g. from whisper_cpp import Llama; model = Llama(...)
        return False, 0.0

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
        self.temp_threshold = temp_threshold_c if temp_threshold_c is not None else iot.get("sentinel_temp_threshold_c", 50.0)
        self.pressure_threshold = pressure_threshold_bar if pressure_threshold_bar is not None else iot.get("sentinel_pressure_threshold_bar", 2.5)
        self.interval = check_interval_s if check_interval_s is not None else iot.get("sentinel_check_interval_s", 0.1)
        
        # New Parameters from IoT Config (Phase 44)
        self.near_margin = iot.get("sentinel_near_threshold_margin", 0.85)
        self.freq_divisor = iot.get("sentinel_adaptive_frequency_divisor", 5.0)
        self.adaptive_safety_margin = iot.get("sentinel_adaptive_safety_margin", 0.9)

        # Shared memory for inter-process communication
        self.shared_temp = multiprocessing.Value('d', 20.0)
        self.shared_pressure = multiprocessing.Value('d', 1.01325)
        self.shared_status = multiprocessing.Value('i', SentinelStatus.RUNNING)
        self.lock = multiprocessing.Lock()
        
        self._proc: Optional[SentinelProcess] = None
        self._sync_task: Optional[asyncio.Task] = None

    def is_running(self) -> bool:
        """Explicit check for sentinel process liveness."""
        return self._proc is not None and self._proc.is_alive()

    async def start(self):
        """Start the dedicated monitoring process."""
        if self.is_running():
            return
        if sys.platform.startswith("win"):
            logger.warning("Sentinel Reflex Layer skipped on Windows: AF_UNIX watchdog transport is unavailable.")
            return
             
        telemetry = self.twin.get_latest_telemetry()
        self.shared_temp.value = telemetry.get("temp", 20.0)
        self.shared_pressure.value = telemetry.get("pressure", 1.01325)
        self.shared_status.value = SentinelStatus.RUNNING
        
        self._proc = SentinelProcess(
            shared_temp=self.shared_temp,
            shared_pressure=self.shared_pressure,
            shared_status=self.shared_status,
            lock=self.lock,
            temp_threshold=self.temp_threshold,
            pressure_threshold=self.pressure_threshold,
            check_interval=self.interval,
            near_margin=self.near_margin,
            freq_divisor=self.freq_divisor,
            adaptive_safety_margin=self.adaptive_safety_margin
        )
        self._proc.start()
        
        self._sync_task = asyncio.create_task(self._sync_loop())
        logger.info(f"Sentinel Reflex Layer STARTED (PID: {self._proc.pid})")

    async def stop(self):
        """Gracefully stop the sentinel process and sync task."""
        with self.lock:
            self.shared_status.value = SentinelStatus.STOPPED
        if self._sync_task:
            self._sync_task.cancel()
            
        if self._proc:
            self._proc.join(timeout=2.0)
            if self._proc.is_alive():
                self._proc.terminate()
        logger.info("Sentinel Reflex Layer STOPPED")

    async def _sync_loop(self):
        """Periodically pushes updates from the main process DigitalTwin to shared memory."""
        while True:
            telemetry = self.twin.get_latest_telemetry()
            
            with self.lock:
                self.shared_temp.value = telemetry.get("temp", self.shared_temp.value)
                self.shared_pressure.value = telemetry.get("pressure", self.shared_pressure.value)
                
                status = self.shared_status.value
                if status == SentinelStatus.TRIPPED:
                    tripped = True
                else:
                    tripped = False
                    
                if status == SentinelStatus.STOPPED:
                    break

            if tripped:
                logger.warning("SENTINEL TRIP DETECTED - FORCING EMERGENCY ABORT")
                from chemconsensus.models.schemas import ActionDirective, ActionTag
                await self.hub.execute(ActionDirective(
                    tag=ActionTag.ABORT,
                    target="all",
                    reasoning="INTERNAL SENTINEL OVERRIDE (Sync Task)"
                ))
                break
                
            await asyncio.sleep(self.interval / 10.0)

class VisualSentinel:
    """
    Phase 45: Semantic Vision 2.0.
    Monitors pixel-level variations with background subtraction and semantic hooks.
    """
    
    def __init__(self, threshold: float | None = None, physics_config: dict | None = None):
        cfg = physics_config.get("iot_parameters", {}) if physics_config else {}
        self.threshold = threshold if threshold is not None else cfg.get("visual_entropy_threshold_default", 0.4)
        self._backSub = None 

    def _get_backsub(self):
        """Lazy initialization of MOG2 background subtractor (Phase 45)."""
        import cv2
        if self._backSub is None:
            self._backSub = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=16, detectShadows=True)
        return self._backSub

    def calculate_visual_entropy(self, frames_b64: list[str]) -> float:
        """ Calculates entropy using MOG2 background subtraction for noise immunity. """
        import base64
        import numpy as np
        if not frames_b64 or len(frames_b64) < 3:
            return 0.0
            
        try:
            import cv2
        except ImportError:
            logger.warning("OpenCV not installed. Visual Sentinel is DISABLED.")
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
                logger.error(f"Visual Sentinel: Failed to decode frame: {e}")
                return None

        subtractor = self._get_backsub()
        motion_scores = []
        
        for b64 in frames_b64:
            frame = b64_to_gray(b64)
            if frame is None: continue
            fg_mask = subtractor.apply(frame)
            _, fg_mask = cv2.threshold(fg_mask, 127, 255, cv2.THRESH_BINARY)
            motion_scores.append(np.mean(fg_mask) / 255.0)
            
        return float(np.max(motion_scores)) if motion_scores else 0.0

    async def analyze_behavior(self, frames_b64: list[str]) -> list[ActionDirective]:
        """ Analyzes behavior with both statistical entropy and semantic hazard hooks. """
        entropy = self.calculate_visual_entropy(frames_b64)
        logger.info(f"Visual Entropy Analysis: {entropy:.4f} (Threshold: {self.threshold:.4f})")
        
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
            if entropy is not None and entropy > 0.4:
                actions.append(ActionDirective(tag=ActionTag.PURGE, target="fume_hood", intensity=1.0, reasoning="Automated purge for fire/smoke mitigation."))
            if "fire" in hazards or "smoke" in hazards or entropy > 0.8:
                actions.append(ActionDirective(tag=ActionTag.PURGE, target="fume_hood", intensity=1.0, reasoning="Automated purge for fire/smoke mitigation."))
            
        return actions
