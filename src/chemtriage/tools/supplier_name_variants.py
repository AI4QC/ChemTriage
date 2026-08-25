"""Shared helper utilities for supplier search name variants.

This module keeps discovery deterministic:
- prefer local fallback/PubChem-derived name hints
- keep variant counts bounded
- filter noisy identifiers that hurt search precision
"""

from __future__ import annotations

import re
from typing import Any, Mapping

_CAS_RE = re.compile(r"(?<!\d)\d{2,7}-\d{2}-\d(?!\d)")
_FORMULA_RE = re.compile(r"^(?:[A-Z][a-z]?\d*){2,}$")


def _normalize_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _looks_like_identifier(value: str) -> bool:
    text = _normalize_spaces(value)
    if not text:
        return True
    if _CAS_RE.fullmatch(text):
        return True
    if _FORMULA_RE.fullmatch(text):
        return True
    if len(text) > 120:
        return True
    if not re.search(r"[A-Za-z]", text):
        return True
    return False


def _looks_useful_as_search_variant(value: str, canonical_name: str) -> bool:
    text = _normalize_spaces(value)
    if _looks_like_identifier(text):
        return False
    if text.lower() == canonical_name.lower():
        return False
    if len(text) < 3:
        return False
    token_count = len(re.findall(r"[A-Za-z0-9]+", text))
    if token_count > 10:
        return False
    return True


def extract_fallback_name_hints(fallback_record: Mapping[str, Any] | None, canonical_name: str) -> list[str]:
    if not fallback_record:
        return []

    hints: list[str] = []
    cached_hints = fallback_record.get("name_hints")
    if isinstance(cached_hints, list):
        for hint in cached_hints:
            value = _normalize_spaces(str(hint or ""))
            if _looks_useful_as_search_variant(value, canonical_name):
                hints.append(value)

    for field in ("iupac_name", "title", "product_name", "supplier_product_name"):
        value = _normalize_spaces(str(fallback_record.get(field) or ""))
        if _looks_useful_as_search_variant(value, canonical_name):
            hints.append(value)

    synonyms = fallback_record.get("synonyms")
    if isinstance(synonyms, list):
        for synonym in synonyms:
            value = _normalize_spaces(str(synonym or ""))
            if _looks_useful_as_search_variant(value, canonical_name):
                hints.append(value)

    deduped: list[str] = []
    seen: set[str] = set()
    for hint in hints:
        key = hint.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(hint)
    return deduped


def build_supplier_name_variants(
    reagent_name: str,
    *,
    fallback_record: Mapping[str, Any] | None = None,
    static_aliases: tuple[str, ...] = (),
    include_basic_transforms: bool = True,
    replacement_rules: tuple[tuple[str, str], ...] = (),
    max_fallback_hints: int = 6,
) -> list[str]:
    variants: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        normalized = _normalize_spaces(value)
        if not normalized:
            return
        key = normalized.lower()
        if key in seen:
            return
        seen.add(key)
        variants.append(normalized)

    canonical = _normalize_spaces(reagent_name)
    add(canonical)

    if include_basic_transforms:
        add(canonical.replace("-", " "))
        add(canonical.replace("tert-", "t-"))
        add(canonical.replace("tert", "t"))
        add(canonical.replace("n-", "n "))
        add(canonical.replace(",", " "))

    for alias in static_aliases:
        add(alias)

    lower = canonical.lower()
    for old, new in replacement_rules:
        if lower.startswith(old):
            add(new + canonical[len(old) :])

    fallback_hints = extract_fallback_name_hints(fallback_record, canonical)
    for hint in fallback_hints[:max_fallback_hints]:
        add(hint)

    return variants
