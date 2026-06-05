"""Validate and import OpenClaw supplier capture JSONL into normalized records.

Usage:
  uv run python scripts/process_openclaw_capture.py --input captures/sigma_pilot.jsonl --output-dir data/knowledge_base/supplier_sds/base_openclaw
  uv run python scripts/process_openclaw_capture.py --input captures/sigma_pilot.jsonl --output-dir data/knowledge_base/supplier_sds/base_openclaw --ingest
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.openclaw_capture import validate_capture_records
from chemconsensus.tools.record_importer import load_structured_records, slugify_record_name, write_normalized_records
from chemconsensus.tools.supplier_adapters import (
    load_fallback_supplier_index,
    merge_supplier_import_record,
    resolve_fallback_supplier_record,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate OpenClaw supplier capture JSONL and import it into normalized supplier records.")
    parser.add_argument("--input", required=True, metavar="FILE", help="OpenClaw output file (.jsonl, .json, .csv).")
    parser.add_argument("--output-dir", required=True, metavar="DIR", help="Destination directory for normalized supplier records.")
    parser.add_argument("--min-confidence", type=float, default=0.75, help="Below this confidence, records are marked needs_review=true.")
    parser.add_argument("--error-report", metavar="FILE", help="Optional JSON file to write validation errors.")
    parser.add_argument("--strict", action="store_true", help="Fail if any records are invalid.")
    parser.add_argument("--fallback-dir", metavar="DIR", help="Optional fallback supplier JSON directory to merge successful Sigma captures with base reagent records.")
    parser.add_argument("--ingest", action="store_true", help="Immediately ingest written records into safety_guidelines.")
    args = parser.parse_args(argv)

    raw_records = load_structured_records(args.input)
    normalized_records, errors = validate_capture_records(raw_records, min_confidence=args.min_confidence)
    fallback_index = load_fallback_supplier_index(args.fallback_dir) if args.fallback_dir else None

    if args.error_report:
        Path(args.error_report).write_text(json.dumps(errors, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.strict and errors:
        for error in errors:
            print(error)
        return 1

    records_to_write: list[dict[str, object]] = []
    for record in normalized_records:
        merged_record: dict[str, object] = dict(record)
        if fallback_index and record.get("capture_status") == "success":
            fallback_record = resolve_fallback_supplier_record(fallback_index, record)
            if fallback_record:
                merged_record = merge_supplier_import_record(
                    fallback_record,
                    record,
                    supplier=str(record.get("supplier") or ""),
                )
            else:
                merged_record["needs_review"] = True
        records_to_write.append(merged_record)

    written = write_normalized_records(records_to_write, kind="supplier", output_dir=args.output_dir)

    ingestible = [
        record
        for record in records_to_write
        if record.get("capture_status") == "success" and not record.get("needs_review")
    ]

    if args.ingest:
        from chemconsensus.tools.rag import add_document

        written_by_name = {path.stem: path for path in written}
        for record in ingestible:
            name = str(record.get("name") or record.get("query_name") or "")
            slug = slugify_record_name(name) if name else ""
            if slug and slug in written_by_name:
                add_document(str(written_by_name[slug]), category="supplier_sds")

    review_count = 0
    for record in records_to_write:
        if record.get("needs_review"):
            review_count += 1

    print(f"Validated {len(normalized_records)} OpenClaw capture record(s); {len(errors)} invalid; {review_count} marked needs_review.")
    print(f"Wrote {len(written)} normalized supplier record(s) to {Path(args.output_dir)}")
    if args.ingest:
        print(f"Ingested {len(ingestible)} supplier record(s) into safety_guidelines.")
    return 0 if not errors or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
