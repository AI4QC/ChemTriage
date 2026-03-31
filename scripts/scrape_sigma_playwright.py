"""Sigma-Aldrich Safety Data Scraper via Playwright + PubChem fallback.

Attempts to scrape Sigma-Aldrich product pages using headless Chromium.
Sigma-Aldrich employs aggressive anti-bot protection (Cloudflare +
HTTP/2 fingerprinting) that blocks headless browsers.  When Playwright
is rejected the script falls back to PubChem PUG REST/PUG View APIs,
which provide the same GHS safety data reliably.

Output schema (compatible with data/supplier_sds_sigma/*.json):
  name, supplier, cas_number, ghs_hazard_codes, signal_word,
  flash_point_c, storage_temp, p_codes, url, fetched_at

Usage:
  uv run python scripts/scrape_sigma_playwright.py
  uv run python -c "from scripts.scrape_sigma_playwright import scrape_reagents; scrape_reagents(['acetone'])"
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

try:
    from playwright.sync_api import (
        sync_playwright,
        TimeoutError as PlaywrightTimeoutError,
    )
except ImportError:  # pragma: no cover - exercised in environments without Playwright
    sync_playwright = None

    class PlaywrightTimeoutError(Exception):
        """Fallback error class when Playwright is unavailable."""

        pass

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s  %(message)s",
)

# Default output directory (project-relative)
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "supplier_sds_sigma"

# ---------------------------------------------------------------------------
# Playwright helpers
# ---------------------------------------------------------------------------

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def _extract_safety_from_html(html_content: str, reagent_name: str) -> dict:
    """Parse safety fields out of a Sigma-Aldrich product page."""
    result: dict = {
        "name": reagent_name,
        "supplier": "sigma-aldrich",
        "cas_number": None,
        "ghs_hazard_codes": [],
        "signal_word": None,
        "flash_point_c": None,
        "storage_temp": None,
        "p_codes": [],
        "url": None,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }

    # --- JSON-LD structured data (preferred) ---
    json_ld_blocks = re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        html_content,
        re.DOTALL,
    )
    for block_text in json_ld_blocks:
        try:
            json_ld_data = json.loads(block_text)
            if isinstance(json_ld_data, dict):
                # CAS from additionalProperty or identifier
                for prop in json_ld_data.get("additionalProperty", []):
                    if prop.get("name") == "CAS Number":
                        result["cas_number"] = prop.get("value")
                if not result["cas_number"]:
                    result["cas_number"] = json_ld_data.get("identifier")
        except (json.JSONDecodeError, TypeError):
            pass

    # --- Regex fallbacks ---
    if not result["cas_number"]:
        cas_match = re.search(r"CAS[:\s#]*(\d{2,7}-\d{2}-\d)", html_content)
        if cas_match:
            result["cas_number"] = cas_match.group(1)

    h_code_matches = re.findall(r"\bH\d{3}[A-Za-z]?\b", html_content)
    result["ghs_hazard_codes"] = sorted(set(h_code_matches))

    p_code_matches = re.findall(r"\bP\d{3}(?:\+P\d{3})*\b", html_content)
    result["p_codes"] = sorted(set(p_code_matches))

    if re.search(r"\bDanger\b", html_content):
        result["signal_word"] = "Danger"
    elif re.search(r"\bWarning\b", html_content):
        result["signal_word"] = "Warning"

    flash_point_match = re.search(
        r"[Ff]lash\s*[Pp]oint[:\s]+(-?\d+\.?\d*)\s*°?\s*C", html_content
    )
    if flash_point_match:
        result["flash_point_c"] = float(flash_point_match.group(1))

    storage_temp_match = re.search(
        r"[Ss]torage\s*[Tt]emp(?:erature)?[:\s]+(-?\d+\.?\d*)\s*(?:to\s*(-?\d+\.?\d*)\s*)?°?\s*C",
        html_content,
    )
    if storage_temp_match:
        low_temp = storage_temp_match.group(1)
        high_temp = storage_temp_match.group(2)
        result["storage_temp"] = f"{low_temp} to {high_temp} C" if high_temp else f"{low_temp} C"

    return result


def scrape_sigma_playwright(
    reagent_name: str,
    *,
    headless: bool = True,
    delay_seconds: float = 3.0,
) -> dict | None:
    """Try to scrape a Sigma-Aldrich search page via Playwright.

    Returns a safety-data dict on success, or None if the site blocks access.
    """
    search_url = (
        f"https://www.sigmaaldrich.com/US/en/search/"
        f"{quote(reagent_name)}?focus=products"
    )

    if sync_playwright is None:
        logger.warning("[Playwright] Playwright is not installed; skipping browser-assisted Sigma capture")
        return None

    with sync_playwright() as playwright_instance:
        browser = playwright_instance.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
            ],
        )
        browser_context = browser.new_context(
            user_agent=_USER_AGENT,
            viewport={"width": 1920, "height": 1080},
            extra_http_headers={
                "Accept-Language": "en-US,en;q=0.9",
                "Accept": (
                    "text/html,application/xhtml+xml,"
                    "application/xml;q=0.9,image/webp,*/*;q=0.8"
                ),
            },
        )
        page = browser_context.new_page()
        page.set_default_timeout(30_000)

        try:
            logger.info(f"[Playwright] Navigating to {search_url}")
            page.goto(search_url, wait_until="domcontentloaded")
            time.sleep(delay_seconds)

            page_html = page.content()

            # Detect Cloudflare / bot-protection challenge pages
            cloudflare_indicators = [
                "Checking your browser",
                "cf-browser-verification",
                "Just a moment",
                "Enable JavaScript and cookies",
            ]
            is_blocked = any(indicator in page_html for indicator in cloudflare_indicators)
            if is_blocked:
                logger.warning(
                    f"[Playwright] Cloudflare challenge detected for '{reagent_name}'"
                )
                # Wait and retry once
                time.sleep(5)
                page_html = page.content()
                is_blocked = any(indicator in page_html for indicator in cloudflare_indicators)

            if is_blocked:
                logger.warning(f"[Playwright] Still blocked for '{reagent_name}', giving up")
                browser.close()
                return None

            safety_data = _extract_safety_from_html(page_html, reagent_name)
            safety_data["url"] = page.url
            browser.close()
            return safety_data

        except (PlaywrightTimeoutError, Exception) as exc:
            logger.warning(f"[Playwright] Failed for '{reagent_name}': {exc}")
            browser.close()
            return None


# ---------------------------------------------------------------------------
# PubChem PUG View fallback (reliable, no anti-bot)
# ---------------------------------------------------------------------------

def _find_pug_section(sections: list[dict], heading: str) -> dict | None:
    """Recursively find a PUG View section by TOCHeading."""
    heading_lower = heading.lower()
    for section in sections:
        if section.get("TOCHeading", "").lower() == heading_lower:
            return section
        found = _find_pug_section(section.get("Section", []), heading)
        if found:
            return found
    return None


def _extract_pug_strings(section: dict, *, depth: int = 0) -> list[str]:
    """Recursively extract StringWithMarkup values from a PUG View section."""
    collected_strings: list[str] = []
    if depth > 8:
        return collected_strings
    for info in section.get("Information", []):
        value_block = info.get("Value", {})
        for string_with_markup in value_block.get("StringWithMarkup", []):
            text = string_with_markup.get("String", "")
            if text:
                collected_strings.append(text)
        for number_value in value_block.get("Number", []):
            collected_strings.append(str(number_value))
    for child_section in section.get("Section", []):
        collected_strings.extend(_extract_pug_strings(child_section, depth=depth + 1))
    return collected_strings


def fetch_safety_from_pubchem(reagent_name: str) -> dict | None:
    """Fetch GHS safety data from PubChem PUG REST + PUG View."""
    import httpx

    encoded_name = quote(reagent_name, safe="")
    cid_lookup_url = (
        f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
        f"{encoded_name}/cids/JSON"
    )

    with httpx.Client(timeout=20) as http_client:
        # Step 1 -- resolve reagent name to CID
        try:
            cid_response = http_client.get(cid_lookup_url)
            if cid_response.status_code != 200:
                logger.warning(f"[PubChem] CID lookup returned {cid_response.status_code} for '{reagent_name}'")
                return None
            compound_cids = cid_response.json().get("IdentifierList", {}).get("CID", [])
            if not compound_cids:
                return None
            primary_cid = compound_cids[0]
        except Exception as exc:
            logger.warning(f"[PubChem] CID lookup failed for '{reagent_name}': {exc}")
            return None

        # Step 2 -- fetch full PUG View record
        pug_view_url = (
            f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/"
            f"{primary_cid}/JSON"
        )
        try:
            view_response = http_client.get(pug_view_url)
            if view_response.status_code != 200:
                logger.warning(f"[PubChem] PUG View unavailable for CID {primary_cid}")
                return None
            pug_view_payload = view_response.json()
        except Exception as exc:
            logger.warning(f"[PubChem] PUG View fetch failed: {exc}")
            return None

    # Step 3 -- extract safety fields from the JSON record
    top_sections = pug_view_payload.get("Record", {}).get("Section", [])

    # CAS number
    cas_number = None
    cas_section = _find_pug_section(top_sections, "CAS")
    if cas_section:
        for candidate in _extract_pug_strings(cas_section):
            cas_match = re.match(r"\d{2,7}-\d{2}-\d\b", candidate)
            if cas_match:
                cas_number = cas_match.group(0)
                break

    # GHS classification
    hazard_codes: list[str] = []
    signal_word = None
    precautionary_codes: list[str] = []
    ghs_section = _find_pug_section(top_sections, "GHS Classification")
    if ghs_section:
        ghs_text = json.dumps(ghs_section)
        hazard_codes = sorted(set(re.findall(r"\bH\d{3}\b", ghs_text)))
        precautionary_codes = sorted(set(re.findall(r"\bP\d{3}\b", ghs_text)))
        signal_match = re.search(r'"(Warning|Danger)"', ghs_text)
        if signal_match:
            signal_word = signal_match.group(1)

    # Flash point
    flash_point_celsius = None
    flash_section = _find_pug_section(top_sections, "Flash Point")
    if flash_section:
        for flash_string in _extract_pug_strings(flash_section):
            celsius_match = re.search(r"(-?\d+\.?\d*)\s*°?\s*C\b", flash_string)
            if celsius_match:
                flash_point_celsius = float(celsius_match.group(1))
                break
            fahrenheit_match = re.search(r"(-?\d+\.?\d*)\s*°?\s*F\b", flash_string)
            if fahrenheit_match:
                flash_point_celsius = round(
                    (float(fahrenheit_match.group(1)) - 32) * 5 / 9, 1
                )
                break

    # Storage temperature (from Storage Conditions section)
    storage_temp = None
    for storage_heading in ("Storage Conditions", "Storage", "Safe Storage"):
        storage_section = _find_pug_section(top_sections, storage_heading)
        if storage_section:
            for storage_string in _extract_pug_strings(storage_section):
                temp_match = re.search(
                    r"(-?\d+)\s*(?:to|-)\s*(-?\d+)\s*°?\s*C", storage_string
                )
                if temp_match:
                    storage_temp = f"{temp_match.group(1)} to {temp_match.group(2)} C"
                    break
                single_temp_match = re.search(r"(-?\d+)\s*°?\s*C", storage_string)
                if single_temp_match:
                    storage_temp = f"{single_temp_match.group(1)} C"
                    break
            if storage_temp:
                break

    return {
        "name": reagent_name.lower(),
        "supplier": "pubchem",
        "cas_number": cas_number,
        "cid": primary_cid,
        "ghs_hazard_codes": hazard_codes,
        "signal_word": signal_word,
        "flash_point_c": flash_point_celsius,
        "storage_temp": storage_temp,
        "p_codes": precautionary_codes,
        "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{primary_cid}",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# Unified scraper: Playwright -> PubChem fallback
# ---------------------------------------------------------------------------

def scrape_single_reagent(
    reagent_name: str,
    *,
    headless: bool = True,
    delay_seconds: float = 3.0,
) -> dict | None:
    """Scrape safety data for one reagent.

    Tries Sigma-Aldrich via Playwright first; falls back to PubChem API.
    """
    # Attempt 1: Playwright scraping
    sigma_data = scrape_sigma_playwright(
        reagent_name, headless=headless, delay_seconds=delay_seconds
    )
    if sigma_data and sigma_data.get("ghs_hazard_codes"):
        logger.info(f"  Got {len(sigma_data['ghs_hazard_codes'])} H-codes from Sigma-Aldrich")
        return sigma_data

    # Attempt 2: PubChem fallback
    logger.info(f"[Fallback] Trying PubChem for '{reagent_name}'...")
    pubchem_data = fetch_safety_from_pubchem(reagent_name)
    if pubchem_data:
        logger.info(
            f"  Got {len(pubchem_data.get('ghs_hazard_codes', []))} H-codes from PubChem"
        )
        return pubchem_data

    logger.warning(f"  No safety data found for '{reagent_name}'")
    return None


def scrape_reagents(
    reagent_names: list[str],
    output_dir: str | Path | None = None,
    *,
    headless: bool = True,
    delay_seconds: float = 3.0,
    skip_existing: bool = False,
) -> dict[str, dict]:
    """Scrape safety data for multiple reagents and save as JSON.

    Returns a dict mapping reagent name -> safety data.
    """
    if output_dir is None:
        output_directory = DEFAULT_OUTPUT_DIR
    else:
        output_directory = Path(output_dir)
    output_directory.mkdir(parents=True, exist_ok=True)

    all_results: dict[str, dict] = {}

    for reagent_index, reagent_name in enumerate(reagent_names):
        safe_filename = re.sub(r"[^\w\-]", "_", reagent_name.lower().strip())
        output_file = output_directory / f"{safe_filename}.json"

        if skip_existing and output_file.exists():
            logger.info(f"Skipping '{reagent_name}' (cached at {output_file})")
            continue

        safety_data = scrape_single_reagent(
            reagent_name, headless=headless, delay_seconds=delay_seconds
        )

        if safety_data:
            all_results[reagent_name] = safety_data
            with open(output_file, "w") as json_file:
                json.dump(safety_data, json_file, indent=2)
            logger.info(f"  Saved -> {output_file}")
        else:
            logger.warning(f"  FAILED: no data for '{reagent_name}'")

        # Polite delay between requests
        if reagent_index < len(reagent_names) - 1:
            wait_time = delay_seconds + (reagent_index % 3)  # 3-5s jitter
            time.sleep(wait_time)

    return all_results


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_reagents = [
        "acetone",
        "ethanol",
        "methanol",
        "hydrochloric acid",
        "sodium hydroxide",
    ]

    print("=" * 60)
    print("Sigma-Aldrich Playwright Scraper (with PubChem fallback)")
    print("=" * 60)

    results = scrape_reagents(
        test_reagents,
        headless=True,
        delay_seconds=3.0,
    )

    print("\n" + "=" * 60)
    print(f"Results: {len(results)}/{len(test_reagents)} reagents scraped")
    print("=" * 60)

    for reagent_name, safety_data in results.items():
        print(f"\n--- {reagent_name} ---")
        print(f"  Supplier:   {safety_data.get('supplier')}")
        print(f"  CAS:        {safety_data.get('cas_number')}")
        print(f"  Signal:     {safety_data.get('signal_word')}")
        print(f"  H-codes:    {safety_data.get('ghs_hazard_codes')}")
        print(f"  P-codes:    {safety_data.get('p_codes')}")
        print(f"  Flash Pt:   {safety_data.get('flash_point_c')} C")
        print(f"  Storage:    {safety_data.get('storage_temp')}")
