"""Helpers for turning supplier SDS JSON entries into retrieval text."""

from __future__ import annotations

from typing import Any, Mapping


_EXPOSURE_LIMIT_ORDER = ("osha_pel", "acgih_tlv", "niosh_rel", "niosh_idlh")


def _labelize_limit_key(key: str) -> str:
    """Convert stored exposure-limit keys into reader-friendly labels."""
    return key.replace("_", " ").upper()


def format_sds_entry_text(entry: Mapping[str, Any], *, default_name: str = "") -> str:
    """Build deterministic retrieval text from an SDS JSON record."""
    name = entry.get("name") or default_name or "unknown"
    supplier = entry.get("supplier") or "unknown"
    cas = entry.get("cas_number") or ""
    hazard_codes = ", ".join(str(code) for code in (entry.get("ghs_hazard_codes") or []))
    signal = entry.get("signal_word") or ""
    flash_point = entry.get("flash_point_c")
    ld50 = entry.get("ld50_oral_rat_mg_kg")
    storage_class = entry.get("storage_class")
    commercially_available = entry.get("commercially_available")
    handling_notes = " | ".join(str(note) for note in (entry.get("handling_notes") or []))
    exposure_limits = entry.get("exposure_limits") or {}

    lines = [
        f"Chemical: {name}",
        f"Supplier: {supplier}",
        f"CAS: {cas}",
        f"GHS Hazard Codes: {hazard_codes}",
        f"Signal Word: {signal}",
    ]
    if storage_class:
        lines.append(f"Storage Class: {storage_class}")
    if commercially_available is not None:
        lines.append(
            f"Commercial Availability: {'yes' if commercially_available else 'no'}"
        )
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

    lines.append(f"Handling notes: {handling_notes}")
    return "\n".join(lines)
