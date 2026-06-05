"""Supplier field coverage summaries for structured catalog records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from chemconsensus.paths import DATA_ROOT, SUPPLIER_SDS_DIR


DEFAULT_COVERAGE_FIELDS: tuple[str, ...] = (
    "package_sizes",
    "offers",
    "purity",
    "grade",
    "physical_form",
    "storage_class",
    "storage_temp",
    "transport_hazard_class",
    "transport_shipping_name",
    "ghs_hazard_codes",
    "signal_word",
    "flash_point_c",
    "boiling_point_c",
    "density_g_ml",
)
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


def summarize_supplier_field_coverage(
    data_root: str | Path,
    *,
    directories: Iterable[str] | None = None,
    fields: Iterable[str] = DEFAULT_COVERAGE_FIELDS,
) -> dict[str, Any]:
    root = Path(data_root)
    field_list = tuple(fields)
    supplier_dirs = (
        [_resolve_supplier_dir(root, dirname) for dirname in directories]
        if directories is not None
        else _default_supplier_dirs(root)
    )

    summary: dict[str, Any] = {"fields": list(field_list), "suppliers": {}}
    for dirname, directory in supplier_dirs:
        paths = sorted(directory.glob("*.json")) if directory.exists() else []
        counts = {field: 0 for field in field_list}
        missing_all = 0
        for path in paths:
            record = json.loads(path.read_text(encoding="utf-8"))
            populated_any = False
            for field in field_list:
                if _is_populated(record.get(field)):
                    counts[field] += 1
                    populated_any = True
            if not populated_any:
                missing_all += 1

        total = len(paths)
        summary["suppliers"][dirname] = {
            "total_records": total,
            "missing_all_fields": missing_all,
            "counts": counts,
            "rates": {
                field: round(counts[field] / total, 3) if total else 0.0
                for field in field_list
            },
        }
    return summary
