"""Export unresolved supplier records into browser and manual-seed queues.

Usage:
  uv run python scripts/export_supplier_followup_queue.py --supplier tci
  uv run python scripts/export_supplier_followup_queue.py --supplier fisher --limit 25
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from chemconsensus.tools.supplier_adapters import (
    generate_supplier_name_variants,
    get_supplier_canonical_name,
)

_SUPPLIER_HOME_URLS = {
    "sigma-aldrich": "https://www.sigmaaldrich.com/",
    "tci": "https://www.tcichemicals.com/",
    "alfa-aesar": "https://www.alfa.com/",
    "fisher-scientific": "https://www.fishersci.com/",
    "merck-millipore": "https://www.sigmaaldrich.com/",
    "acros-organics": "https://www.fishersci.com/",
}


def _default_base_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds"


def _default_enriched_dir(supplier: str) -> Path:
    slug = get_supplier_canonical_name(supplier).replace("-", "_")
    return Path(__file__).resolve().parent.parent / "data" / f"supplier_sds_{slug}"


def _default_capture_output(supplier: str) -> Path:
    slug = get_supplier_canonical_name(supplier).replace("-", "_")
    return Path(__file__).resolve().parent.parent / "captures" / f"{slug}_followup_queue.jsonl"


def _default_seed_output(supplier: str) -> Path:
    slug = get_supplier_canonical_name(supplier).replace("-", "_")
    return Path(__file__).resolve().parent.parent / "captures" / f"{slug}_manual_seed_template.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export unresolved supplier entries into browser-assisted and manual-seed queue files.")
    parser.add_argument("--supplier", required=True, help="Supplier adapter key, e.g. tci, fisher, acros.")
    parser.add_argument("--base-dir", default=str(_default_base_dir()), help="Fallback supplier record directory.")
    parser.add_argument("--enriched-dir", default="", help="Directory containing supplier-enriched records.")
    parser.add_argument("--capture-output", default="", help="JSONL queue for browser/OpenClaw-assisted capture.")
    parser.add_argument("--seed-output", default="", help="CSV template for manual seed imports.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of unresolved records to export.")
    args = parser.parse_args(argv)

    supplier_name = get_supplier_canonical_name(args.supplier)
    base_dir = Path(args.base_dir)
    enriched_dir = Path(args.enriched_dir) if args.enriched_dir else _default_enriched_dir(args.supplier)
    capture_output = Path(args.capture_output) if args.capture_output else _default_capture_output(args.supplier)
    seed_output = Path(args.seed_output) if args.seed_output else _default_seed_output(args.supplier)
    capture_output.parent.mkdir(parents=True, exist_ok=True)
    seed_output.parent.mkdir(parents=True, exist_ok=True)

    base_records = {path.stem: path for path in sorted(base_dir.glob("*.json"))}
    enriched_stems = {path.stem for path in enriched_dir.glob("*.json")} if enriched_dir.exists() else set()
    unresolved = [stem for stem in sorted(base_records) if stem not in enriched_stems]
    if args.limit > 0:
        unresolved = unresolved[: args.limit]

    capture_rows: list[dict[str, object]] = []
    seed_rows: list[dict[str, object]] = []
    default_evidence_url = _SUPPLIER_HOME_URLS.get(supplier_name, "")

    for stem in unresolved:
        record = json.loads(base_records[stem].read_text(encoding="utf-8"))
        name = str(record.get("name") or stem.replace("_", " ")).strip()
        cas_number = record.get("cas_number")
        evidence_url = str(record.get("url") or default_evidence_url)
        search_variants = generate_supplier_name_variants(args.supplier, name, fallback_record=record)
        preferred_query = search_variants[0] if search_variants else name

        capture_rows.append(
            {
                "query_name": name,
                "supplier": supplier_name,
                "capture_status": "not_found",
                "cas_number": cas_number,
                "preferred_query": preferred_query,
                "search_variants": search_variants,
                "needs_review": True,
                "capture_confidence": 0.0,
                "evidence_text": f"Auto-exported unresolved {supplier_name} follow-up candidate for {name}",
                "evidence_url": evidence_url,
            }
        )
        seed_rows.append(
            {
                "name": name,
                "query_name": name,
                "supplier": supplier_name,
                "cas_number": cas_number or "",
                "search_variants": " | ".join(search_variants),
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
                "evidence_text": f"Manual seed template for unresolved {supplier_name} follow-up: {name}",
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

    print(f"Exported {len(unresolved)} unresolved {supplier_name} records.")
    print(f"Browser queue: {capture_output}")
    print(f"Manual seed template: {seed_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
