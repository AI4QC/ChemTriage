import logging
import asyncio
import socket
from typing import Any
from rich.console import Console
from rich.panel import Panel

from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus.iot.gateway import BaseIoTGateway

logger = logging.getLogger(__name__)
console = Console()

class HeartbeatSender:
    """Async background task that pings the external Watchdog service."""
    
    def __init__(self, host: str = "127.0.0.1", port: int = 9999, interval: float = 0.1):
        self.host = host
        self.port = port
        self.interval = interval
        self._running = False
        self._task = None
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(f"HeartbeatSender started: Pinging watchdog at {self.host}:{self.port}")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
        logger.info("HeartbeatSender stopped.")

    async def _loop(self):
        while self._running:
            try:
                # Send raw PULSE packet
                self._sock.sendto(b"PULSE", (self.host, self.port))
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
        
        protocol = directive.protocol.lower()
        if protocol not in self.gateways:
            # Fallback to MQTT if protocol specific gateway is missing
            protocol = "mqtt"

        gateway = self.gateways.get(protocol)
        if not gateway:
            logger.warning(f"No gateway found for protocol '{protocol}'. Action '{directive.tag}' skipped (Dry Run).")
            return False

        try:
            if directive.tag == ActionTag.ABORT:
                # ABORT is broadcast to ALL registered gateways for maximum safety
                success = True
                for gw in self.gateways.values():
                    if not gw.emergency_shutdown(target=directive.target):
                        success = False
                return success
            
            # Targeted actions (PURGE, COOL_DOWN) go to the specific protocol gateway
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
