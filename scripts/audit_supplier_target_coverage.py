"""Audit supplier target coverage across base reagents and supplier catalogs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.supplier_target_coverage import (
    render_supplier_target_coverage_markdown,
    summarize_supplier_target_coverage,
)


def _default_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize covered, blocked, and missing supplier targets.")
    parser.add_argument("--data-root", default=str(_default_data_root()), help="Directory containing supplier_sds and supplier_sds_* folders.")
    parser.add_argument("--base-dir", default="supplier_sds", help="Base reagent directory name.")
    parser.add_argument("--supplier-dir", action="append", default=[], help="Optional supplier_sds_* directory name filter. Can be passed multiple times.")
    parser.add_argument("--output-json", default="", help="Optional path to write the summary JSON.")
    parser.add_argument("--output-markdown", default="", help="Optional path to write a markdown summary.")
    parser.add_argument("--print-markdown", action="store_true", help="Print markdown instead of JSON.")
    args = parser.parse_args()

    summary = summarize_supplier_target_coverage(
        args.data_root,
        base_dir=args.base_dir,
        supplier_dirs=args.supplier_dir or None,
    )
    payload = json.dumps(summary, ensure_ascii=False, indent=2)
    markdown = render_supplier_target_coverage_markdown(summary)

    if args.print_markdown:
        print(markdown, end="")
    else:
        print(payload)

    if args.output_json:
        output_path = Path(args.output_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")
    if args.output_markdown:
        output_path = Path(args.output_markdown)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")


if __name__ == "__main__":
    main()
