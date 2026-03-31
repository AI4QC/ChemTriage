"""Generate a name-hint readiness report for fallback supplier records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.supplier_name_hint_coverage import (
    render_supplier_name_hint_coverage_markdown,
    summarize_supplier_name_hint_coverage,
)


def _default_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def _default_markdown_output() -> Path:
    return Path(__file__).resolve().parent.parent / "docs" / "SUPPLIER_NAME_HINT_COVERAGE.md"


def _default_json_output() -> Path:
    return Path(__file__).resolve().parent.parent / "results" / "supplier_name_hint_coverage.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit PubChem/name-hint coverage for fallback supplier records.")
    parser.add_argument("--data-root", default=str(_default_data_root()), help="Directory containing supplier_sds fallback records.")
    parser.add_argument("--output-json", default="", help="Optional path to write the audit JSON.")
    parser.add_argument("--output-markdown", default="", help="Optional path to write the markdown report.")
    parser.add_argument("--print-markdown", action="store_true", help="Print markdown instead of JSON.")
    parser.add_argument("--publish", action="store_true", help="Write the markdown report to docs/ and JSON to results/ using default output paths.")
    args = parser.parse_args()

    summary = summarize_supplier_name_hint_coverage(args.data_root)
    payload = json.dumps(summary, ensure_ascii=False, indent=2)
    markdown = render_supplier_name_hint_coverage_markdown(summary)

    if args.print_markdown:
        print(markdown, end="")
    else:
        print(payload)

    output_json = args.output_json
    output_markdown = args.output_markdown
    if args.publish:
        output_json = output_json or str(_default_json_output())
        output_markdown = output_markdown or str(_default_markdown_output())

    if output_json:
        output_path = Path(output_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")
    if output_markdown:
        output_path = Path(output_markdown)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")


if __name__ == "__main__":
    main()
