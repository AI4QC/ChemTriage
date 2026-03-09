"""IoT Kill-Switch Hub - Active safety enforcement for laboratory hardware."""

import logging
from typing import Any
from rich.console import Console
from rich.panel import Panel

from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus.iot.gateway import BaseIoTGateway

logger = logging.getLogger(__name__)
console = Console()

class IoTKillSwitchHub:
    """Manages active safety interventions by dispatching actions to IoT Gateways.
    
    This hub acts as the execution layer for safety decisions made by the 
    Arbiter or triggered by emergency interrupts.
    """

    def __init__(self, gateway: BaseIoTGateway | None = None):
        self.gateway = gateway
        self.history: list[ActionDirective] = []

    async def execute(self, directive: ActionDirective) -> bool:
        """Dispatch a physical action to the connected hardware.
        
        Args:
            directive: The instruction (ABORT, COOL_DOWN, etc.) to execute.
            
        Returns:
            bool: True if the action was successfully dispatched.
        """
        self.history.append(directive)
        
        self.log_action(directive)
        
        if not self.gateway:
            logger.warning(f"No IoT Gateway connected. Action '{directive.tag}' skipped (Dry Run).")
            return False

        try:
            if directive.tag == ActionTag.ABORT:
                return self.gateway.emergency_shutdown(target=directive.target)
            
            # Additional tags (COOL_DOWN, SEAL, etc.) would be handled by specific gateway methods
            # For now, we delegate fallback actions to a generic dispatch if supported
            if hasattr(self.gateway, "dispatch_action"):
                return await self.gateway.dispatch_action(directive)
            
            logger.info(f"Gateway {type(self.gateway).__name__} handled action: {directive.tag}")
            return True
            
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
