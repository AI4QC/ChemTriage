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
def search_commercial_database(
    query: str,
    supplier: str | None = None,
    signal_word: str | None = None,
    ghs_code: str | None = None,
) -> str:
    """Search the commercial reagent database with flexible filters.

    Supports searching by name, CAS number, supplier, hazard class,
    or free-text across all fields.  Returns matching supplier records
    with safety and commercial metadata.

    Args:
        query: Search term — reagent name, CAS number, or keyword.
        supplier: Filter by supplier name (e.g. "sigma-aldrich", "tci").
        signal_word: Filter by GHS signal word ("DANGER" or "WARNING").
        ghs_code: Filter by GHS hazard code (e.g. "H225", "H301").
    """
    import json as _json
    from chemconsensus.tools.commercial_db import CommercialReagentDB

    db = CommercialReagentDB()

    # Apply the most specific query available.
    if supplier and not query:
        records = db.query_by_supplier(supplier)
    elif signal_word or ghs_code:
        records = db.query_by_hazard(signal_word=signal_word, ghs_code=ghs_code)
        if query:
            q_lower = query.strip().lower()
            records = [
                r for r in records
                if q_lower in str(r.get("name") or "").lower()
                or q_lower in str(r.get("cas_number") or "").lower()
            ]
    else:
        records = db.search(query)

    if supplier and records:
        s_lower = supplier.strip().lower()
        records = [
            r for r in records
            if str(r.get("supplier") or r.get("_source_dir") or "").strip().lower() == s_lower
        ]

    return _json.dumps(
        {
            "query": query,
            "filters": {
                "supplier": supplier,
                "signal_word": signal_word,
                "ghs_code": ghs_code,
            },
            "result_count": len(records),
            "results": [
                {
                    "name": r.get("name"),
                    "supplier": r.get("supplier"),
                    "cas_number": r.get("cas_number"),
                    "product_code": r.get("product_code"),
                    "purity": r.get("purity"),
                    "grade": r.get("grade"),
                    "signal_word": r.get("signal_word"),
                    "ghs_hazard_codes": r.get("ghs_hazard_codes"),
                    "commercially_available": r.get("commercially_available", True),
                }
                for r in records[:50]  # Cap at 50 results.
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def compare_supplier_offers(reagent_name: str) -> str:
    """Compare commercial offers from all suppliers for a specific reagent.

    Returns a side-by-side comparison of purity, grade, pricing,
    safety classification, and completeness score across suppliers.

    Args:
        reagent_name: Name or CAS number of the reagent to compare.
    """
    import json as _json
    from chemconsensus.tools.commercial_db import CommercialReagentDB

    db = CommercialReagentDB()
    comparisons = db.compare_suppliers(reagent_name)
    return _json.dumps(
        {
            "reagent": reagent_name,
            "supplier_count": len(comparisons),
            "comparisons": comparisons,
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


@mcp.tool()
def manage_lab_inventory(
    action: str,
    name: str = "",
    quantity_g: float = 0.0,
    location: str = "",
    purity: str = "",
    hazard_class: str | None = None,
    supplier: str | None = None,
    purpose: str = "",
) -> str:
    """Manage the lab reagent inventory (add, remove, consume, check, list).

    Actions:
      - "add": Add or update an item. Requires name, quantity_g, location, purity.
      - "remove": Remove an item by name.
      - "check": Check if a reagent is in stock.
      - "consume": Record usage of a reagent. Requires name and quantity_g.
      - "list": List all inventory items.
      - "low_stock": List items running low (< 10g).
      - "summary": Show inventory statistics.

    Args:
        action: One of "add", "remove", "check", "consume", "list", "low_stock", "summary".
        name: Reagent name (required for add/remove/check/consume).
        quantity_g: Amount in grams (for add/consume).
        location: Storage location (for add).
        purity: Purity grade (for add).
        hazard_class: Hazard classification (for add).
        supplier: Supplier name (for add).
        purpose: Reason for consumption (for consume).
    """
    import json as _json
    from chemconsensus.tools.inventory import LabInventory

    inv = LabInventory()

    if action == "add":
        result = inv.add_item(
            name, quantity_g=quantity_g, location=location,
            purity=purity, hazard_class=hazard_class, supplier=supplier,
        )
        return _json.dumps({"action": "add", "item": result}, ensure_ascii=False, indent=2)
    elif action == "remove":
        removed = inv.remove_item(name)
        return _json.dumps({"action": "remove", "name": name, "removed": removed})
    elif action == "check":
        item = inv.check(name)
        return _json.dumps({"action": "check", "name": name, "in_stock": item is not None, "item": item}, ensure_ascii=False, indent=2)
    elif action == "consume":
        item = inv.consume(name, quantity_g, purpose=purpose)
        return _json.dumps({"action": "consume", "name": name, "amount_g": quantity_g, "item": item}, ensure_ascii=False, indent=2)
    elif action == "list":
        items = inv.list_all()
        return _json.dumps({"action": "list", "count": len(items), "items": items}, ensure_ascii=False, indent=2)
    elif action == "low_stock":
        items = inv.list_low_stock()
        return _json.dumps({"action": "low_stock", "count": len(items), "items": items}, ensure_ascii=False, indent=2)
    elif action == "summary":
        return _json.dumps({"action": "summary", **inv.summary()}, ensure_ascii=False, indent=2)
    else:
        return _json.dumps({"error": f"Unknown action: {action}. Use add/remove/check/consume/list/low_stock/summary."})


@mcp.tool()
async def decision_cache_stats() -> str:
    """View Decision Memory Cache statistics.

    Returns counts of total, active, and expired cached committee decisions,
    broken down by decision type (approve/reject).  Useful for monitoring
    cache effectiveness and determining when to prune.
    """
    import json as _json
    from chemconsensus.consensus.decision_memory import (
        DecisionMemoryCache,
        cache_namespace_from_config,
    )

    config = Config()
    cache = DecisionMemoryCache(
        memory_dir=config.decision_memory_dir,
        enabled=config.decision_memory_enabled,
        ttl_days=config.decision_memory_ttl_days,
        namespace=cache_namespace_from_config(config),
    )
    stats = cache.stats()
    return _json.dumps(stats, ensure_ascii=False, indent=2)


@mcp.tool()
async def decision_cache_invalidate(
    plan_title: str,
    reagent_names: list[str],
    reagent_quantities: list[str],
    objective: str = "",
    safety_tier: str = "industrial",
    budget_usd: float | None = None,
    humidity_percent: float | None = None,
    temperature_celsius: float | None = None,
    fume_hood_operational: bool | None = None,
) -> str:
    """Invalidate (remove) a specific cached committee decision.

    Use this when a previously cached decision should be re-evaluated,
    e.g. after updating safety guidelines or discovering new hazard data.

    Args:
        plan_title: Title of the synthesis plan (for logging only).
        reagent_names: List of reagent names in the plan.
        reagent_quantities: List of corresponding quantities (e.g. ["10 g", "5 mL"]).
        objective: Synthesis objective text.
        safety_tier: Safety tier used ("industrial", "academic", "research").
        budget_usd: Laboratory budget used for the cached review.
        humidity_percent: Relative humidity used for the cached review.
        temperature_celsius: Room temperature used for the cached review.
        fume_hood_operational: Fume hood state used for the cached review.
    """
    import json as _json
    from chemconsensus.consensus.decision_memory import (
        DecisionMemoryCache,
        cache_namespace_from_config,
    )
    from chemconsensus.models.schemas import (
        Reagent,
        SafetyTier,
        SynthesisPlan,
        SynthesisStep,
    )

    config = Config()
    cache = DecisionMemoryCache(
        memory_dir=config.decision_memory_dir,
        enabled=config.decision_memory_enabled,
        ttl_days=config.decision_memory_ttl_days,
        namespace=cache_namespace_from_config(config),
    )

    reagents = [
        Reagent(name=n, quantity=q)
        for n, q in zip(reagent_names, reagent_quantities)
    ]
    plan = SynthesisPlan(
        title=plan_title,
        objective=objective,
        steps=[SynthesisStep(step_number=1, description="(reconstructed for invalidation)", reagents=reagents)],
        all_reagents=reagents,
    )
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
        glovebox_available=config.glovebox_operational,
        safety_tier=SafetyTier(safety_tier),
    )

    found = await cache.invalidate(plan, env)
    return _json.dumps(
        {
            "invalidated": found,
            "plan_title": plan_title,
            "reagent_count": len(reagent_names),
            "safety_tier": safety_tier,
        },
        indent=2,
    )


@mcp.tool()
async def decision_cache_prune(max_age_days: int | None = None) -> str:
    """Remove expired entries from the Decision Memory Cache.

    Frees disk space and keeps the cache lean.  By default uses the
    configured TTL; pass max_age_days to override.

    Args:
        max_age_days: Remove entries older than this many days. Defaults to config TTL.
    """
    import json as _json
    from chemconsensus.consensus.decision_memory import (
        DecisionMemoryCache,
        cache_namespace_from_config,
    )

    config = Config()
    cache = DecisionMemoryCache(
        memory_dir=config.decision_memory_dir,
        enabled=config.decision_memory_enabled,
        ttl_days=config.decision_memory_ttl_days,
        namespace=cache_namespace_from_config(config),
    )
    removed = await cache.prune(max_age_days=max_age_days)
    stats = cache.stats()
    return _json.dumps(
        {
            "pruned_entries": removed,
            "remaining": stats,
        },
        ensure_ascii=False,
        indent=2,
    )

@mcp.tool()
async def create_execution_sandbox(task_slug: str) -> str:
    """Creates a temporary full-repository Git Worktree for executing code safely.
    
    Args:
        task_slug: A unique identifier or name for the isolated execution task.
    Returns:
        The absolute path to the generated git worktree sandbox.
    """
    from chemconsensus.tools.sandbox_manager import SandboxManager, SandboxError
    try:
        manager = SandboxManager()
        path = await manager.create_sandbox(task_slug)
        return f"Sandbox created successfully at: {path}"
    except SandboxError as e:
        return f"Sandbox Creation Failed: {str(e)}"
    except Exception as e:
        return f"Error: {str(e)}"

@mcp.tool()
async def run_sandbox_script(task_slug: str, command: str, timeout: int = 30) -> str:
    """Executes a bash or python command safely confined entirely inside the sandbox worktree.
    
    Env variables like DATABASE_URL are strictly mocked to an ephemeral SQLite database to prevent
    corrupting the main pipeline workspace.
    
    Args:
        task_slug: Identifier of the created sandbox.
        command: The script or bash command to run (e.g., 'python tests/my_scraper.py').
        timeout: Execution timeout in seconds.
    """
    import json
    from chemconsensus.tools.sandbox_manager import SandboxManager, SandboxError
    try:
        manager = SandboxManager()
        res = await manager.run_sandbox_script(task_slug, command, timeout)
        return json.dumps(res, indent=2)
    except SandboxError as e:
        return f"Sandbox Execution Failed: {str(e)}"
    except Exception as e:
        return f"Error: {str(e)}"

@mcp.tool()
async def teardown_sandbox(task_slug: str) -> str:
    """Forcefully destroys the indicated git worktree and deletes its branch."""
    from chemconsensus.tools.sandbox_manager import SandboxManager
    try:
        manager = SandboxManager()
        await manager.teardown_sandbox(task_slug)
        return f"Sandbox '{task_slug}' destroyed successfully."
    except Exception as e:
        return f"Teardown Failed: {str(e)}"

def main():
    """Run the MCP server (stdio transport)."""
    mcp.run()

if __name__ == "__main__":
    main()
