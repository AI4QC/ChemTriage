"""Audit replayability and pipeline metadata coverage across supplier records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from chemconsensus.paths import DATA_ROOT, SUPPLIER_SDS_DIR

_SUPPLIER_DIR_NAME_MAP = {
    "base": "supplier_sds",
    "sigma": "supplier_sds_sigma",
    "fisher": "supplier_sds_fisher",
    "tci": "supplier_sds_tci",
    "acros": "supplier_sds_acros",
    "alfa": "supplier_sds_alfa",
}


def _is_populated(value: Any) -> bool:
    return value not in (None, "", [], {})


def _default_supplier_dirs(root: Path) -> list[tuple[str, Path]]:
    canonical_root = root if root.name == "supplier_sds" else root / "knowledge_base" / "supplier_sds"
    if not canonical_root.exists() and SUPPLIER_SDS_DIR.exists():
        canonical_root = SUPPLIER_SDS_DIR
    dirs: list[tuple[str, Path]] = []
    if canonical_root.exists():
        dirs.extend((path.name, path) for path in sorted(canonical_root.iterdir()) if path.is_dir())
    legacy_root = root if root != canonical_root else DATA_ROOT
    dirs.extend((path.name, path) for path in sorted(legacy_root.glob("supplier_sds*")) if path.is_dir())
    seen: set[Path] = set()
    unique: list[tuple[str, Path]] = []
    for name, path in dirs:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append((name, path))
    return unique


def _resolve_supplier_dir(root: Path, dirname: str) -> tuple[str, Path]:
    canonical = root / dirname
    if canonical.is_dir():
        return dirname, canonical
    canonical = root / "knowledge_base" / "supplier_sds" / dirname
    if canonical.is_dir():
        return dirname, canonical
    canonical = SUPPLIER_SDS_DIR / dirname
    if canonical.is_dir():
        return dirname, canonical
    legacy_name = _SUPPLIER_DIR_NAME_MAP.get(dirname, dirname)
    legacy = root / legacy_name
    return legacy_name, legacy


def summarize_supplier_reproducibility(
    data_root: str | Path,
    *,
    directories: Iterable[str] | None = None,
) -> dict[str, Any]:
    root = Path(data_root)
    supplier_dirs = (
        [_resolve_supplier_dir(root, dirname) for dirname in directories]
        if directories is not None
        else _default_supplier_dirs(root)
    )
    summary: dict[str, Any] = {"suppliers": {}}

    for dirname, directory in supplier_dirs:
        paths = sorted(directory.glob("*.json")) if directory.exists() else []
        counts = {
            "with_product_url": 0,
            "with_product_code": 0,
            "with_pipeline_status": 0,
            "with_snapshot": 0,
            "with_replayable_flag": 0,
            "replayable_true": 0,
            "with_search_query": 0,
            "with_capture_confidence": 0,
            "with_available_sections": 0,
            "with_unavailable_sections": 0,
        }
        completeness_counts = {"complete": 0, "partial": 0, "sparse": 0}
        source_capture_methods: dict[str, int] = {}
        missing_section_counts: dict[str, int] = {}
        unavailable_section_counts: dict[str, int] = {}

        for path in paths:
            record = json.loads(path.read_text(encoding="utf-8"))
            if _is_populated(record.get("product_url")):
                counts["with_product_url"] += 1
            if _is_populated(record.get("product_code")):
                counts["with_product_code"] += 1
            if _is_populated(record.get("crawl_pipeline_status")):
                counts["with_pipeline_status"] += 1
            if _is_populated(record.get("raw_html_snapshot_path")):
                counts["with_snapshot"] += 1
            if "crawl_registry_replayable" in record:
                counts["with_replayable_flag"] += 1
                if record.get("crawl_registry_replayable") is True:
                    counts["replayable_true"] += 1
            if _is_populated(record.get("supplier_search_query")):
                counts["with_search_query"] += 1
            if _is_populated(record.get("capture_confidence")):
                counts["with_capture_confidence"] += 1
            if _is_populated(record.get("crawl_available_sections")):
                counts["with_available_sections"] += 1
            if _is_populated(record.get("crawl_unavailable_sections")):
                counts["with_unavailable_sections"] += 1

            completeness_status = str(record.get("crawl_completeness_status") or "").strip().lower()
            if completeness_status in completeness_counts:
                completeness_counts[completeness_status] += 1

            for section in record.get("crawl_missing_sections") or []:
                name = str(section).strip()
                if name:
                    missing_section_counts[name] = missing_section_counts.get(name, 0) + 1
            for section in record.get("crawl_unavailable_sections") or []:
                name = str(section).strip()
                if name:
                    unavailable_section_counts[name] = unavailable_section_counts.get(name, 0) + 1

            method = str(record.get("source_capture_method") or "").strip()
            if method:
                source_capture_methods[method] = source_capture_methods.get(method, 0) + 1

        total = len(paths)
        summary["suppliers"][dirname] = {
            "total_records": total,
            "counts": counts,
            "rates": {
                key: round(value / total, 3) if total else 0.0
                for key, value in counts.items()
            },
            "completeness_counts": completeness_counts,
            "missing_section_counts": dict(sorted(missing_section_counts.items())),
            "unavailable_section_counts": dict(sorted(unavailable_section_counts.items())),
            "source_capture_methods": dict(sorted(source_capture_methods.items())),
        }

    return summary
