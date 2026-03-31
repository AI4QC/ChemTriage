"""Backfill low-risk Sigma fields from stored raw HTML snapshots.

This script only fills fields when the existing Sigma record clearly has a
placeholder or missing value and the snapshot parser provides a populated value.
It intentionally avoids numeric and safety-class overwrites that need review.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any

from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.sigma_enrichment import _parse_sigma_product_page_html


SAFE_FIELDS = (
    "grade",
    "purity",
    "storage_temp",
    "physical_form",
    "synonyms",
    "density_g_ml",
    "boiling_point_c",
    "flash_point_c",
    "signal_word",
    "storage_class",
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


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


def _is_placeholder(value: Any) -> bool:
    return value in (None, "", [], {}, ":")


def _normalize_string(value: Any) -> str:
    text = str(value or "").strip()
    text = text.replace(">=", "≥")
    text = " ".join(text.split())
    text = re.sub(r"≥\s+", "≥", text)
    return text


def _should_upgrade_purity(existing: Any, candidate: Any) -> bool:
    existing_text = _normalize_string(existing)
    candidate_text = _normalize_string(candidate)
    if not existing_text or not candidate_text or existing_text == candidate_text:
        return False
    existing_compact = re.sub(r"\s+", "", existing_text).lower()
    candidate_compact = re.sub(r"\s+", "", candidate_text).lower()
    if len(candidate_compact) > len(existing_compact) and existing_compact in candidate_compact:
        return True

    existing_number_match = re.search(r"(\d+(?:\.\d+)?)", existing_text)
    candidate_range_match = re.search(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", candidate_text)
    if existing_number_match and candidate_range_match:
        existing_number = float(existing_number_match.group(1))
        low = float(candidate_range_match.group(1))
        high = float(candidate_range_match.group(2))
        if low <= existing_number <= high and len(candidate_compact) > len(existing_compact):
            return True
    return False


def _should_extend_string_field(existing: Any, candidate: Any) -> bool:
    existing_text = _normalize_string(existing)
    candidate_text = _normalize_string(candidate)
    if not existing_text or not candidate_text or existing_text == candidate_text:
        return False
    existing_compact = re.sub(r"\s+", "", existing_text).lower()
    candidate_compact = re.sub(r"\s+", "", candidate_text).lower()
    return len(candidate_compact) > len(existing_compact) and existing_compact in candidate_compact


def _should_replace_numeric_review(field: str, existing: Any, candidate: Any) -> bool:
    if not isinstance(existing, (int, float)) or not isinstance(candidate, (int, float)):
        return False
    existing_value = float(existing)
    candidate_value = float(candidate)
    if field == "boiling_point_c" and (existing_value < 0 < candidate_value or candidate_value < 0 < existing_value):
        return True
    if field == "density_g_ml" and min(abs(existing_value), abs(candidate_value)) > 0:
        ratio = max(abs(existing_value), abs(candidate_value)) / min(abs(existing_value), abs(candidate_value))
        if ratio >= 1.5:
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill safe Sigma fields from stored raw HTML snapshots.")
    parser.add_argument(
        "--output-dir",
        default=str(_repo_root() / "data" / "supplier_sds_sigma"),
        help="Directory containing Sigma supplier JSON records.",
    )
    parser.add_argument("--names-file", default="", help="Optional newline-delimited reagent names to backfill.")
    parser.add_argument("--report", default="", help="Optional path to write the JSON summary report.")
    args = parser.parse_args(argv)

    report: dict[str, Any] = {
        "processed": 0,
        "updated": 0,
        "field_updates": 0,
        "items": [],
    }

    for path in _iter_paths(Path(args.output_dir), names_file=args.names_file):
        record = json.loads(path.read_text(encoding="utf-8"))
        report["processed"] += 1
        snapshot = record.get("raw_html_snapshot_path")
        if not snapshot:
            report["items"].append({"file": str(path), "status": "missing_snapshot"})
            continue
        snapshot_path = Path(snapshot)
        if not snapshot_path.exists():
            report["items"].append({"file": str(path), "status": "snapshot_not_found"})
            continue

        parsed = _parse_sigma_product_page_html(
            snapshot_path.read_text(encoding="utf-8", errors="ignore"),
            product_url=str(record.get("product_url") or ""),
        )
        changes: dict[str, Any] = {}
        for field in SAFE_FIELDS:
            existing = record.get(field)
            candidate = parsed.get(field)
            if _is_placeholder(existing) and candidate not in (None, "", [], {}):
                record[field] = candidate
                changes[field] = candidate
                continue
            if field == "purity" and _should_upgrade_purity(existing, candidate):
                record[field] = candidate
                changes[field] = candidate
                continue
            if field == "grade" and _should_extend_string_field(existing, candidate):
                record[field] = candidate
                changes[field] = candidate
                continue
            if field in {"density_g_ml", "boiling_point_c"} and _should_replace_numeric_review(field, existing, candidate):
                record[field] = candidate
                changes[field] = candidate

        if changes:
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            report["updated"] += 1
            report["field_updates"] += len(changes)
            report["items"].append({"file": str(path), "status": "updated", "changes": changes})
        else:
            report["items"].append({"file": str(path), "status": "unchanged"})

    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        Path(args.report).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
