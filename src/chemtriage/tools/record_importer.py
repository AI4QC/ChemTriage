"""Import structured supplier and instrument records into normalized JSON files."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping


def _split_multi(value: Any) -> list[str]:
    """Split a tabular multi-value field into a normalized list of strings."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text:
        return []
    parts = re.split(r"[|;,]\s*", text)
    return [part.strip() for part in parts if part.strip()]


def _coerce_bool(value: Any) -> bool | None:
    """Normalize loosely typed boolean fields."""
    if value in (None, "", [], {}):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "yes", "y", "1", "available", "in stock"}:
        return True
    if text in {"false", "no", "n", "0", "unavailable", "out of stock"}:
        return False
    return None


def _coerce_float(value: Any) -> float | None:
    """Convert numeric-looking text into float."""
    if value in (None, "", [], {}):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        return None


def _drop_empty(value: Any) -> Any:
    """Recursively drop empty values from a structured record."""
    if isinstance(value, dict):
        cleaned = {k: _drop_empty(v) for k, v in value.items()}
        return {k: v for k, v in cleaned.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        cleaned = [_drop_empty(v) for v in value]
        return [v for v in cleaned if v not in (None, "", [], {})]
    return value


def slugify_record_name(name: str, *, fallback: str = "record") -> str:
    """Build a filesystem-safe stem for a normalized record."""
    text = re.sub(r"[^\w\-]+", "_", name.strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    return text or fallback


def load_structured_records(path: str | Path) -> list[dict[str, Any]]:
    """Load CSV, JSON, or JSONL records from disk."""
    input_path = Path(path)
    suffix = input_path.suffix.lower()

    if suffix == ".csv":
        with open(input_path, newline="", encoding="utf-8") as fh:
            return [dict(row) for row in csv.DictReader(fh)]

    if suffix == ".jsonl":
        rows: list[dict[str, Any]] = []
        with open(input_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("JSONL input must contain one object per line.")
                rows.append(record)
        return rows

    if suffix == ".json":
        data = json.loads(input_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return [data]
        if isinstance(data, list) and all(isinstance(item, dict) for item in data):
            return list(data)
        raise ValueError("JSON input must be an object or a list of objects.")

    raise ValueError(f"Unsupported input type: {input_path.suffix}")


def normalize_supplier_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Map a supplier export row into the repository's supplier JSON schema."""
    offers = record.get("offers")
    package_sizes = _split_multi(record.get("package_sizes") or record.get("pack_sizes") or record.get("size"))
    if not package_sizes and isinstance(offers, list):
        package_sizes = [
            str(offer.get("package_size")).strip()
            for offer in offers
            if isinstance(offer, Mapping) and str(offer.get("package_size", "")).strip()
        ]

    normalized = {
        "name": record.get("name") or record.get("chemical") or record.get("reagent"),
        "query_name": record.get("query_name"),
        "supplier": record.get("supplier") or record.get("vendor"),
        "capture_status": record.get("capture_status"),
        "product_title": record.get("product_title"),
        "cas_number": record.get("cas_number") or record.get("cas") or record.get("cas_no"),
        "product_code": record.get("product_code") or record.get("catalog_number") or record.get("sku"),
        "package_sizes": package_sizes,
        "offers": offers if isinstance(offers, list) else None,
        "supplier_sku_variants": _split_multi(record.get("supplier_sku_variants") or record.get("sku_variants")),
        "purity": record.get("purity") or record.get("assay"),
        "purity_basis": record.get("purity_basis"),
        "grade": record.get("grade"),
        "active_metal": record.get("active_metal"),
        "metal_content_percent": record.get("metal_content_percent") or record.get("metal_loading_percent"),
        "support_material": record.get("support_material"),
        "supported_catalyst": _coerce_bool(record.get("supported_catalyst")),
        "commercially_available": _coerce_bool(record.get("commercially_available") or record.get("available")),
        "unit_price": record.get("unit_price") or record.get("price") or record.get("price_usd"),
        "currency": record.get("currency"),
        "product_url": record.get("product_url") or record.get("url"),
        "sds_url": record.get("sds_url"),
        "ghs_hazard_codes": _split_multi(record.get("ghs_hazard_codes") or record.get("ghs_codes")),
        "signal_word": record.get("signal_word"),
        "synonyms": _split_multi(record.get("synonyms") or record.get("aliases")),
        "molecular_formula": record.get("molecular_formula"),
        "molecular_weight": _coerce_float(record.get("molecular_weight")),
        "reaxys_registry_number": record.get("reaxys_registry_number"),
        "pubchem_substance_id": record.get("pubchem_substance_id"),
        "mdl_number": record.get("mdl_number"),
        "product_documents": record.get("product_documents") if isinstance(record.get("product_documents"), Mapping) else None,
        "product_categories": _split_multi(record.get("product_categories")),
        "flash_point_c": _coerce_float(record.get("flash_point_c") or record.get("flash_point")),
        "boiling_point_c": _coerce_float(record.get("boiling_point_c") or record.get("boiling_point")),
        "density_g_ml": _coerce_float(record.get("density_g_ml") or record.get("density")),
        "physical_form": record.get("physical_form") or record.get("form"),
        "ld50_oral_rat_mg_kg": _coerce_float(record.get("ld50_oral_rat_mg_kg") or record.get("ld50_oral_mgkg")),
        "storage_class": record.get("storage_class"),
        "storage_temp": record.get("storage_temp") or record.get("storage_temperature"),
        "condition_to_avoid": record.get("condition_to_avoid"),
        "transport_un_number": record.get("transport_un_number") or record.get("un_number"),
        "transport_hazard_class": record.get("transport_hazard_class"),
        "transport_hazard_name": record.get("transport_hazard_name"),
        "transport_packing_group": record.get("transport_packing_group"),
        "transport_shipping_name": record.get("transport_shipping_name"),
        "hs_number": record.get("hs_number"),
        "handling_notes": _split_multi(record.get("handling_notes") or record.get("notes")),
        "review_reasons": _split_multi(record.get("review_reasons") or record.get("quality_review_reasons")),
        "needs_review": _coerce_bool(record.get("needs_review")),
        "capture_confidence": _coerce_float(record.get("capture_confidence")),
        "evidence_text": record.get("evidence_text"),
        "evidence_url": record.get("evidence_url"),
        "captured_at": record.get("captured_at"),
        "source_capture_method": record.get("source_capture_method"),
    }

    exposure_limits: dict[str, Any] = {}
    for source_key in ("osha_pel", "acgih_tlv", "niosh_rel", "niosh_idlh"):
        value = record.get(source_key)
        if value not in (None, "", [], {}):
            exposure_limits[source_key] = value
    if exposure_limits:
        normalized["exposure_limits"] = exposure_limits

    return _drop_empty(normalized)


def normalize_instrument_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Map an instrument inventory/spec row into the normalized instrument schema."""
    operating_limits = {
        "max_temp_c": _coerce_float(record.get("max_temp_c")),
        "min_temp_c": _coerce_float(record.get("min_temp_c")),
        "max_pressure_bar": _coerce_float(record.get("max_pressure_bar")),
        "min_pressure_bar": _coerce_float(record.get("min_pressure_bar")),
        "max_rpm": _coerce_float(record.get("max_rpm")),
        "max_volume_ml": _coerce_float(record.get("max_volume_ml")),
        "max_volume_l": _coerce_float(record.get("max_volume_l")),
    }
    normalized = {
        "name": record.get("name") or record.get("instrument"),
        "manufacturer": record.get("manufacturer") or record.get("vendor") or record.get("brand"),
        "model": record.get("model") or record.get("model_number"),
        "category": record.get("category") or record.get("instrument_type") or record.get("type"),
        "aliases": _split_multi(record.get("aliases") or record.get("alternate_names")),
        "location": record.get("location") or record.get("lab_location"),
        "quantity": record.get("quantity"),
        "available": _coerce_bool(record.get("available")),
        "required_ppe": _split_multi(record.get("required_ppe")),
        "compatible_materials": _split_multi(record.get("compatible_materials")),
        "incompatible_materials": _split_multi(record.get("incompatible_materials")),
        "incompatible_conditions": _split_multi(record.get("incompatible_conditions")),
        "maintenance_status": record.get("maintenance_status"),
        "maintenance_notes": _split_multi(record.get("maintenance_notes")),
        "operating_notes": _split_multi(record.get("operating_notes")),
        "safety_notes": _split_multi(record.get("safety_notes")),
        "manual_url": record.get("manual_url"),
        "sop_references": _split_multi(record.get("sop_references") or record.get("sop_refs")),
        "calibration_interval_days": _coerce_float(record.get("calibration_interval_days")),
        "operating_limits": _drop_empty(operating_limits),
    }
    return _drop_empty(normalized)


def write_normalized_records(
    records: Iterable[Mapping[str, Any]],
    *,
    kind: str,
    output_dir: str | Path,
) -> list[Path]:
    """Normalize and persist records as one JSON file per record."""
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    normalizer = normalize_supplier_record if kind == "supplier" else normalize_instrument_record
    written: list[Path] = []
    for index, record in enumerate(records, start=1):
        normalized = normalizer(record)
        name = str(normalized.get("name") or f"{kind}_{index}")
        stem = slugify_record_name(name, fallback=f"{kind}_{index}")
        destination = output_path / f"{stem}.json"
        destination.write_text(json.dumps(normalized, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(destination)
    return written
