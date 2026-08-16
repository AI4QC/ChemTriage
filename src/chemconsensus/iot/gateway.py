from abc import ABC, abstractmethod
import logging
from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus.randomness import current_rng

logger = logging.getLogger(__name__)

class BaseIoTGateway(ABC):
    """Abstract interface for communicating with physical lab equipment."""
    
    @abstractmethod
    def emergency_shutdown(self, target: str = "all") -> bool:
        """Issue an immediate hardware kill-switch command without LLM overhead."""
        pass

    @abstractmethod
    async def prepare_action(self, directive: ActionDirective) -> bool:
        """Phase 1: Hardware ACK before execution. Secures physical lock."""
        pass

    @abstractmethod
    async def commit_action(self, directive: ActionDirective) -> bool:
        """Phase 2: Execute the prepared action on the physical component."""
        pass

    @abstractmethod
    async def verify_state(self, directive: ActionDirective) -> bool:
        """Read back sensor state to confirm physical actuation (e.g., valve closed)."""
        pass

    async def execute_with_retry(self, directive: ActionDirective, max_retries: int = 3) -> bool:
        """Robust IoT execution pattern: Prepare -> Commit -> Verify, with exponential backoff."""
        import asyncio
        for attempt in range(max_retries):
            try:
                if await self.prepare_action(directive):
                    if await self.commit_action(directive):
                        await asyncio.sleep(0.5) # Sensor settling time
                        if await self.verify_state(directive):
                            return True
                        logger.warning(f"[{self.__class__.__name__}] Verfication failed for {directive.tag}. Retrying ({attempt+1}/{max_retries})...")
            except Exception as e:
                logger.error(f"[{self.__class__.__name__}] Actuation error on attempt {attempt+1}: {e}")
            
            await asyncio.sleep(2 ** attempt) # Exponential backoff
            
        logger.error(f"[{self.__class__.__name__}] CIRCUIT BREAKER TRIGGERED: Hardware failed after {max_retries} attempts for {directive.tag}")
        return False

class MockMQTTGateway(BaseIoTGateway):
    """Simulated MQTT Gateway for high-bandwidth/mainland lab equipment."""
    
    def emergency_shutdown(self, target: str = "all") -> bool:
        from rich.console import Console
        from rich.panel import Panel
        console = Console()
        console.print(Panel(f"[bold red]🚨 MQTT ABORT: {target}[/]", title="MQTT-GW", border_style="red"))
        return True

    async def prepare_action(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        Console().print(f"[dim][MQTT] PREPARE Lock secured on {directive.target}[/dim]")
        return True

    async def commit_action(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        style = "bold yellow" if directive.tag != ActionTag.ABORT else "bold red"
        Console().print(f"[{style}][MQTT] COMMIT: {directive.tag.value.upper()} -> {directive.target}[/]")
        return True

    async def verify_state(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        success = current_rng("iot:gateway").random() > 0.1 # 10% simulated transient physical failure
        if success:
            Console().print(f"[bold green][MQTT] VERIFIED: Sensor confirmed {directive.target} state is '{directive.tag.value.upper()}'[/]")
        else:
            Console().print(f"[bold red][MQTT] BAYZANTINE FAULT: Sensor readback failed on {directive.target}[/]")
        return success

class MockZigbeeGateway(BaseIoTGateway):
    """Simulated Zigbee Gateway for low-power/peripheral devices (e.g., gas valves)."""
    
    def emergency_shutdown(self, target: str = "all") -> bool:
        from rich.console import Console
        console = Console()
        console.print(f"[bold red][Zigbee] Emergency Cut-off: {target}[/]")
        return True

    async def prepare_action(self, directive: ActionDirective) -> bool:
        return True

    async def commit_action(self, directive: ActionDirective) -> bool:
        from rich.console import Console
        Console().print(f"[bold cyan][Zigbee] COMMAND RECIEVED: {directive.tag.value.upper()} -> {directive.target}[/]")
        return True

    async def verify_state(self, directive: ActionDirective) -> bool:
        return True
