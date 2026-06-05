"""Run the unified supplier pipeline for one reagent across one or more suppliers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from chemconsensus.tools.supplier_pipeline import build_supplier_tool_contract, run_multi_supplier_pipeline


DEFAULT_SUPPLIERS = ["sigma", "fisher", "tci", "acros", "alfa"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the supplier pipeline for a reagent across suppliers.")
    parser.add_argument("reagent", help="Reagent name to discover and crawl.")
    parser.add_argument(
        "--supplier",
        action="append",
        default=[],
        help="Supplier key. Can be passed multiple times. Defaults to sigma, fisher, tci, acros, alfa.",
    )
    parser.add_argument("--fallback-dir", default="data/knowledge_base/supplier_sds/base", help="Fallback supplier record directory.")
    parser.add_argument("--snapshot-dir", default="data/cache/supplier_raw_pages", help="Directory for raw HTML snapshots.")
    parser.add_argument("--registry-path", default="data/cache/supplier_url_registry.json", help="Path to the supplier URL registry JSON.")
    parser.add_argument("--no-registry", action="store_true", help="Disable URL-registry lookup and update.")
    parser.add_argument("--no-snapshot-cache", action="store_true", help="Disable replay from existing HTML snapshots.")
    parser.add_argument("--max-results", type=int, default=8, help="Discovery candidate cap per supplier.")
    parser.add_argument(
        "--format",
        choices=("tool", "full"),
        default="tool",
        help="Output mode. 'tool' is the stable agent/router contract; 'full' prints raw pipeline payloads.",
    )
    parser.add_argument(
        "--strict-exit",
        action="store_true",
        help="When used with --format tool, exit with the contract's suggested_exit_code.",
    )
    parser.add_argument("--output-json", default="", help="Optional file to write the full pipeline result JSON.")
    args = parser.parse_args()

    suppliers = args.supplier or list(DEFAULT_SUPPLIERS)
    results = run_multi_supplier_pipeline(
        args.reagent,
        suppliers=suppliers,
        fallback_dir=args.fallback_dir,
        snapshot_dir=args.snapshot_dir,
        registry_path=args.registry_path,
        prefer_registry=not args.no_registry,
        prefer_snapshot=not args.no_snapshot_cache,
        max_results=args.max_results,
    )
    if args.format == "tool":
        payload = build_supplier_tool_contract(
            args.reagent,
            requested_suppliers=suppliers,
            results=results,
        )
    else:
        payload = {"reagent": args.reagent, "suppliers": suppliers, "results": results}
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)

    if args.output_json:
        path = Path(args.output_json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    if args.strict_exit and args.format == "tool":
        suggested_exit_code = int((payload.get("summary") or {}).get("suggested_exit_code") or 0)
        raise SystemExit(suggested_exit_code)


if __name__ == "__main__":
    main()
