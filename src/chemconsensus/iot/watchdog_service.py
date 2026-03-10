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

# Mock for standalone use (actual implementation would import from chemconsensus)
# To avoid dependency issues in a standalone service, we use a simple UDP trigger 
# that could be picked up by a local MQTT broker or hardware controller.

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] Watchdog: %(message)s"
)
logger = logging.getLogger(__name__)

class WatchdogService:
    """Independent monitoring service that triggers failsafe on heartbeat loss."""

    def __init__(self, host: str = "127.0.0.1", port: int | None = None, timeout: float | None = None):
        self.host = host
        # Phase 38+: Load from Physics Config
        from pathlib import Path
        import json
        root = Path(__file__).resolve().parent.parent.parent.parent
        p_path = root / "data" / "physics_engine.json"
        w_cfg = {}
        if p_path.exists():
            try:
                with open(p_path, "r") as f:
                    w_cfg = json.load(f).get("watchdog_parameters", {})
            except:
                pass

        self.port = port if port is not None else w_cfg.get("udp_port", 9999)
        self.timeout = timeout if timeout is not None else w_cfg.get("heartbeat_timeout_s", 0.5)
        self.check_freq = w_cfg.get("check_frequency_s", 0.05)
        self.running = False
        self._last_heartbeat = 0.0

    def start(self):
        """Start the watchdog listener."""
        self.running = True
        self._last_heartbeat = time.time()
        
        # Start the listener thread
        listener = Thread(target=self._listen, daemon=True)
        listener.start()
        
        logger.info(f"Watchdog Service started on {self.host}:{self.port}")
        logger.info(f"Heartbeat timeout set to {self.timeout}s")

        try:
            while self.running:
                now = time.time()
                elapsed = now - self._last_heartbeat
                
                if elapsed > self.timeout:
                    self._trigger_failsafe(elapsed)
                    # Once triggered, we enter a lockdown mode or exit
                    self.running = False
                    break
                
                time.sleep(self.check_freq) # Check frequency
        except KeyboardInterrupt:
            logger.info("Watchdog shutting down manually.")

    def _listen(self):
        """Listen for UDP heartbeats."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((self.host, self.port))
        sock.settimeout(1.0)
        
        while self.running:
            try:
                data, addr = sock.recvfrom(1024)
                if data == b"PULSE":
                    self._last_heartbeat = time.time()
                    # logger.debug("Heartbeat received.")
            except socket.timeout:
                continue
            except Exception as e:
                logger.error(f"Listener error: {e}")
                break

    def _trigger_failsafe(self, elapsed: float):
        """Execute the physical emergency stop."""
        logger.critical(f"🚨 HEARTBEAT LOST! (Elapsed: {elapsed:.3f}s)")
        logger.critical("SYSTEM HANG DETECTED. DISPATCHING RAW EMERGENCY ABORT.")
        
        # In a real system, this would send a direct command to the hardware
        # or a top-priority MQTT message that bypasses all software layers.
        # For simulation, we print a highlighted alert.
        alert = {
            "event": "WATCHDOG_ABORT",
            "reason": f"Heartbeat lost for {elapsed:.3f}s",
            "timestamp": time.time()
        }
        print("\n" + "="*50)
        print("!!! WATCHDOG PANIC: EMERGENCY HARDWARE ABORT !!!")
        print(json.dumps(alert, indent=2))
        print("="*50 + "\n")
        
        # In this prototype, we exit to simulate a hard stop
        sys.exit(1)

if __name__ == "__main__":
    # Allow port to be passed as arg
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9999
    service = WatchdogService(port=port)
    service.start()
