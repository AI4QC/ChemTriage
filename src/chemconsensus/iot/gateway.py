"""IoT Safety Handshake - Hardware-level killswitch and status gateway.

This module defines the interfaces for communicating with physical laboratory 
equipment to enforce safety decisions through hard-wired or wireless protocols.
"""

from abc import ABC, abstractmethod
import logging

logger = logging.getLogger(__name__)

class BaseIoTGateway(ABC):
    """Abstract interface for communicating with physical lab equipment."""
    
    @abstractmethod
    def emergency_shutdown(self, location_id: str = "all") -> bool:
        """Issue an immediate hardware kill-switch command.
        
        Args:
            location_id: Specific zone, bench, or 'all' to shut down everything.
            
        Returns:
            bool: True if physical signal was successfully dispatched.
        """
        pass

class MockMQTTGateway(BaseIoTGateway):
    """Simulated IoT Gateway for test environments."""
    
    def emergency_shutdown(self, location_id: str = "all") -> bool:
        """Simulates sending a kill signal to physical components."""
        from rich.console import Console
        from rich.panel import Panel
        
        console = Console()
        console.print(
            Panel(
                f"[bold red blink]🚨 PHYSICAL KILL SWITCH ENGAGED 🚨[/bold red blink]\n\n"
                f"Target Zone: {location_id}\n"
                f"Protocol: Mock MQTT Protocol\n"
                f"[bold yellow]Simulated Power Cut-off Successful.[/bold yellow]",
                title="⚡ IoT Gateway Action ⚡",
                border_style="red"
            )
        )
        logger.warning(f"MockMQTTGateway engaged shutdown for {location_id}")
        return True
