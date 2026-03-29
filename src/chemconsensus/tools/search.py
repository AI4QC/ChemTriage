import logging
import multiprocessing as mp
import queue

from typing import Any

logger = logging.getLogger(__name__)

# Timeout for each search query (seconds)
_SEARCH_TIMEOUT = 10.0


def _ddgs_search_worker(query: str, max_results: int, conn: Any) -> None:
    """Run DDGS inside a child process so native aborts do not kill the parent."""
    try:
        from ddgs import DDGS

        results = []
        with DDGS() as ddgs:
            for result in ddgs.text(query, max_results=max_results):
                results.append(result)
        conn.send(("ok", results))
    except BaseException as exc:
        try:
            conn.send(("error", f"{type(exc).__name__}: {exc}"))
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _search_web_isolated(query: str, max_results: int) -> list[dict[str, Any]]:
    """Execute DDGS in a spawned subprocess and return [] on any crash/timeout."""
    ctx = mp.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    process = ctx.Process(
        target=_ddgs_search_worker,
        args=(query, max_results, child_conn),
    )

    try:
        process.start()
        child_conn.close()
        process.join(_SEARCH_TIMEOUT)

        if process.is_alive():
            process.terminate()
            process.join(timeout=1.0)
            logger.warning(f"Search timed out after {_SEARCH_TIMEOUT}s for query: {query}")
            return []

        if process.exitcode not in (0, None):
            logger.warning(
                "Search subprocess exited abnormally with code %s for query: %s",
                process.exitcode,
                query,
            )
            return []

        if not parent_conn.poll():
            logger.warning(f"Search subprocess returned no payload for query: {query}")
            return []

        status, payload = parent_conn.recv()
        if status != "ok":
            logger.warning(f"Search failed for query: {query}. Error: {payload}")
            return []
        return payload
    finally:
        try:
            parent_conn.close()
        except Exception:
            pass


def search_web(query: str, max_results: int = 2) -> list[dict[str, Any]]:
    """Perform a web search using DuckDuckGo with a timeout.

    Args:
        query: The search query string.
        max_results: Maximum number of results to return.

    Returns:
        A list of dictionaries containing 'title', 'href', and 'body' (snippet).
    """
    try:
        max_results = max(1, int(max_results))
    except (TypeError, ValueError):
        max_results = 2

    try:
        return _search_web_isolated(query, max_results)
    except Exception as exc:
        logger.warning(f"Search failed for query: {query}. Error: {exc}")
        return []


def search_reagent_price(reagent_name: str) -> str:
    """Search for the approximate market price of a reagent."""
    query = f"{reagent_name} chemical price sigma aldrich fisher scientific"
    results = search_web(query, max_results=2)
    
    if not results:
        return "Price information unavailable via web search."
        
    snippets = [f"- {r.get('title', '')}: {r.get('body', '')}" for r in results]
    return "Search Snippets:\n" + "\n".join(snippets)


def check_regulatory_status(reagent_name: str, cas_number: str = "") -> str:
    """Search for regulatory and compliance status (e.g., DEA controlled)."""
    query = f"{reagent_name} {cas_number} DEA EPA regulated controlled substance list"
    results = search_web(query, max_results=2)
    
    if not results:
        return "Regulatory information unavailable via web search."
        
    snippets = [f"- {r.get('title', '')}: {r.get('body', '')}" for r in results]
    return "Search Snippets:\n" + "\n".join(snippets)
