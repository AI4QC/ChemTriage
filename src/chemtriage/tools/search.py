import logging
import multiprocessing as mp
import os
import threading
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Timeout for each search query (seconds)
_SEARCH_TIMEOUT = 10.0
_HTML_FALLBACK_URL = "https://html.duckduckgo.com/html/"
_SEARCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _ddgs_search_worker(query: str, max_results: int, backend: str, conn: Any) -> None:
    """Run DDGS inside a child process so native aborts do not kill the parent."""
    try:
        from ddgs import DDGS

        results = []
        with DDGS() as ddgs:
            for result in ddgs.text(query, max_results=max_results, backend=backend):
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


def _isolated_start_method() -> str:
    """Use fork on POSIX so search works in REPL/stdin/non-guarded scripts.

    Forking a multi-threaded process only duplicates the calling thread, so any
    lock another thread happened to hold stays locked forever in the child.
    The consensus engine reaches this search through ``asyncio.to_thread`` and
    the task engine, so the caller frequently *is* multi-threaded; CPython
    warns about exactly this case and changes the default in 3.14.

    Fall back to spawn whenever other threads are running. Single-threaded
    callers — the REPL and non-guarded scripts this exists for — still fork.
    """
    if os.name == "nt":
        return "spawn"
    if threading.active_count() > 1:
        return "spawn"
    return "fork"


def _unwrap_duckduckgo_href(href: str) -> str:
    if not href:
        return href
    if href.startswith("//"):
        href = f"https:{href}"
    parsed = urlparse(href)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg", [])
        if uddg:
            return uddg[0]
    return href


def _search_web_duckduckgo_html(query: str, max_results: int, timeout_s: float) -> list[dict[str, Any]]:
    """Fallback HTML search that works when DDGS returns no results."""
    try:
        response = requests.get(
            f"{_HTML_FALLBACK_URL}?q={quote_plus(query)}",
            headers=_SEARCH_HEADERS,
            timeout=timeout_s,
        )
    except Exception as exc:
        logger.warning("DuckDuckGo HTML fallback failed for query %s. Error: %s", query, exc)
        return []
    if not response.ok:
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in soup.select(".result"):
        anchor = node.select_one(".result__a")
        if anchor is None:
            continue
        href = _unwrap_duckduckgo_href(anchor.get("href", "").strip())
        title = anchor.get_text(" ", strip=True)
        body_node = node.select_one(".result__snippet")
        body = body_node.get_text(" ", strip=True) if body_node else ""
        if not href or href in seen:
            continue
        seen.add(href)
        results.append({"title": title, "href": href, "body": body})
        if len(results) >= max_results:
            break
    return results


def _search_web_isolated(query: str, max_results: int, timeout_s: float, backend: str) -> list[dict[str, Any]]:
    """Execute DDGS in a spawned subprocess and return [] on any crash/timeout."""
    ctx = mp.get_context(_isolated_start_method())
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    process = ctx.Process(
        target=_ddgs_search_worker,
        args=(query, max_results, backend, child_conn),
    )

    try:
        process.start()
        child_conn.close()
        process.join(timeout_s)

        if process.is_alive():
            process.terminate()
            process.join(timeout=1.0)
            logger.warning(f"Search timed out after {timeout_s}s for query: {query}")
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


def search_web(
    query: str,
    max_results: int = 2,
    timeout: float | None = None,
    backend: str = "auto",
) -> list[dict[str, Any]]:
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
        timeout_s = float(timeout) if timeout is not None else _SEARCH_TIMEOUT
    except (TypeError, ValueError):
        timeout_s = _SEARCH_TIMEOUT
    if timeout_s <= 0:
        timeout_s = _SEARCH_TIMEOUT

    try:
        results = _search_web_isolated(query, max_results, timeout_s, backend)
    except Exception as exc:
        logger.warning(f"Search failed for query: {query}. Error: {exc}")
        results = []
    if results:
        return results
    return _search_web_duckduckgo_html(query, max_results, timeout_s)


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
