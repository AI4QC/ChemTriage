"""Generate a unified supplier crawler health report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.supplier_health_report import (
    render_supplier_health_report_markdown,
    summarize_supplier_health_report,
)


def _default_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def _default_baseline_path() -> Path:
    return Path(__file__).resolve().parent.parent / "captures" / "supplier_live_smoke_baseline.json"


def _default_fallback_dir() -> Path:
    return _default_data_root() / "supplier_sds"


def _default_markdown_output() -> Path:
    return Path(__file__).resolve().parent.parent / "docs" / "SUPPLIER_CRAWLER_HEALTH.md"


def _default_json_output() -> Path:
    return Path(__file__).resolve().parent.parent / "results" / "supplier_crawler_health.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a unified supplier crawler health report.")
    parser.add_argument("--data-root", default=str(_default_data_root()), help="Directory containing supplier_sds and supplier_sds_* folders.")
    parser.add_argument("--baseline", default=str(_default_baseline_path()), help="Path to the fixed live-smoke case list.")
    parser.add_argument("--fallback-dir", default=str(_default_fallback_dir()), help="Directory containing fallback supplier records.")
    parser.add_argument("--existing-data-root", default=str(_default_data_root()), help="Data root used to load existing supplier JSONs as replay seeds.")
    parser.add_argument("--output-json", default="", help="Optional path to write the health report JSON.")
    parser.add_argument("--output-markdown", default="", help="Optional path to write the markdown report.")
    parser.add_argument("--print-markdown", action="store_true", help="Print markdown instead of JSON.")
    parser.add_argument("--publish", action="store_true", help="Write the markdown report to docs/ and JSON to results/ using default output paths.")
    args = parser.parse_args()

    report = summarize_supplier_health_report(
        data_root=args.data_root,
        live_smoke_baseline=args.baseline,
        fallback_dir=args.fallback_dir,
        existing_data_root=args.existing_data_root,
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    markdown = render_supplier_health_report_markdown(report)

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
