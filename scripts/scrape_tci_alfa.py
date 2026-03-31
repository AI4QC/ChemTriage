"""Legacy wrapper for TCI / Alfa enrichment using unified supplier adapters.

Usage:
  uv run python scripts/scrape_tci_alfa.py --reagents "acetone,ethanol" --out data/supplier_sds_tci
  uv run python scripts/scrape_tci_alfa.py --sds-dir data/supplier_sds --supplier both
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

from chemconsensus.tools.supplier_adapters import (
    build_search_supplier_record,
    discover_supplier_candidate,
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _load_fallback_records(sds_dir: Path) -> dict[str, dict]:
    records: dict[str, dict] = {}
    for fpath in sorted(sds_dir.glob("*.json")):
        try:
            payload = json.loads(fpath.read_text(encoding="utf-8"))
        except Exception:
            continue
        name = str(payload.get("name") or fpath.stem).strip().lower()
        records[name] = payload
    return records


def _iter_reagents(args: argparse.Namespace, fallback_records: dict[str, dict]) -> list[str]:
    if args.reagents:
        return [r.strip() for r in args.reagents.split(",") if r.strip()]
    if args.sds_dir:
        return sorted(
            payload.get("name", stem)
            for stem, payload in fallback_records.items()
            if payload.get("supplier") == "pubchem"
        )
    return []


def _try_supplier(
    supplier: str,
    reagent: str,
    fallback_record: dict,
) -> dict | None:
    candidate = discover_supplier_candidate(supplier, reagent, fallback_record)
    if not candidate:
        return None
    return build_search_supplier_record(fallback_record, candidate)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich fallback reagent records via TCI and Alfa adapters.")
    parser.add_argument("--reagents", help="Comma-separated reagent names")
    parser.add_argument("--sds-dir", type=Path, help="Fallback supplier_sds directory")
    parser.add_argument("--out", type=Path, default=Path("data/supplier_sds"))
    parser.add_argument("--supplier", choices=["tci", "alfa", "both"], default="both")
    parser.add_argument("--rate-limit", type=float, default=1.0)
    args = parser.parse_args(argv)

    fallback_dir = args.sds_dir or Path("data/supplier_sds")
    fallback_records = _load_fallback_records(fallback_dir)
    reagents = _iter_reagents(args, fallback_records)
    if not reagents:
        logger.error("No reagents specified")
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    success = 0
    suppliers = ["tci", "alfa"] if args.supplier == "both" else [args.supplier]

    for index, reagent in enumerate(reagents, start=1):
        fallback_record = fallback_records.get(reagent.lower(), {"name": reagent, "supplier": "unknown"})
        merged_record = None
        winning_supplier = None

        for supplier in suppliers:
            merged_record = _try_supplier(supplier, reagent, fallback_record)
            if merged_record:
                winning_supplier = supplier
                break
            time.sleep(args.rate_limit)

        if not merged_record:
            logger.info("[%s/%s] %s: not found", index, len(reagents), reagent)
            continue

        out_file = args.out / f"{reagent.replace(' ', '_')}.json"
        out_file.write_text(json.dumps(merged_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        logger.info("[%s/%s] %s: %s OK -> %s", index, len(reagents), reagent, winning_supplier, out_file.name)
        success += 1
        time.sleep(args.rate_limit)

    logger.info("Done. Successfully enriched %s/%s reagents", success, len(reagents))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
