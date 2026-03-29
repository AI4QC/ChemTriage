"""Scrape LD50 data from ChemIDplus (NLM Chemical Database).

ChemIDplus has more comprehensive toxicity data than PubChem for many compounds.
URL pattern: https://chem.nlm.nih.gov/chemidplus/rn/{cas_number}

Usage:
  uv run python scripts/scrape_chemidplus.py --sds-dir data/supplier_sds/ --fill-missing-ld50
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


def _fetch_chemidplus_ld50(cas: str, client: httpx.Client) -> float | None:
    """Fetch LD50 from ChemIDplus by CAS number."""
    url = f"https://chem.nlm.nih.gov/chemidplus/rn/{cas}"

    try:
        resp = client.get(url, timeout=15)
        if resp.status_code != 200:
            return None
        html = resp.text
    except Exception as exc:
        logger.warning(f"ChemIDplus fetch failed for CAS {cas}: {exc}")
        return None

    # ChemIDplus formats: "LD50 (oral, rat): 5628 mg/kg"
    patterns = [
        r'LD50[^<]{0,80}?oral[^<]{0,40}?rat[^<]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
        r'oral[^<]{0,40}?rat[^<]{0,40}?LD50[^<]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
        r'LD50[^<]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg[^<]{0,60}?oral[^<]{0,30}?rat',
    ]

    for pattern in patterns:
        matches = re.findall(pattern, html, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", ""))

    return None


def main():
    parser = argparse.ArgumentParser(description="Scrape ChemIDplus for LD50 data")
    parser.add_argument("--sds-dir", type=Path, default=Path("data/supplier_sds"))
    parser.add_argument("--fill-missing-ld50", action="store_true")
    parser.add_argument("--rate-limit", type=float, default=0.5)
    args = parser.parse_args()

    files = sorted(args.sds_dir.glob("*.json"))
    logger.info(f"Found {len(files)} SDS files")

    enriched = 0
    with httpx.Client(timeout=20, follow_redirects=True) as client:
        for i, fpath in enumerate(files):
            with open(fpath) as fh:
                sds = json.load(fh)

            if sds.get("ld50_oral_rat_mg_kg"):
                continue  # Already has LD50

            cas = sds.get("cas_number")
            if not cas:
                continue

            ld50 = _fetch_chemidplus_ld50(cas, client)
            if ld50:
                sds["ld50_oral_rat_mg_kg"] = ld50
                sds["ld50_source"] = "chemidplus"

                with open(fpath, "w") as fh:
                    json.dump(sds, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")

                enriched += 1
                logger.info(f"[{i+1}/{len(files)}] {fpath.stem}: LD50 = {ld50} mg/kg")

            time.sleep(args.rate_limit)

            if (i + 1) % 30 == 0:
                logger.info(f"Progress: {i+1}/{len(files)}, enriched: {enriched}")

    logger.info(f"Done. Added LD50 for {enriched} reagents from ChemIDplus")


if __name__ == "__main__":
    main()
