import logging
from chemconsensus import constants
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any

from ddgs import DDGS

logger = logging.getLogger(__name__)

# Timeout for each search query (seconds)
_SEARCH_TIMEOUT = constants.SEARCH_DEFAULT_TIMEOUT


def search_web(query: str, max_results: int = constants.SEARCH_MAX_RESULTS) -> list[dict[str, Any]]:
    """Perform a web search using DuckDuckGo with a timeout.

    Args:
        query: The search query string.
        max_results: Maximum number of results to return.
        iterations: Number of search iterations to perform (currently unused, but for future expansion).

    Returns:
        A list of dictionaries containing 'title', 'href', and 'body' (snippet).
    """
    def _do_search() -> list[dict[str, Any]]:
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append(r)
        return results

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_do_search)
            return future.result(timeout=_SEARCH_TIMEOUT)
    except FuturesTimeoutError:
        logger.warning("Web search timed out after %ds for query %r", _SEARCH_TIMEOUT, query)
        return []
    except Exception as exc:
        logger.warning("Web search failed for query %r: %s", query, exc)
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
