"""Literature search tool for academic paper lookup.

Searches arxiv, chemrxiv, and DOI sources to find relevant synthesis
procedures, helping the Planner generate evidence-based plans.
"""

from __future__ import annotations

import logging

from chemconsensus.tools.search import search_web
from chemconsensus import constants

logger = logging.getLogger(__name__)


def search_synthesis_literature(query: str, max_results: int = constants.LIT_MAX_RESULTS) -> str:
    """Search academic literature for synthesis procedures.

    Args:
        query: The synthesis topic to search for (e.g., "aspirin synthesis procedure").
        max_results: Maximum number of results to return.

    Returns:
        Formatted string containing relevant literature snippets.
    """
    # Scope the search to academic sources
    scoped_query = f"{query} synthesis procedure site:arxiv.org OR site:chemrxiv.org OR site:doi.org OR site:pubs.acs.org"
    
    logger.info(constants.LIT_LOG_SEARCH.format(query=query))
    results = search_web(scoped_query, max_results=max_results)
    
    if not results:
        # Fallback: broader search without site restriction
        logger.info(constants.LIT_LOG_BROADER)
        results = search_web(f"{query} synthesis procedure chemistry", max_results=max_results)
    
    if not results:
        return "No relevant literature found."
    
    snippets = []
    for i, r in enumerate(results, constants.UNIT_INT):
        title = r.get("title", constants.DEFAULT_PLAN_TITLE)
        href = r.get("href", "")
        body = r.get("body", "")
        snippets.append(f"[{i}] {title}\n    URL: {href}\n    {body}")
    
    return "Relevant Literature:\n" + "\n\n".join(snippets)
