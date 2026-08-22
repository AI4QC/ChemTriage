"""Helpers for turning instrument specification records into retrieval text."""

from __future__ import annotations

from typing import Any, Mapping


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


def format_instrument_entry_text(entry: Mapping[str, Any], *, default_name: str = "") -> str:
    """Build deterministic retrieval text from an instrument JSON/YAML record."""
    name = entry.get("name") or default_name or "unknown instrument"
    manufacturer = entry.get("manufacturer") or entry.get("vendor") or entry.get("brand") or ""
    model = entry.get("model") or entry.get("model_number") or entry.get("sku") or ""
    category = entry.get("category") or entry.get("instrument_type") or entry.get("type") or ""
    aliases = _stringify(entry.get("aliases") or entry.get("alternate_names"))
    location = entry.get("location") or entry.get("lab_location") or ""
    quantity = entry.get("quantity")
    available = entry.get("available")

    operating_limits = entry.get("operating_limits") or {}
    limit_fields = [
        ("max_temp_c", "Max Temperature"),
        ("min_temp_c", "Min Temperature"),
        ("max_pressure_bar", "Max Pressure"),
        ("min_pressure_bar", "Min Pressure"),
        ("max_rpm", "Max RPM"),
        ("min_rpm", "Min RPM"),
        ("max_volume_ml", "Max Volume"),
        ("max_volume_l", "Max Volume"),
    ]
    limit_lines: list[str] = []
    for key, label in limit_fields:
        value = operating_limits.get(key, entry.get(key))
        if value not in (None, "", [], {}):
            suffix = ""
            if key.endswith("_c"):
                suffix = "°C"
            elif key.endswith("_bar"):
                suffix = " bar"
            elif key.endswith("_rpm"):
                suffix = " rpm"
            elif key.endswith("_ml"):
                suffix = " mL"
            elif key.endswith("_l"):
                suffix = " L"
            limit_lines.append(f"{label}: {value}{suffix}")

    compatible_materials = _stringify(entry.get("compatible_materials"))
    incompatible_materials = _stringify(entry.get("incompatible_materials"))
    incompatible_conditions = _stringify(entry.get("incompatible_conditions"))
    required_ppe = _stringify(entry.get("required_ppe"))
    maintenance_status = entry.get("maintenance_status") or ""
    calibration_interval = entry.get("calibration_interval_days")
    maintenance_notes = _stringify(entry.get("maintenance_notes"))
    operating_notes = _stringify(entry.get("operating_notes"))
    safety_notes = _stringify(entry.get("safety_notes"))
    manual_url = entry.get("manual_url") or ""
    sop_refs = _stringify(entry.get("sop_references") or entry.get("sop_refs"))

    lines = [f"Instrument: {name}"]
    if manufacturer:
        lines.append(f"Manufacturer: {manufacturer}")
    if model:
        lines.append(f"Model: {model}")
    if category:
        lines.append(f"Category: {category}")
    if aliases:
        lines.append(f"Aliases: {aliases}")
    if location:
        lines.append(f"Location: {location}")
    if quantity not in (None, "", [], {}):
        lines.append(f"Quantity: {quantity}")
    if available is not None:
        lines.append(f"Available: {'yes' if available else 'no'}")
    if limit_lines:
        lines.append("Operating Limits: " + " | ".join(limit_lines))
    if compatible_materials:
        lines.append(f"Compatible Materials: {compatible_materials}")
    if incompatible_materials:
        lines.append(f"Incompatible Materials: {incompatible_materials}")
    if incompatible_conditions:
        lines.append(f"Incompatible Conditions: {incompatible_conditions}")
    if required_ppe:
        lines.append(f"Required PPE: {required_ppe}")
    if maintenance_status:
        lines.append(f"Maintenance Status: {maintenance_status}")
    if calibration_interval not in (None, "", [], {}):
        lines.append(f"Calibration Interval: {calibration_interval} days")
    if maintenance_notes:
        lines.append(f"Maintenance Notes: {maintenance_notes}")
    if operating_notes:
        lines.append(f"Operating Notes: {operating_notes}")
    if safety_notes:
        lines.append(f"Safety Notes: {safety_notes}")
    if sop_refs:
        lines.append(f"SOP References: {sop_refs}")
    if manual_url:
        lines.append(f"Manual URL: {manual_url}")
    return "\n".join(lines)
