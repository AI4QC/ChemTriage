"""Helpers for turning supplier/product records into retrieval text."""

from __future__ import annotations

from typing import Any, Mapping


_EXPOSURE_LIMIT_ORDER = ("osha_pel", "acgih_tlv", "niosh_rel", "niosh_idlh")


def _labelize_limit_key(key: str) -> str:
    """Convert stored exposure-limit keys into reader-friendly labels."""
    return key.replace("_", " ").upper()


def _stringify(value: Any) -> str:
    """Render a structured value into a stable single-line string."""
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        parts = [f"{key}: {value[key]}" for key in sorted(value) if value[key] not in (None, "", [], {})]
        return " | ".join(parts)
    if isinstance(value, (list, tuple, set)):
        parts = [_stringify(item) for item in value]
        return " | ".join(part for part in parts if part)
    return str(value)


def _first_present(entry: Mapping[str, Any], *keys: str) -> Any:
    """Return the first populated value for a list of equivalent keys."""
    for key in keys:
        value = entry.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def format_sds_entry_text(entry: Mapping[str, Any], *, default_name: str = "") -> str:
    """Build deterministic retrieval text from an SDS or supplier catalog record."""
    name = entry.get("name") or default_name or "unknown"
    supplier = entry.get("supplier") or "unknown"
    cas = entry.get("cas_number") or ""
    hazard_source = _first_present(entry, "ghs_hazard_codes", "ghs_classification") or []
    hazard_codes = _stringify(hazard_source).replace(" | ", ", ")
    signal = entry.get("signal_word") or ""
    flash_point = _first_present(entry, "flash_point_c", "flash_point")
    ld50 = _first_present(entry, "ld50_oral_rat_mg_kg", "ld50_oral_mgkg")
    storage_class = entry.get("storage_class")
    commercially_available = entry.get("commercially_available")
    handling_notes = _stringify(entry.get("handling_notes"))
    exposure_limits = entry.get("exposure_limits") or {}
    catalog_number = _first_present(entry, "product_code", "catalog_number", "supplier_catalog_number", "sku")
    package_sizes = _first_present(entry, "package_sizes", "package_size", "pack_size")
    offers = entry.get("offers")
    purity = _first_present(entry, "purity", "assay")
    grade = entry.get("grade")
    storage_temp = _first_present(entry, "storage_temp", "storage_temperature")
    unit_price = _first_present(entry, "unit_price_usd", "unit_price", "price_usd", "price")
    currency = entry.get("currency") or "USD"
    product_url = _first_present(entry, "product_url", "url")
    sds_url = entry.get("sds_url")
    synonyms = _stringify(entry.get("aliases") or entry.get("synonyms"))
    query_name = entry.get("query_name")
    product_title = entry.get("product_title")
    needs_review = entry.get("needs_review")
    capture_confidence = entry.get("capture_confidence")
    evidence_text = entry.get("evidence_text")
    evidence_url = entry.get("evidence_url")
    captured_at = entry.get("captured_at")
    source_capture_method = entry.get("source_capture_method")

    lines = [
        f"Chemical: {name}",
        f"Supplier: {supplier}",
        f"CAS: {cas}",
        f"GHS Hazard Codes: {hazard_codes}",
        f"Signal Word: {signal}",
    ]
    if query_name:
        lines.append(f"Search Query: {query_name}")
    if product_title:
        lines.append(f"Product Title: {product_title}")
    if catalog_number:
        lines.append(f"Catalog Number: {catalog_number}")
    if purity:
        lines.append(f"Purity: {purity}")
    if grade:
        lines.append(f"Grade: {grade}")
    if package_sizes:
        lines.append(f"Package Sizes: {_stringify(package_sizes)}")
    if offers:
        lines.append(f"Offers: {_stringify(offers)}")
    if storage_class:
        lines.append(f"Storage Class: {storage_class}")
    if storage_temp:
        lines.append(f"Storage Temperature: {storage_temp}")
    if commercially_available is not None:
        lines.append(
            f"Commercial Availability: {'yes' if commercially_available else 'no'}"
        )
    if unit_price not in (None, "", [], {}):
        lines.append(f"Unit Price: {unit_price} {currency}".strip())
    if flash_point is not None:
        lines.append(f"Flash Point: {flash_point}°C")
    if ld50 is not None:
        lines.append(f"LD50 (oral rat): {ld50} mg/kg")

    for key in _EXPOSURE_LIMIT_ORDER:
        value = exposure_limits.get(key)
        if value:
            lines.append(f"{_labelize_limit_key(key)}: {value}")
    for key in sorted(exposure_limits):
        if key in _EXPOSURE_LIMIT_ORDER:
            continue
        value = exposure_limits.get(key)
        if value:
            lines.append(f"{_labelize_limit_key(key)}: {value}")

    if synonyms:
        lines.append(f"Aliases: {synonyms}")
    if product_url:
        lines.append(f"Product URL: {product_url}")
    if sds_url:
        lines.append(f"SDS URL: {sds_url}")
    if source_capture_method:
        lines.append(f"Capture Method: {source_capture_method}")
    if capture_confidence is not None:
        lines.append(f"Capture Confidence: {capture_confidence}")
    if needs_review is not None:
        lines.append(f"Needs Review: {'yes' if needs_review else 'no'}")
    if evidence_text:
        lines.append(f"Evidence Summary: {evidence_text}")
    if evidence_url:
        lines.append(f"Evidence URL: {evidence_url}")
    if captured_at:
        lines.append(f"Captured At: {captured_at}")
    lines.append(f"Handling notes: {handling_notes}")
    return "\n".join(lines)
