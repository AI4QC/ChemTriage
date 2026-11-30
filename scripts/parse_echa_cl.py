"""Parse ECHA C&L Inventory CSV/Excel file for EU GHS classifications.

The ECHA C&L Inventory must be manually downloaded from:
https://echa.europa.eu/information-on-chemicals/cl-inventory-database

Download the full database export (CSV or Excel format).

This script parses the file and enriches existing SDS JSON files with EU classifications.

Usage:
  uv run python scripts/parse_echa_cl.py --echa-file data/echa_cl_inventory.csv --sds-dir data/knowledge_base/supplier_sds/base/
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def parse_echa_csv(echa_file: Path) -> dict[str, dict]:
    """Parse ECHA C&L Inventory CSV into CAS-keyed dict."""
    results: dict[str, dict] = {}

    with open(echa_file, encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            cas = row.get("CAS No", "").strip()
            if not cas or cas == "-":
                continue

            # Extract GHS hazard codes
            hazard_str = row.get("Hazard Class and Category Code", "")
            ghs_codes = []
            if hazard_str:
                # Parse codes like "Acute Tox. 3 (H301)"
                import re
                ghs_codes = re.findall(r'H\d{3}', hazard_str)

            signal_word = row.get("Signal Word", "").strip()

            if cas not in results:
                results[cas] = {
                    "substance_name": row.get("Substance Name", ""),
                    "eu_ghs_codes": ghs_codes,
                    "eu_signal_word": signal_word,
                }
            else:
                # Merge codes from multiple entries
                results[cas]["eu_ghs_codes"].extend(ghs_codes)
                results[cas]["eu_ghs_codes"] = list(dict.fromkeys(results[cas]["eu_ghs_codes"]))

    logger.info(f"Parsed {len(results)} substances from ECHA C&L Inventory")
    return results


def enrich_with_echa(sds_dir: Path, echa_data: dict[str, dict]) -> int:
    """Enrich SDS files with ECHA data."""
    enriched = 0

    for fpath in sorted(sds_dir.glob("*.json")):
        with open(fpath) as fh:
            sds = json.load(fh)

        cas = sds.get("cas_number")
        if not cas or cas not in echa_data:
            continue

        echa_entry = echa_data[cas]

        # Add EU-specific fields
        if not sds.get("eu_ghs_codes"):
            sds["eu_ghs_codes"] = echa_entry["eu_ghs_codes"]
            sds["eu_signal_word"] = echa_entry["eu_signal_word"]

            with open(fpath, "w") as fh:
                json.dump(sds, fh, indent=2, ensure_ascii=False)
                fh.write("\n")

            enriched += 1
            logger.info(f"Enriched {fpath.name} with ECHA data")

    return enriched


def main():
    parser = argparse.ArgumentParser(description="Parse ECHA C&L Inventory")
    parser.add_argument("--echa-file", type=Path, required=True,
                       help="Path to downloaded ECHA C&L CSV file")
    parser.add_argument("--sds-dir", type=Path, default=Path("data/knowledge_base/supplier_sds/base"))
    args = parser.parse_args()

    if not args.echa_file.exists():
        logger.error(f"ECHA file not found: {args.echa_file}")
        logger.error("Please download from: https://echa.europa.eu/information-on-chemicals/cl-inventory-database")
        return

    echa_data = parse_echa_csv(args.echa_file)
    enriched = enrich_with_echa(args.sds_dir, echa_data)

    logger.info(f"Done. Enriched {enriched} SDS files with ECHA data")


if __name__ == "__main__":
    main()
