#!/usr/bin/env python3
"""Build the Commercial Reagent Availability Index.

Scans all ``data/knowledge_base/supplier_sds/base_*`` directories for enriched reagent records
and writes a consolidated ``data/knowledge_base/chemistry/commercial_reagent_index.json``.

Usage:
    uv run python scripts/build_commercial_db.py
    uv run python scripts/build_commercial_db.py --out data/knowledge_base/chemistry/commercial_reagent_index.json
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build commercial reagent index")
    parser.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="Path to the data/ directory (default: auto-detect)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output path for the index JSON (default: data/knowledge_base/chemistry/commercial_reagent_index.json)",
    )
    args = parser.parse_args()

    from chemconsensus.tools.commercial_db import CommercialReagentDB

    db = CommercialReagentDB(data_root=args.data_root)
    stats = db.summary_stats()

    logger.info("── Commercial Reagent Database ──")
    logger.info("  Total records:   %d", stats["total_records"])
    logger.info("  Unique reagents: %d", stats["unique_reagents"])
    logger.info("  Indexed by CAS:  %d", stats["indexed_cas"])
    logger.info("  By supplier:")
    for supplier, count in stats["by_supplier"].items():
        logger.info("    %-20s %d", supplier, count)

    output_path = db.export_index(args.out)
    logger.info("✓ Index written to %s", output_path)


if __name__ == "__main__":
    main()
