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
        parts = [f"{key}: {_stringify(value[key])}" for key in sorted(value) if value[key] not in (None, "", [], {})]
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
    boiling_point = _first_present(entry, "boiling_point_c", "boiling_point")
    density = _first_present(entry, "density_g_ml", "density")
    ld50 = _first_present(entry, "ld50_oral_rat_mg_kg", "ld50_oral_mgkg")
    storage_class = entry.get("storage_class")
    transport_hazard_class = entry.get("transport_hazard_class")
    transport_hazard_name = entry.get("transport_hazard_name")
    transport_packing_group = entry.get("transport_packing_group")
    transport_shipping_name = entry.get("transport_shipping_name")
    transport_un_number = entry.get("transport_un_number")
    hs_number = entry.get("hs_number")
    commercially_available = entry.get("commercially_available")
    handling_notes = _stringify(entry.get("handling_notes"))
    exposure_limits = entry.get("exposure_limits") or {}
    catalog_number = _first_present(entry, "product_code", "catalog_number", "supplier_catalog_number", "sku")
    package_sizes = _first_present(entry, "package_sizes", "package_size", "pack_size")
    offers = entry.get("offers")
    supplier_sku_variants = entry.get("supplier_sku_variants")
    purity = _first_present(entry, "purity", "assay")
    purity_basis = entry.get("purity_basis")
    grade = entry.get("grade")
    active_metal = entry.get("active_metal")
    metal_content_percent = entry.get("metal_content_percent") or entry.get("metal_loading_percent")
    support_material = entry.get("support_material")
    supported_catalyst = entry.get("supported_catalyst")
    physical_form = _first_present(entry, "physical_form", "form")
    storage_temp = _first_present(entry, "storage_temp", "storage_temperature")
    unit_price = _first_present(entry, "unit_price_usd", "unit_price", "price_usd", "price")
    currency = entry.get("currency") or "USD"
    product_url = _first_present(entry, "product_url", "url")
    sds_url = entry.get("sds_url")
    synonyms = _stringify(entry.get("aliases") or entry.get("synonyms"))
    molecular_formula = entry.get("molecular_formula")
    molecular_weight = entry.get("molecular_weight")
    reaxys_registry_number = entry.get("reaxys_registry_number")
    pubchem_substance_id = entry.get("pubchem_substance_id")
    mdl_number = entry.get("mdl_number")
    product_documents = entry.get("product_documents")
    product_categories = entry.get("product_categories")
    query_name = entry.get("query_name")
    product_title = entry.get("product_title")
    needs_review = entry.get("needs_review")
    review_reasons = entry.get("review_reasons")
    condition_to_avoid = entry.get("condition_to_avoid")
    capture_status = entry.get("capture_status")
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
    if purity_basis:
        lines.append(f"Purity Basis: {purity_basis}")
    if grade:
        lines.append(f"Grade: {grade}")
    if molecular_formula:
        lines.append(f"Molecular Formula: {molecular_formula}")
    if molecular_weight not in (None, "", [], {}):
        lines.append(f"Molecular Weight: {molecular_weight}")
    if reaxys_registry_number:
        lines.append(f"Reaxys Registry Number: {reaxys_registry_number}")
    if pubchem_substance_id:
        lines.append(f"PubChem Substance ID: {pubchem_substance_id}")
    if mdl_number:
        lines.append(f"MDL Number: {mdl_number}")
    if active_metal:
        lines.append(f"Active Metal: {active_metal}")
    if metal_content_percent:
        lines.append(f"Metal Content: {metal_content_percent}")
    if support_material:
        lines.append(f"Support Material: {support_material}")
    if supported_catalyst is not None:
        lines.append(f"Supported Catalyst: {'yes' if supported_catalyst else 'no'}")
    if physical_form:
        lines.append(f"Physical Form: {physical_form}")
    if package_sizes:
        lines.append(f"Package Sizes: {_stringify(package_sizes)}")
    if offers:
        lines.append(f"Offers: {_stringify(offers)}")
    if supplier_sku_variants:
        lines.append(f"Supplier SKU Variants: {_stringify(supplier_sku_variants)}")
    if storage_class:
        lines.append(f"Storage Class: {storage_class}")
    if storage_temp:
        lines.append(f"Storage Temperature: {storage_temp}")
    if condition_to_avoid:
        lines.append(f"Condition To Avoid: {condition_to_avoid}")
    if transport_un_number:
        lines.append(f"UN Number: {transport_un_number}")
    if transport_hazard_class:
        hazard_label = transport_hazard_class
        if transport_hazard_name:
            hazard_label = f"{hazard_label} ({transport_hazard_name})"
        lines.append(f"Transport Hazard Class: {hazard_label}")
    if transport_packing_group:
        lines.append(f"Transport Packing Group: {transport_packing_group}")
    if transport_shipping_name:
        lines.append(f"Proper Shipping Name: {transport_shipping_name}")
    if hs_number:
        lines.append(f"HS Number: {hs_number}")
    if commercially_available is not None:
        lines.append(
            f"Commercial Availability: {'yes' if commercially_available else 'no'}"
        )
    if unit_price not in (None, "", [], {}):
        lines.append(f"Unit Price: {unit_price} {currency}".strip())
    if flash_point is not None:
        lines.append(f"Flash Point: {flash_point}°C")
    if boiling_point is not None:
        lines.append(f"Boiling Point: {boiling_point}°C")
    if density is not None:
        lines.append(f"Density: {density} g/mL")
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
    if product_documents:
        lines.append(f"Product Documents: {_stringify(product_documents)}")
    if product_categories:
        lines.append(f"Product Categories: {_stringify(product_categories)}")
    if product_url:
        lines.append(f"Product URL: {product_url}")
    if sds_url:
        lines.append(f"SDS URL: {sds_url}")
    if source_capture_method:
        lines.append(f"Capture Method: {source_capture_method}")
    if capture_status:
        lines.append(f"Capture Status: {capture_status}")
    if capture_confidence is not None:
        lines.append(f"Capture Confidence: {capture_confidence}")
    if needs_review is not None:
        lines.append(f"Needs Review: {'yes' if needs_review else 'no'}")
    if review_reasons:
        lines.append(f"Review Reasons: {_stringify(review_reasons)}")
    if evidence_text:
        lines.append(f"Evidence Summary: {evidence_text}")
    if evidence_url:
        lines.append(f"Evidence URL: {evidence_url}")
    if captured_at:
        lines.append(f"Captured At: {captured_at}")
    lines.append(f"Handling notes: {handling_notes}")
    return "\n".join(lines)
