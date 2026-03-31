"""Export unresolved Sigma records into browser and manual-seed queues.

Usage:
  uv run python scripts/export_sigma_followup_queue.py
  uv run python scripts/export_sigma_followup_queue.py --limit 25
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from chemconsensus.tools.sigma_enrichment import _generate_name_variants


def _default_base_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds"


def _default_sigma_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds_sigma"


def _default_capture_output() -> Path:
    return Path(__file__).resolve().parent.parent / "captures" / "sigma_followup_queue.jsonl"


def _default_seed_output() -> Path:
    return Path(__file__).resolve().parent.parent / "captures" / "sigma_manual_seed_template.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export unresolved Sigma entries into browser-assisted and manual-seed queue files.")
    parser.add_argument("--base-dir", default=str(_default_base_dir()), help="Fallback supplier record directory.")
    parser.add_argument("--sigma-dir", default=str(_default_sigma_dir()), help="Directory containing current Sigma-enriched records.")
    parser.add_argument("--capture-output", default=str(_default_capture_output()), help="JSONL queue for OpenClaw/browser-assisted capture.")
    parser.add_argument("--seed-output", default=str(_default_seed_output()), help="CSV template for manual seed imports.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of unresolved records to export.")
    args = parser.parse_args(argv)

    base_dir = Path(args.base_dir)
    sigma_dir = Path(args.sigma_dir)
    capture_output = Path(args.capture_output)
    seed_output = Path(args.seed_output)
    capture_output.parent.mkdir(parents=True, exist_ok=True)
    seed_output.parent.mkdir(parents=True, exist_ok=True)

    base_records = {path.stem: path for path in sorted(base_dir.glob("*.json"))}
    sigma_stems = {path.stem for path in sigma_dir.glob("*.json")}
    unresolved = [stem for stem in sorted(base_records) if stem not in sigma_stems]
    if args.limit > 0:
        unresolved = unresolved[: args.limit]

    capture_rows: list[dict[str, object]] = []
    seed_rows: list[dict[str, object]] = []

    for stem in unresolved:
        record = json.loads(base_records[stem].read_text(encoding="utf-8"))
        name = str(record.get("name") or stem.replace("_", " ")).strip()
        cas_number = record.get("cas_number")
        evidence_url = str(record.get("url") or "")
        capture_rows.append(
            {
                "query_name": name,
                "supplier": "sigma-aldrich",
                "capture_status": "not_found",
                "cas_number": cas_number,
                "preferred_query": _generate_name_variants(name)[0],
                "search_variants": _generate_name_variants(name),
                "needs_review": True,
                "capture_confidence": 0.0,
                "evidence_text": f"Auto-exported unresolved Sigma follow-up candidate for {name}",
                "evidence_url": evidence_url or "https://www.sigmaaldrich.com/",
            }
        )
        seed_rows.append(
            {
                "name": name,
                "query_name": name,
                "supplier": "sigma-aldrich",
                "cas_number": cas_number or "",
                "search_variants": " | ".join(_generate_name_variants(name)),
                "product_title": "",
                "product_code": "",
                "purity": "",
                "grade": "",
                "package_sizes": "",
                "unit_price": "",
                "currency": "",
                "product_url": "",
                "sds_url": "",
                "ghs_hazard_codes": "",
                "signal_word": "",
                "storage_temp": "",
                "commercially_available": "",
                "capture_confidence": "",
                "evidence_text": f"Manual seed template for unresolved Sigma follow-up: {name}",
                "evidence_url": evidence_url,
                "source_capture_method": "manual-seed",
            }
        )

    with open(capture_output, "w", encoding="utf-8") as fh:
        for row in capture_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    fieldnames = list(seed_rows[0].keys()) if seed_rows else [
        "name",
        "query_name",
        "supplier",
        "cas_number",
        "search_variants",
        "product_title",
        "product_code",
        "purity",
        "grade",
        "package_sizes",
        "unit_price",
        "currency",
        "product_url",
        "sds_url",
        "ghs_hazard_codes",
        "signal_word",
        "storage_temp",
        "commercially_available",
        "capture_confidence",
        "evidence_text",
        "evidence_url",
        "source_capture_method",
    ]
    with open(seed_output, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in seed_rows:
            writer.writerow(row)

    print(f"Exported {len(unresolved)} unresolved Sigma records.")
    print(f"Browser queue: {capture_output}")
    print(f"Manual seed template: {seed_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
