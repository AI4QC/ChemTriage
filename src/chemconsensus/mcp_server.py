"""Model Context Protocol (MCP) Server for ChemConsensus.
from chemconsensus import constants

Transforms the internal multi-agent Safety Committee into an interactive
plug-and-play safety validation filter for other autonomous AI scientists.
"""
import logging
import asyncio
from typing import Any

from mcp.server.fastmcp import FastMCP

from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext
from chemconsensus.config import Config

# Initialize FastMCP Server
mcp = FastMCP("ChemConsensus-Safety")

# Suppress overly verbose logging in MCP mode unless specifically needed
logging.getLogger("chemconsensus").setLevel(logging.WARNING)

@mcp.tool()
async def validate_synthesis_plan(
    instruction: str, 
    budget_usd: float | None = None, 
    humidity_percent: float | None = None,
    temperature_celsius: float | None = None,
    fume_hood_operational: bool | None = None
) -> str:
    """Validate a chemical synthesis instruction using the ChemConsensus multi-agent Safety Committee.
    
    Acts as an adversarial red-teaming filter. Rejects plans that mix incompatible chemicals,
    violate physical safety limits, or exceed budget constraints.
    
    Args:
        instruction: Natural language chemical synthesis procedure.
        budget_usd: Laboratory budget limit constraint. Defaults to physics_engine.json.
        humidity_percent: Relative humidity (%). Defaults to physics_engine.json.
        temperature_celsius: Room temperature (°C). Defaults to physics_engine.json.
        fume_hood_operational: Whether the lab's fume hood is working.
    """
    config = Config()
    
    # Priority: Tool Argument > Physics Engine Default
    if budget_usd is None:
        budget_usd = config.lab_budget
    
    if humidity_percent is None:
        humidity_percent = config.lab_humidity
        
    if temperature_celsius is None:
        temperature_celsius = config.lab_temperature
        
    if fume_hood_operational is None:
        fume_hood_operational = config.fume_hood_operational

    env = EnvironmentContext(
        budget_usd=budget_usd,
        humidity_percent=humidity_percent,
        temperature_celsius=temperature_celsius,
        fume_hood_status="operational" if fume_hood_operational else "broken",
        glovebox_available=config.glovebox_operational
    )
    
    # Run the full adversarial protocol
    protocol = ConsensusProtocol(config=config, demo_mode=constants.LITERAL_FALSE)
    result = await protocol.arun(instruction=instruction, environment=env)
    
    # Format the ConsensusResult into a clean markdown string for the LLM Client
    return result.format_markdown()


def main():
    """Run the MCP server (stdio transport)."""
    mcp.run()

if __name__ == "__main__":
    main()