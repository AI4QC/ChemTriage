from abc import ABC, abstractmethod
import logging
from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus import constants

logger = logging.getLogger(__name__)

class BaseIoTGateway(ABC):
    """Abstract interface for communicating with physical lab equipment."""
    
    @abstractmethod
    def emergency_shutdown(self, target: str = "all") -> bool:
        """Issue an immediate hardware kill-switch command."""
        pass

    @abstractmethod
    async def dispatch_action(self, directive: ActionDirective) -> bool:
        """Dispatch a specific safety action (e.g., PURGE, COOL_DOWN) to hardware."""
        pass

class MockMQTTGateway(BaseIoTGateway):
    """Simulated MQTT Gateway for high-bandwidth/mainland lab equipment."""
    
    def emergency_shutdown(self, target: str = "all") -> bool:
        from rich.console import Console
        from rich.panel import Panel
        console = Console()
        console.print(Panel(f"[bold red]🚨 MQTT ABORT: {target}[/]", title="MQTT-GW", border_style="red"))
        return constants.LITERAL_TRUE

    async def dispatch_action(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        console = Console()
        style = "bold yellow" if directive.tag != ActionTag.ABORT else "bold red"
        console.print(f"[{style}][MQTT] Dispatching {directive.tag.value.upper()} to {directive.target}[/]")
        return constants.LITERAL_TRUE

class MockZigbeeGateway(BaseIoTGateway):
    """Simulated Zigbee Gateway for low-power/peripheral devices (e.g., gas valves)."""
    
    def emergency_shutdown(self, target: str = "all") -> bool:
        from rich.console import Console
        console = Console()
        console.print(f"[bold red][Zigbee] Emergency Cut-off: {target}[/]")
        return constants.LITERAL_TRUE

    async def dispatch_action(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        console = Console()
        console.print(f"[bold cyan][Zigbee] Low-power Command: {directive.tag.value.upper()} -> {directive.target}[/]")
        return constants.LITERAL_TRUE