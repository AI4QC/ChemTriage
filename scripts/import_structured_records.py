"""Import supplier catalog or instrument inventory exports into normalized JSON.

Usage:
  uv run python scripts/import_structured_records.py --kind supplier --input exports/supplier.csv --output-dir data/knowledge_base/supplier_sds/base_imported
  uv run python scripts/import_structured_records.py --kind instrument --input exports/instruments.jsonl --output-dir data/instrument_specs --ingest
"""

from __future__ import annotations

import argparse
from pathlib import Path

from chemconsensus.tools.record_importer import load_structured_records, write_normalized_records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalize supplier or instrument exports into JSON records.")
    parser.add_argument("--kind", choices=["supplier", "instrument"], required=True, help="Record kind to normalize.")
    parser.add_argument("--input", required=True, metavar="FILE", help="CSV, JSON, or JSONL export file.")
    parser.add_argument("--output-dir", required=True, metavar="DIR", help="Directory for normalized JSON records.")
    parser.add_argument("--ingest", action="store_true", help="Immediately ingest written records into the safety_guidelines collection.")
    args = parser.parse_args(argv)

    records = load_structured_records(args.input)
    written = write_normalized_records(records, kind=args.kind, output_dir=args.output_dir)

    if args.ingest:
        from chemconsensus.tools.rag import add_document

        category = "supplier_sds" if args.kind == "supplier" else "instrument"
        for path in written:
            add_document(str(path), category=category)

    print(f"Wrote {len(written)} normalized {args.kind} record(s) to {Path(args.output_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
