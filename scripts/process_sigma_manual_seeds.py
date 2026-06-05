"""Normalize and merge Sigma manual seed records with fallback supplier data.

Usage:
  uv run python scripts/process_sigma_manual_seeds.py \
    --input captures/sigma_manual_seed_template.csv \
    --output-dir data/knowledge_base/supplier_sds/sigma \
    --fallback-dir data/knowledge_base/supplier_sds/base \
    --ingest
"""

from __future__ import annotations

import argparse
from pathlib import Path

from chemconsensus.tools.record_importer import load_structured_records, normalize_supplier_record, write_normalized_records
from chemconsensus.tools.sigma_enrichment import (
    _load_fallback_supplier_index,
    merge_sigma_import_record,
    resolve_fallback_supplier_record,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Process manual Sigma seed files and merge them with fallback supplier records.")
    parser.add_argument("--input", required=True, metavar="FILE", help="CSV, JSON, or JSONL manual seed file.")
    parser.add_argument("--output-dir", required=True, metavar="DIR", help="Destination directory for merged Sigma JSON records.")
    parser.add_argument("--fallback-dir", required=True, metavar="DIR", help="Fallback supplier JSON directory used to preserve safety fields.")
    parser.add_argument("--ingest", action="store_true", help="Immediately ingest written records into safety_guidelines.")
    args = parser.parse_args(argv)

    raw_records = load_structured_records(args.input)
    fallback_index = _load_fallback_supplier_index(args.fallback_dir)

    records_to_write: list[dict[str, object]] = []
    unmatched = 0
    for raw_record in raw_records:
        normalized = normalize_supplier_record(raw_record)
        normalized["supplier"] = "sigma-aldrich"
        normalized.setdefault("source_capture_method", "manual-seed")

        fallback_record = resolve_fallback_supplier_record(fallback_index, normalized)
        if fallback_record:
            merged = merge_sigma_import_record(fallback_record, normalized)
            records_to_write.append(merged)
        else:
            normalized["needs_review"] = True
            records_to_write.append(normalized)
            unmatched += 1

    written = write_normalized_records(records_to_write, kind="supplier", output_dir=args.output_dir)

    if args.ingest:
        from chemconsensus.tools.rag import add_document

        for path, record in zip(written, records_to_write):
            if record.get("needs_review") or record.get("capture_status") not in (None, "success"):
                continue
            add_document(str(path), category="supplier_sds")

    print(f"Wrote {len(written)} Sigma manual seed record(s) to {Path(args.output_dir)}")
    print(f"Unmatched fallback records: {unmatched}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
