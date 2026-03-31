"""Run a fixed live supplier discovery smoke benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.supplier_live_smoke import (
    load_live_smoke_cases,
    run_live_smoke_cases,
    summarize_live_smoke_results,
)


def _default_baseline_path() -> Path:
    return Path(__file__).resolve().parent.parent / "captures" / "supplier_live_smoke_baseline.json"


def _default_fallback_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds"


def _default_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the fixed live supplier smoke benchmark.")
    parser.add_argument("--baseline", default=str(_default_baseline_path()), help="Path to the fixed live-smoke case list.")
    parser.add_argument("--fallback-dir", default=str(_default_fallback_dir()), help="Directory containing fallback supplier records.")
    parser.add_argument("--existing-data-root", default=str(_default_data_root()), help="Data root used to load existing supplier JSONs as replay seeds.")
    parser.add_argument("--no-existing-seed", action="store_true", help="Disable loading existing supplier JSONs as seed candidates.")
    parser.add_argument("--supplier", action="append", default=[], help="Optional supplier filter. Can be passed multiple times.")
    parser.add_argument("--output-json", default="", help="Optional path to write full results JSON.")
    args = parser.parse_args()

    cases = load_live_smoke_cases(args.baseline)
    if args.supplier:
        wanted = {value.strip().lower() for value in args.supplier if value.strip()}
        cases = [case for case in cases if str(case.get("supplier") or "").strip().lower() in wanted]

    results = run_live_smoke_cases(
        cases,
        base_dir=args.fallback_dir,
        existing_data_root=None if args.no_existing_seed else args.existing_data_root,
    )
    summary = summarize_live_smoke_results(results)
    payload = {"summary": summary, "results": results}
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.output_json:
        path = Path(args.output_json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
