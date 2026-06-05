"""Audit fallback PubChem/name-hint readiness for supplier discovery."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from chemconsensus.paths import SUPPLIER_SDS_DIR


def _resolve_base_dir(root: Path, base_dir: str) -> Path:
    direct = root / base_dir
    if direct.is_dir():
        return direct
    canonical_name = "base" if base_dir == "supplier_sds" else base_dir
    canonical = root / "knowledge_base" / "supplier_sds" / canonical_name
    if canonical.is_dir():
        return canonical
    canonical = SUPPLIER_SDS_DIR / canonical_name
    if canonical.is_dir():
        return canonical
    return direct


def summarize_supplier_name_hint_coverage(
    data_root: str | Path,
    *,
    base_dir: str = "supplier_sds",
) -> dict[str, Any]:
    root = Path(data_root)
    base_path = _resolve_base_dir(root, base_dir)

    total_records = 0
    with_synonyms = 0
    with_iupac_name = 0
    with_name_hint_field = 0
    with_hint_source = 0
    with_hint_timestamp = 0
    ready_records = 0
    variant_ready_records = 0
    canonical_only_records = 0
    missing_details: list[dict[str, str]] = []

    for path in sorted(base_path.glob("*.json")):
        total_records += 1
        payload = json.loads(path.read_text(encoding="utf-8"))
        name = str(payload.get("name") or path.stem.replace("_", " ")).strip()
        synonyms = payload.get("synonyms")
        iupac_name = str(payload.get("iupac_name") or "").strip()
        name_hints = payload.get("name_hints")
        hint_source = str(payload.get("name_hint_source") or "").strip()
        hint_timestamp = str(payload.get("name_hint_updated_at") or "").strip()

        has_synonyms = isinstance(synonyms, list) and bool(synonyms)
        has_iupac_name = bool(iupac_name)
        has_name_hint_field = isinstance(name_hints, list)
        has_variant_hints = has_name_hint_field and bool(name_hints)
        has_hint_source = bool(hint_source)
        has_hint_timestamp = bool(hint_timestamp)

        if has_synonyms:
            with_synonyms += 1
        if has_iupac_name:
            with_iupac_name += 1
        if has_name_hint_field:
            with_name_hint_field += 1
        if has_hint_source:
            with_hint_source += 1
        if has_hint_timestamp:
            with_hint_timestamp += 1
        if has_name_hint_field and has_hint_source and has_hint_timestamp:
            ready_records += 1
            if has_variant_hints:
                variant_ready_records += 1
            else:
                canonical_only_records += 1
        else:
            missing_details.append(
                {
                    "name": name,
                    "slug": path.stem,
                    "missing": ",".join(
                        part
                        for part, present in (
                            ("synonyms", has_synonyms),
                            ("iupac_name", has_iupac_name),
                            ("name_hints", has_name_hint_field),
                            ("name_hint_source", has_hint_source),
                            ("name_hint_updated_at", has_hint_timestamp),
                        )
                        if not present
                    ),
                }
            )

    return {
        "total_records": total_records,
        "with_synonyms": with_synonyms,
        "with_iupac_name": with_iupac_name,
        "with_name_hint_field": with_name_hint_field,
        "variant_ready_records": variant_ready_records,
        "canonical_only_records": canonical_only_records,
        "with_name_hint_source": with_hint_source,
        "with_name_hint_updated_at": with_hint_timestamp,
        "ready_records": ready_records,
        "missing_records": total_records - ready_records,
        "rates": {
            "synonyms": round(with_synonyms / total_records, 3) if total_records else 0.0,
            "iupac_name": round(with_iupac_name / total_records, 3) if total_records else 0.0,
            "name_hints": round(with_name_hint_field / total_records, 3) if total_records else 0.0,
            "variant_ready": round(variant_ready_records / total_records, 3) if total_records else 0.0,
            "ready": round(ready_records / total_records, 3) if total_records else 0.0,
        },
        "missing_details": missing_details,
        "action_items": [
            {
                "kind": "backfill_pubchem_name_hints",
                "count": total_records - ready_records,
                "message": "Run PubChem name-hint backfill for fallback records missing deterministic search hints.",
                "targets": [item["slug"] for item in missing_details],
            }
        ]
        if total_records - ready_records
        else [],
    }


def render_supplier_name_hint_coverage_markdown(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Supplier Name Hint Coverage",
        "",
        f"- Total fallback records: {int(summary.get('total_records') or 0)}",
        f"- Ready records: {int(summary.get('ready_records') or 0)}",
        f"- Variant-ready records: {int(summary.get('variant_ready_records') or 0)}",
        f"- Canonical-only records: {int(summary.get('canonical_only_records') or 0)}",
        f"- Records with synonyms: {int(summary.get('with_synonyms') or 0)}",
        f"- Records with IUPAC name: {int(summary.get('with_iupac_name') or 0)}",
        f"- Records with cached name_hints field: {int(summary.get('with_name_hint_field') or 0)}",
    ]

    missing_details = summary.get("missing_details")
    if isinstance(missing_details, list) and missing_details:
        lines.extend(["", "## Missing Name Hint Metadata", ""])
        for item in missing_details[:25]:
            if not isinstance(item, Mapping):
                continue
            lines.append(f"- {item.get('name')}: {item.get('missing')}")

    action_items = summary.get("action_items")
    if isinstance(action_items, list) and action_items:
        lines.extend(["", "## Next Actions", ""])
        for item in action_items:
            if not isinstance(item, Mapping):
                continue
            message = str(item.get("message") or "").strip()
            if message:
                lines.append(f"- {message}")

    return "\n".join(lines) + "\n"
