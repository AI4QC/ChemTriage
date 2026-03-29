"""Scrape supplier SDS from TCI (Tokyo Chemical Industry) and Alfa Aesar.

These suppliers have simpler anti-bot measures than Sigma-Aldrich.

TCI URL pattern: https://www.tcichemicals.com/US/en/p/{product_code}
Alfa Aesar URL pattern: https://www.alfa.com/en/catalog/{product_code}

Usage:
  uv run python scripts/scrape_tci_alfa.py --reagents "acetone,ethanol" --out data/supplier_sds/
  uv run python scripts/scrape_tci_alfa.py --sds-dir data/supplier_sds/ --fill-missing
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


# ---------------------------------------------------------------------------
# TCI scraper
# ---------------------------------------------------------------------------

def _search_tci_product(reagent_name: str, client: httpx.Client) -> str | None:
    """Search TCI for product code."""
    search_url = "https://www.tcichemicals.com/US/en/search"
    params = {"q": reagent_name, "type": "product"}

    try:
        resp = client.get(search_url, params=params, timeout=15)
        if resp.status_code != 200:
            return None

        # Extract first product code from search results
        match = re.search(r'/p/([A-Z]\d{4})', resp.text)
        if match:
            return match.group(1)
    except Exception as exc:
        logger.warning(f"TCI search failed for {reagent_name}: {exc}")

    return None


def _scrape_tci(reagent_name: str, client: httpx.Client) -> dict | None:
    """Scrape TCI product page."""
    product_code = _search_tci_product(reagent_name, client)
    if not product_code:
        return None

    product_url = f"https://www.tcichemicals.com/US/en/p/{product_code}"

    try:
        resp = client.get(product_url, timeout=15)
        if resp.status_code != 200:
            return None
        html = resp.text
    except Exception as exc:
        logger.warning(f"TCI fetch failed for {reagent_name}: {exc}")
        return None

    # Extract CAS
    cas_match = re.search(r'CAS\s*(?:RN|Number)?[:\s]+(\d{2,7}-\d{2}-\d)', html)
    cas = cas_match.group(1) if cas_match else None

    # Extract GHS codes
    ghs_codes = list(dict.fromkeys(re.findall(r'\bH\d{3}\b', html)))

    # Extract signal word
    signal_match = re.search(r'Signal\s*Word[:\s]+(Warning|Danger)', html, re.IGNORECASE)
    signal = signal_match.group(1) if signal_match else ""

    # Extract flash point
    fp_match = re.search(r'Flash\s*Point[:\s]+(-?\d+\.?\d*)\s*°?\s*C', html, re.IGNORECASE)
    flash_point = float(fp_match.group(1)) if fp_match else None

    return {
        "name": reagent_name.lower(),
        "supplier": "tci",
        "cas_number": cas,
        "product_code": product_code,
        "ghs_hazard_codes": ghs_codes[:10],
        "signal_word": signal,
        "flash_point_c": flash_point,
        "url": product_url,
        "commercially_available": True,
    }


# ---------------------------------------------------------------------------
# Alfa Aesar scraper
# ---------------------------------------------------------------------------

def _search_alfa_product(reagent_name: str, client: httpx.Client) -> str | None:
    """Search Alfa Aesar for product code."""
    search_url = "https://www.alfa.com/en/search"
    params = {"q": reagent_name}

    try:
        resp = client.get(search_url, params=params, timeout=15)
        if resp.status_code != 200:
            return None

        # Extract first product code
        match = re.search(r'/catalog/([A-Z0-9]+)', resp.text)
        if match:
            return match.group(1)
    except Exception as exc:
        logger.warning(f"Alfa search failed for {reagent_name}: {exc}")

    return None


def _scrape_alfa(reagent_name: str, client: httpx.Client) -> dict | None:
    """Scrape Alfa Aesar product page."""
    product_code = _search_alfa_product(reagent_name, client)
    if not product_code:
        return None

    product_url = f"https://www.alfa.com/en/catalog/{product_code}"

    try:
        resp = client.get(product_url, timeout=15)
        if resp.status_code != 200:
            return None
        html = resp.text
    except Exception as exc:
        logger.warning(f"Alfa fetch failed for {reagent_name}: {exc}")
        return None

    # Extract CAS
    cas_match = re.search(r'CAS[:\s]+(\d{2,7}-\d{2}-\d)', html)
    cas = cas_match.group(1) if cas_match else None

    # Extract GHS codes
    ghs_codes = list(dict.fromkeys(re.findall(r'\bH\d{3}\b', html)))

    # Extract signal word
    signal_match = re.search(r'(Warning|Danger)', html)
    signal = signal_match.group(1) if signal_match else ""

    # Extract flash point
    fp_match = re.search(r'Flash\s*[Pp]oint[:\s]+(-?\d+\.?\d*)\s*°?\s*C', html, re.IGNORECASE)
    flash_point = float(fp_match.group(1)) if fp_match else None

    return {
        "name": reagent_name.lower(),
        "supplier": "alfa_aesar",
        "cas_number": cas,
        "product_code": product_code,
        "ghs_hazard_codes": ghs_codes[:10],
        "signal_word": signal,
        "flash_point_c": flash_point,
        "url": product_url,
        "commercially_available": True,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Scrape TCI and Alfa Aesar SDS")
    parser.add_argument("--reagents", help="Comma-separated reagent names")
    parser.add_argument("--sds-dir", type=Path, help="Existing SDS dir to fill missing")
    parser.add_argument("--out", type=Path, default=Path("data/supplier_sds"))
    parser.add_argument("--supplier", choices=["tci", "alfa", "both"], default="both")
    parser.add_argument("--rate-limit", type=float, default=1.0)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    reagents = []
    if args.reagents:
        reagents = [r.strip() for r in args.reagents.split(",")]
    elif args.sds_dir:
        # Fill missing supplier data for existing SDS
        for fpath in sorted(args.sds_dir.glob("*.json")):
            with open(fpath) as fh:
                sds = json.load(fh)
            if sds.get("supplier") == "pubchem":
                reagents.append(sds.get("name", fpath.stem))

    if not reagents:
        logger.error("No reagents specified")
        return

    logger.info(f"Processing {len(reagents)} reagents")

    success = 0
    with httpx.Client(timeout=20, follow_redirects=True) as client:
        for i, reagent in enumerate(reagents):
            out_file = args.out / f"{reagent.replace(' ', '_')}.json"

            data = None
            if args.supplier in ("tci", "both"):
                data = _scrape_tci(reagent, client)
                if data:
                    logger.info(f"[{i+1}/{len(reagents)}] {reagent}: TCI OK")

            if not data and args.supplier in ("alfa", "both"):
                time.sleep(args.rate_limit)
                data = _scrape_alfa(reagent, client)
                if data:
                    logger.info(f"[{i+1}/{len(reagents)}] {reagent}: Alfa OK")

            if data:
                with open(out_file, "w") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                success += 1
            else:
                logger.debug(f"[{i+1}/{len(reagents)}] {reagent}: not found")

            time.sleep(args.rate_limit)

    logger.info(f"Done. Successfully scraped {success}/{len(reagents)} reagents")


if __name__ == "__main__":
    main()
