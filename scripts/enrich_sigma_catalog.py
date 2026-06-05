"""Bulk-enrich supplier SDS records with Sigma-Aldrich product metadata.

This script discovers Sigma product URLs via isolated search-engine queries,
merges the results with the local PubChem fallback records, and writes the
enriched records into ``data/knowledge_base/supplier_sds/sigma``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.rag import refresh_supplier_data
from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.sigma_enrichment import enrich_sigma_record


def _default_input_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds"


def _default_output_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds_sigma"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bulk-enrich current reagent records with Sigma-Aldrich catalog metadata.")
    parser.add_argument("--input-dir", default=str(_default_input_dir()), help="Directory containing fallback supplier JSON records.")
    parser.add_argument("--output-dir", default=str(_default_output_dir()), help="Directory to write Sigma-enriched JSON records.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of records to process.")
    parser.add_argument("--ingest", action="store_true", help="Refresh the written records into safety_guidelines after enrichment.")
    parser.add_argument("--report", default="", help="Optional path for a JSON summary report.")
    parser.add_argument("--only-missing", action="store_true", help="Only process fallback records that do not already have a Sigma JSON file.")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    source_files = sorted(input_dir.glob("*.json"))
    if args.only_missing:
        source_files = [source_file for source_file in source_files if not (output_dir / source_file.name).exists()]
    if args.limit > 0:
        source_files = source_files[: args.limit]

    report: dict[str, object] = {"processed": 0, "enriched": 0, "preserved": 0, "not_found": 0, "items": []}
    enriched_names: list[str] = []

    for source_file in source_files:
        sigma_file = output_dir / source_file.name
        record, status = enrich_sigma_record(source_file, sigma_file)
        report["processed"] = int(report["processed"]) + 1
        report["items"].append(status)
        if status["status"] == "not_found":
            report["not_found"] = int(report["not_found"]) + 1
            continue
        if status["status"] == "preserved":
            report["preserved"] = int(report["preserved"]) + 1
            enriched_names.append(str(status["name"]))
            continue
        if not record:
            report["not_found"] = int(report["not_found"]) + 1
            continue

        destination = output_dir / f"{slugify_record_name(str(record.get('name') or source_file.stem))}.json"
        destination.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        report["enriched"] = int(report["enriched"]) + 1
        enriched_names.append(str(record.get("name") or source_file.stem))

    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.ingest and enriched_names:
        refreshed = refresh_supplier_data(enriched_names)
        report["refreshed"] = refreshed

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
