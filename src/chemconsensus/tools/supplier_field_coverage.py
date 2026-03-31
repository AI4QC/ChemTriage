"""Supplier field coverage summaries for structured catalog records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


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


def _is_populated(value: Any) -> bool:
    return value not in (None, "", [], {})


def summarize_supplier_field_coverage(
    data_root: str | Path,
    *,
    directories: Iterable[str] | None = None,
    fields: Iterable[str] = DEFAULT_COVERAGE_FIELDS,
) -> dict[str, Any]:
    root = Path(data_root)
    field_list = tuple(fields)
    dir_names = tuple(directories) if directories is not None else tuple(sorted(path.name for path in root.glob("supplier_sds*") if path.is_dir()))

    summary: dict[str, Any] = {"fields": list(field_list), "suppliers": {}}
    for dirname in dir_names:
        directory = root / dirname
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
