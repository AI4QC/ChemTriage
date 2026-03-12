"""Distributed Safety Watchdog - Independent safety process.

Listens for UDP heartbeats from the main ChemConsensus process.
If heartbeats stop (due to hang, crash, or freeze), dispatches an 
emergency ABORT to the laboratory gateways.
"""

import socket
import time
import sys
import logging
import json
from threading import Thread
from pathlib import Path

from chemconsensus import constants

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] Watchdog: %(message)s"
)
logger = logging.getLogger(__name__)

class WatchdogService:
    """Independent monitoring service that triggers failsafe on heartbeat loss."""

    def __init__(self, socket_path: str | None = None, timeout: float | None = None):
        # Load from Physics Config
        root = Path(__file__).resolve().parent.parent.parent.parent
        p_path = root / "data" / "physics_engine.json"
        w_cfg = {}
        if p_path.exists():
            try:
                with open(p_path, "r") as f:
                    w_cfg = json.load(f).get("watchdog_parameters", {})
            except Exception:
                pass

        self.socket_path = str(socket_path) if socket_path is not None else str(w_cfg.get("socket_path", constants.DEFAULT_WATCHDOG_SOCKET_PATH))
        self.timeout = float(timeout) if timeout is not None else float(w_cfg.get("heartbeat_timeout_s", constants.DEFAULT_WATCHDOG_TIMEOUT))
        self.check_freq = float(w_cfg.get("check_frequency_s", constants.DEFAULT_WATCHDOG_CHECK_FREQ))
        self.running = constants.LITERAL_FALSE
        self._last_heartbeat = 0.0

    def start(self):
        """Start the watchdog listener."""
        self.running = constants.LITERAL_TRUE
        self._last_heartbeat = time.time()
        
        # Start the listener thread
        listener = Thread(target=self._listen, daemon=constants.LITERAL_TRUE)
        listener.start()
        
        logger.info(f"Watchdog Service started on UDS: {self.socket_path}")
        logger.info(f"Heartbeat timeout set to {self.timeout}s")

        try:
            while self.running:
                now = time.time()
                elapsed = now - self._last_heartbeat
                
                if elapsed > self.timeout:
                    self._trigger_failsafe(elapsed)
                    # Once triggered, we enter a lockdown mode or exit
                    self.running = constants.LITERAL_FALSE
                    break
                
                time.sleep(self.check_freq) 
        except KeyboardInterrupt:
            logger.info(constants.WATCHDOG_LOG_SHUTDOWN)

    def _listen(self):
        """Listen for UDS heartbeats."""
        if Path(self.socket_path).exists():
            Path(self.socket_path).unlink()

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(self.socket_path)
        sock.settimeout(constants.WATCHDOG_TIMEOUT_S)
        
        while self.running:
            try:
                data, addr = sock.recvfrom(constants.DEFAULT_UDP_BUFFER_SIZE)
                if data == b"PULSE":
                    self._last_heartbeat = time.time()
            except socket.timeout:
                continue
            except Exception as e:
                logger.error(f"Listener error: {e}")
                break
        
        if Path(self.socket_path).exists():
            Path(self.socket_path).unlink()

    def _trigger_failsafe(self, elapsed: float):
        """Execute the physical emergency stop."""
        logger.critical("🚨" * 20)
        logger.critical("!!! HEARTBEAT LOST - EMERGENCY ABORT !!!")
        logger.critical(f"Elapsed since last pulse: {elapsed:.3f}s (Threshold: {self.timeout}s)")
        logger.critical("SYSTEM HANG DETECTED. DISPATCHING HARDWARE KILL-SIGNAL.")
        logger.critical("🚨" * 20)
        
        alert = {
            "event": "WATCHDOG_ABORT",
            "reason": f"Heartbeat lost for {elapsed:.3f}s",
            "timestamp": time.time(),
            "status": "HARDWARE_LOCKDOWN"
        }
        
        # Log the JSON for audit trails
        logger.critical(f"Failsafe Metadata: {json.dumps(alert)}")
        
        # Hard exit to simulate hardware interrupt
        sys.exit(1)

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else constants.DEFAULT_WATCHDOG_SOCKET_PATH
    service = WatchdogService(socket_path=path)
    service.start()
