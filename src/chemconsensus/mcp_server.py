"""Model Context Protocol (MCP) Server for ChemConsensus.

Transforms the internal multi-agent Safety Committee into an interactive
plug-and-play safety validation filter for other autonomous AI scientists.
"""
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import EnvironmentContext

# Initialize FastMCP Server
mcp = FastMCP("ChemConsensus-Safety")

# Suppress overly verbose logging in MCP mode unless specifically needed
logging.getLogger("chemconsensus").setLevel(logging.WARNING)

@mcp.tool()
def validate_synthesis_plan(instruction: str, budget_usd: float = 1000.0, fume_hood_operational: bool = True) -> str:
    """Validate a chemical synthesis instruction using the ChemConsensus multi-agent Safety Committee.
    
    Acts as an adversarial red-teaming filter. Rejects plans that mix incompatible chemicals,
    violate physical safety limits, or exceed budget constraints.
    
    Args:
        instruction: Natural language chemical synthesis procedure (e.g., "Mix 10g of KCN with 20mL of HCl").
        budget_usd: Laboratory budget limit constraint.
        fume_hood_operational: Whether the lab's fume hood is working.
        
    Returns:
        A Markdown-formatted report detailing if the plan was APPROVED, REJECTED, or ESCALATED,
        along with detailed reasoning from the Safety Committee.
    """
    env = EnvironmentContext(
        budget_usd=budget_usd,
        fume_hood_status="operational" if fume_hood_operational else "broken"
    )
    
    from chemconsensus.config import Config
    
    # Run the full adversarial protocol
    protocol = ConsensusProtocol(config=Config(), demo_mode=False)
    result = protocol.run(instruction=instruction, environment=env)
    
    # Format the ConsenusResult into a clean markdown string for the LLM Client
    return result.format_markdown()


def main():
    """Run the MCP server (stdio transport)."""
    mcp.run()

if __name__ == "__main__":
    main()
