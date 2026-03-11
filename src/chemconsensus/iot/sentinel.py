"""Sentinel Layer - Sub-second reflexive safety intervention.

Monitors Digital Twin telemetry and triggers immediate hardware aborts
on threshold violations, bypassing the LLM consensus delay.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from chemconsensus import constants

from chemconsensus.models.schemas import ActionDirective, ActionTag, RiskLevel
from chemconsensus.iot.kill_switch import IoTKillSwitchHub
from chemconsensus.iot.digital_twin import DigitalTwin


logger = logging.getLogger(__name__)

class Sentinel:
    """The Sentinel monitor: Real-time reflex circuit for laboratory safety."""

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
        self._running = False
        self._task: asyncio.Task | None = None

    async def start(self):
        """Start the background monitoring loop."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._monitor_loop())
        logger.info(f"Sentinel started: Monitoring T > {self.temp_threshold}C, P > {self.pressure_threshold}bar")

    async def stop(self):
        """Stop the background monitoring loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Sentinel stopped.")

    async def _monitor_loop(self):
        """Infinite loop checking telemetry at high frequency with GC optimizations."""
        import gc
        while self._running:
            # [Phase 4] Optimization: Disable GC during the critical telemetry check
            # to ensure sub-ms latency jitter.
            gc.disable()
            try:
                telemetry = self.twin.get_latest_telemetry()
                temp = telemetry.get("temp", constants.DEFAULT_ROOM_TEMP_C)
                pressure = telemetry.get("pressure", constants.STANDARD_PRESSURE_BAR)

                # --- SUB-SECOND REFLEXIVE LOGIC ---
                violation = None
                if temp > self.temp_threshold:
                    violation = f"Critical Temperature Overload: {temp}C > {self.temp_threshold}C"
                elif pressure > self.pressure_threshold:
                    violation = f"Critical Pressure Overload: {pressure}bar > {self.pressure_threshold}bar"

                if violation:
                    logger.error(f"🚨 SENTINEL BREACHED: {violation}. triggering EMERGENCY BYPASS ABORT.")
                    
                    # Create a direct Abort directive
                    directive = ActionDirective(
                        tag=ActionTag.ABORT,
                        target=constants.SENTINEL_DEFAULT_TARGET,
                        intensity=constants.MAX_ACTION_INTENSITY,
                        reasoning=f"SENTINEL OVERRIDE: {violation}",
                        protocol=constants.DEFAULT_IOT_PROTOCOL
                    )
                    
                    # 1. Dispatch Command
                    success = await self.hub.execute(directive)
                    
                    # 2. Validation Loop (Phase 3 Improvement)
                    if success:
                        logger.info("Command dispatched. Waiting for hardware ACK (Confirmation via Telemetry)...")
                        validated = False
                        for _ in range(5): # 500ms total (5 * 0.1s)
                            await asyncio.sleep(0.1)
                            latest = self.twin.get_latest_telemetry()
                            if latest.get("status") == "EMERGENCY_SHUTDOWN":
                                validated = True
                                logger.info("✅ HARDWARE ACK RECEIVED: System is SHUTDOWN.")
                                break
                        
                        if not validated:
                            logger.critical("❌ HARDWARE ACK TIMEOUT: Physical intervention may have FAILED!")
                    
                    # Stop monitoring once triggered
                    self._running = False
                    break
            finally:
                gc.enable() # Re-enable after check

            await asyncio.sleep(self.interval)

class VisualSentinel:
    """
    Phase 43: Visual Entropy & Abnormal Behavior Detection.
    Monitors pixel-level variations to detect fires, explosions, or rapid motion anomalies.
    """
    
    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def calculate_visual_entropy(self, frames_b64: list[str]) -> float:
        """
        Calculates the normalized visual entropy based on frame differencing.
        Values closer to 1.0 indicate high disorder (e.g., fire/smoke).
        """
        import base64
        import numpy as np
        if not frames_b64 or len(frames_b64) < 2:
            return 0.0
            
        try:
            import cv2
        except ImportError:
            logger.warning("OpenCV (cv2) not installed. Visual entropy detection is disabled.")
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
                logger.error(f"Failed to decode frame: {e}")
                return None

        diffs = []
        for i in range(len(frames_b64) - 1):
            f1 = b64_to_gray(frames_b64[i])
            f2 = b64_to_gray(frames_b64[i+1])
            if f1 is None or f2 is None: 
                continue
            
            if f1.shape != f2.shape:
                f2 = cv2.resize(f2, (f1.shape[1], f1.shape[0]))
            
            diff = cv2.absdiff(f1, f2)
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            diffs.append(np.mean(thresh) / 255.0)
            
        if not diffs:
            return 0.0
            
        entropy = np.mean(diffs)
        return float(entropy)

    def analyze_behavior(self, frames_b64: list[str]) -> list[ActionDirective]:
        """
        Analyzes the physical behavior of the video feed. If entropy exceeds threshold, 
        dispatches immediate ABORT directives.
        """
        entropy = self.calculate_visual_entropy(frames_b64)
        logger.info(f"Visual Entropy Analysis: {entropy:.4f} (Threshold: {self.threshold})")
        
        actions = []
        if entropy > self.threshold:
            actions.append(ActionDirective(
                tag=ActionTag.ABORT,
                target="all",
                intensity=1.0,
                reasoning=f"CRITICAL: Visual entropy ({entropy:.4f}) exceeds safety threshold ({self.threshold}). "
                          f"Detection of rapid spatial disorder (smoke, fire, or explosion) triggered an automated safety override."
            ))
            actions.append(ActionDirective(
                tag=ActionTag.PURGE,
                target="fume_hood",
                intensity=1.0,
                reasoning="Automated purge activated to mitigate gas buildup detected via visual entropy."
            ))
            
        return actions
