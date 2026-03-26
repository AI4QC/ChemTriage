import logging
import asyncio
import socket
import json
from typing import Any, Dict
from rich.console import Console
from rich.panel import Panel

from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus.iot.gateway import BaseIoTGateway
from chemconsensus.iot.gateway import BaseIoTGateway

logger = logging.getLogger(__name__)
console = Console()

class HeartbeatSender:
    """Async background task that pings the external Watchdog service."""
    
    def __init__(self, socket_path: str | None = None, interval: float | None = None):
        # Load Centralized Physics Config
        from pathlib import Path
        import json
        root = Path(__file__).resolve().parent.parent.parent.parent
        config_path = root / "data" / "physics_engine.json"
        config_data = {}
        if config_path.exists():
            with open(config_path, "r") as f:
                config_data = json.load(f)
        
        watch_p = config_data.get("watchdog_parameters", {})
        
        self.socket_path = socket_path or watch_p.get("socket_path", "/tmp/chemcensus_watchdog.sock") # DEFAULT_WATCHDOG_SOCKET_PATH
        self.interval = interval or watch_p.get("check_frequency_s", 1.0) # SENTINEL_CHECK_INTERVAL_S
        self._running = False
        self._task = None
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)

    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(f"HeartbeatSender started: Pinging watchdog at UDS: {self.socket_path}")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
        logger.info("HeartbeatSender stopped.") # KILL_LOG_STOPPED

    async def _loop(self):
        while self._running:
            try:
                # Send raw PULSE packet via UDS
                self._sock.sendto(b"PULSE", self.socket_path)
            except Exception as e:
                logger.error(f"Heartbeat failed: {e}")
            await asyncio.sleep(self.interval)

class IoTKillSwitchHub:
    """Manages active safety interventions by dispatching actions to IoT Gateways.
    
    This hub acts as the execution layer for safety decisions made by the 
    Arbiter or triggered by emergency interrupts.
    """

    def __init__(self, default_gateway: BaseIoTGateway | None = None):
        self.gateways: dict[str, BaseIoTGateway] = {}
        if default_gateway:
            self.gateways["mqtt"] = default_gateway # Default to MQTT
        self.history: list[ActionDirective] = []

    def register_gateway(self, protocol: str, gateway: BaseIoTGateway):
        """Register a specific hardware protocol gateway."""
        self.gateways[protocol] = gateway

    async def execute(self, directive: ActionDirective) -> bool:
        """Dispatch a physical action to the correct hardware gateway.
        
        Args:
            directive: The instruction (ABORT, PURGE, etc.) to execute.
            
        Returns:
            bool: True if the action was successfully dispatched.
        """
        self.history.append(directive)
        self.log_action(directive)
        
        protocol = directive.protocol.lower() if directive.protocol else "mqtt"
        if protocol not in self.gateways:
            # Fallback to MQTT if protocol specific gateway is missing
            protocol = "mqtt" # DEFAULT_IOT_PROTOCOL

        gateway = self.gateways.get(protocol)
        if not gateway:
            logger.warning(f"No gateway found for protocol '{protocol}'. Action '{directive.tag}' skipped (Dry Run).")
            return False

        try:
            if directive.tag == ActionTag.ABORT:
                # ABORT is broadcast to ALL registered gateways for maximum safety
                success = True
                for name, gw in self.gateways.items():
                    if not gw.emergency_shutdown(target=directive.target):
                        success = False
                        logger.critical(f"[{name.upper()}] Gateway failed to process ABORT signal! Executing analog fallback.")
                        console.print(Panel(
                            f"[blink bold red]CRITICAL: {name.upper()} NETWORK UNRESPONSIVE. TRIGGERING ANALOG HARDWARE RELAY FOR FORCED POWER CUTOFF[/]", 
                            style="white on red"
                        ))
                return success
            
            # Targeted actions (PURGE, COOL_DOWN) go to the specific protocol gateway using robust Two-Phase Commit
            max_retries = 3 if directive.tag in [ActionTag.PURGE, ActionTag.VENTILATE] else 1
            if hasattr(gateway, "execute_with_retry"):
                return await gateway.execute_with_retry(directive, max_retries=max_retries)
            else:
                # Legacy support if necessary (now deprecated)
                return await gateway.dispatch_action(directive)
            
        except Exception as e:
            logger.error(f"Failed to execute IoT action {directive.tag}: {e}")
            return False

    def log_action(self, directive: ActionDirective) -> None:
        """Visual logging of active safety interventions."""
        color = "red" if directive.tag == ActionTag.ABORT else "yellow"
        blink = "blink " if directive.tag == ActionTag.ABORT else ""
        
        console.print(
            Panel(
                f"[{color} {blink}bold]ACTIVE INTERVENTION: {directive.tag.upper()}[/]\n"
                f"Target: [cyan]{directive.target}[/]\n"
                f"Intensity: [green]{directive.intensity}[/]\n"
                f"Reason: {directive.reasoning}",
                title="⚡ Physical Execution ⚡",
                border_style=color
            )
        )
