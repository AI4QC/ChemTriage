"""Audit Sigma supplier records against their stored raw HTML snapshots.

This script does not rewrite records. It classifies differences into:
- safe_autofix_fields: low-risk fields that can be backfilled from snapshot parsing
- review_fields: fields that changed but should be reviewed before bulk updates
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any

from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.sigma_enrichment import _parse_sigma_product_page_html


SAFE_AUTOFIX_FIELDS = {"grade", "purity", "storage_temp", "physical_form", "synonyms"}
NUMERIC_REVIEW_FIELDS = {"density_g_ml", "boiling_point_c", "flash_point_c"}
REVIEW_FIELDS = NUMERIC_REVIEW_FIELDS | {"signal_word", "storage_class"}
NUMERIC_TOLERANCE = {
    "density_g_ml": 0.1,
    "boiling_point_c": 1.0,
    "flash_point_c": 1.0,
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _norm(value: Any) -> Any:
    if value in ("", [], {}, None):
        return None
    if isinstance(value, list):
        return [item for item in value if item not in ("", None)]
    return value


def _is_placeholder(value: Any) -> bool:
    return value in (None, "", [], {}, ":")


def _normalize_string(value: Any) -> str:
    text = str(value or "").strip()
    text = text.replace(">=", "≥")
    text = " ".join(text.split())
    text = re.sub(r"≥\s+", "≥", text)
    return text


def _semantically_equal(field: str, existing: Any, reparsed: Any) -> bool:
    if existing == reparsed:
        return True
    if field in NUMERIC_REVIEW_FIELDS and isinstance(existing, (int, float)) and isinstance(reparsed, (int, float)):
        tolerance = NUMERIC_TOLERANCE[field]
        return abs(float(existing) - float(reparsed)) <= tolerance
    if isinstance(existing, str) and isinstance(reparsed, str):
        return _normalize_string(existing) == _normalize_string(reparsed)
    if isinstance(existing, list) and isinstance(reparsed, list):
        return existing == reparsed
    return False


def _iter_paths(output_dir: Path, names_file: str = "") -> list[Path]:
    paths = sorted(output_dir.glob("*.json"))
    if not names_file:
        return paths
    requested = [
        line.strip()
        for line in Path(names_file).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    by_slug = {path.stem: path for path in paths}
    return [by_slug[slugify_record_name(name)] for name in requested if slugify_record_name(name) in by_slug]


def _classify_diffs(record: dict[str, Any], parsed: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    safe: dict[str, Any] = {}
    review: dict[str, Any] = {}

    for field in sorted(SAFE_AUTOFIX_FIELDS | REVIEW_FIELDS):
        existing = _norm(record.get(field))
        reparsed = _norm(parsed.get(field))
        if _semantically_equal(field, existing, reparsed):
            continue
        if field in SAFE_AUTOFIX_FIELDS and _is_placeholder(existing) and reparsed is not None:
            safe[field] = {"existing": existing, "parsed": reparsed}
            continue
        if field in REVIEW_FIELDS and existing is not None and reparsed is not None:
            review[field] = {"existing": existing, "parsed": reparsed}
            continue
        if field in REVIEW_FIELDS and existing is None and reparsed is not None:
            review[field] = {"existing": existing, "parsed": reparsed}
            continue
        if field in SAFE_AUTOFIX_FIELDS and existing is not None and reparsed is not None:
            review[field] = {"existing": existing, "parsed": reparsed}

    return safe, review


def audit_sigma_records(output_dir: Path, *, names_file: str = "") -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    counters = {
        "total_records": 0,
        "records_with_snapshot": 0,
        "records_with_any_diff": 0,
        "records_with_safe_autofix": 0,
        "records_with_review_diff": 0,
        "safe_autofix_field_count": 0,
        "review_field_count": 0,
    }

    for path in _iter_paths(output_dir, names_file=names_file):
        counters["total_records"] += 1
        record = json.loads(path.read_text(encoding="utf-8"))
        snapshot = record.get("raw_html_snapshot_path")
        if not snapshot:
            items.append({"file": str(path), "status": "missing_snapshot"})
            continue
        snapshot_path = Path(snapshot)
        if not snapshot_path.exists():
            items.append({"file": str(path), "status": "snapshot_not_found", "snapshot_path": str(snapshot_path)})
            continue

        counters["records_with_snapshot"] += 1
        parsed = _parse_sigma_product_page_html(
            snapshot_path.read_text(encoding="utf-8", errors="ignore"),
            product_url=str(record.get("product_url") or ""),
        )
        safe, review = _classify_diffs(record, parsed)
        if safe or review:
            counters["records_with_any_diff"] += 1
        if safe:
            counters["records_with_safe_autofix"] += 1
            counters["safe_autofix_field_count"] += len(safe)
        if review:
            counters["records_with_review_diff"] += 1
            counters["review_field_count"] += len(review)

        if safe or review:
            items.append(
                {
                    "file": str(path),
                    "product_code": record.get("product_code"),
                    "safe_autofix": safe,
                    "review": review,
                }
            )

    return {**counters, "items": items}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Sigma records against stored raw HTML snapshots.")
    parser.add_argument(
        "--output-dir",
        default=str(_repo_root() / "data" / "supplier_sds_sigma"),
        help="Directory containing Sigma supplier JSON records.",
    )
    parser.add_argument("--names-file", default="", help="Optional newline-delimited reagent names to audit.")
    parser.add_argument("--report", default="", help="Optional path to write the JSON audit report.")
    args = parser.parse_args(argv)

    report = audit_sigma_records(Path(args.output_dir), names_file=args.names_file)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        Path(args.report).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
