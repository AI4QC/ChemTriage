"""Audit replayability and pipeline metadata coverage across supplier directories."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.supplier_reproducibility import summarize_supplier_reproducibility


def _default_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize supplier replayability and pipeline metadata coverage.")
    parser.add_argument("--data-root", default=str(_default_data_root()), help="Directory containing supplier_sds* folders.")
    parser.add_argument("--supplier-dir", action="append", default=[], help="Optional supplier_sds* directory name filter. Can be passed multiple times.")
    parser.add_argument("--output-json", default="", help="Optional path to write the summary JSON.")
    args = parser.parse_args()

    summary = summarize_supplier_reproducibility(
        args.data_root,
        directories=args.supplier_dir or None,
    )
    payload = json.dumps(summary, ensure_ascii=False, indent=2)
    print(payload)

    if args.output_json:
        output_path = Path(args.output_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
