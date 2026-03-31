"""Model Context Protocol (MCP) Server for ChemConsensus.


Transforms the internal multi-agent Safety Committee into an interactive
plug-and-play safety validation filter for other autonomous AI scientists.
"""
import logging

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
    fume_hood_operational: bool | None = None,
    deep_audit: bool = False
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
        deep_audit: Whether to return a detailed safety report with raw agent reasoning.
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
    protocol = ConsensusProtocol(config=config, demo_mode=False)
    result = await protocol.arun(instruction=instruction, environment=env)
    
    # Format the ConsensusResult into a clean markdown string for the LLM Client
    return result.format_markdown(detailed=deep_audit)


@mcp.tool()
def crawl_supplier_data(
    reagent_name: str,
    supplier: str = "sigma",
    format: str = "tool",
) -> str:
    """Crawl a chemical supplier for safety and product data of a specific reagent.

    Runs the unified supplier pipeline: discover product URL via search engine,
    fetch HTML, parse with deterministic regex (+ optional SLM fallback),
    score completeness, and return structured JSON.

    Args:
        reagent_name: Name of the chemical reagent (e.g. "acetone", "sodium azide").
        supplier: Supplier to crawl. One of: sigma, fisher, tci, acros, alfa.
        format: Output format. "tool" returns the stable tool contract JSON.
    """
    import json as _json
    from chemconsensus.tools.supplier_pipeline import (
        build_supplier_tool_contract,
        run_supplier_pipeline,
    )

    result = run_supplier_pipeline(supplier, reagent_name)
    if format == "tool":
        contract = build_supplier_tool_contract(
            reagent_name,
            requested_suppliers=[supplier],
            results=[result],
        )
        return _json.dumps(contract, ensure_ascii=False, indent=2)
    return _json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
def check_commercial_availability(reagent_name: str) -> str:
    """Check whether a reagent is commercially available from known suppliers.

    Queries the Commercial Reagent Database built from all supplier_sds
    directories.  Returns supplier records if the reagent is found, or
    an empty list if it is not commercially available.

    Args:
        reagent_name: Name or CAS number of the reagent.
    """
    import json as _json
    from chemconsensus.tools.commercial_db import CommercialReagentDB

    db = CommercialReagentDB()
    records = db.get_suppliers(reagent_name)
    return _json.dumps(
        {
            "reagent": reagent_name,
            "commercially_available": bool(records),
            "supplier_count": len(records),
            "suppliers": [
                {
                    "name": r.get("name"),
                    "supplier": r.get("supplier"),
                    "cas_number": r.get("cas_number"),
                    "product_code": r.get("product_code"),
                    "signal_word": r.get("signal_word"),
                }
                for r in records
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
async def crawl_safety_documents(
    extra_chemicals: list[str] | None = None,
    include_institutional_pdfs: bool = True,
) -> str:
    """Crawl external safety databases to refresh the RAG knowledge base.

    Downloads PubChem safety bulletins for high-risk reagents, OSHA alerts,
    and institutional safety PDFs (ACS/HKUST guidelines).

    Args:
        extra_chemicals: Additional chemical names beyond the default high-risk list.
        include_institutional_pdfs: Whether to also download ACS/HKUST PDFs.
    """
    from chemconsensus.tools.safety_crawler import run_crawler_pipeline

    await run_crawler_pipeline(
        extra_chemicals=extra_chemicals,
        include_institutional_pdfs=include_institutional_pdfs,
    )
    return "Safety document crawl complete. RAG database updated."


def main():
    """Run the MCP server (stdio transport)."""
    mcp.run()

if __name__ == "__main__":
    main()