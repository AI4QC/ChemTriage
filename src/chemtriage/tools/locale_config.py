"""Global locale configuration and cross-locale deduplication for supplier crawling.

Supports normalising supplier product URLs to a preferred locale and
deduplicating records that refer to the same product across different
regional storefronts.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

# ── Locale policy ──────────────────────────────────────────────────
# As agreed with the advisor, only US and JP locales are supported.

SUPPORTED_LOCALES: tuple[str, ...] = ("US", "JP")
DEFAULT_LOCALE: str = "US"

# Regex patterns for locale segments in known supplier URLs.
_TCI_LOCALE_RE = re.compile(
    r"(https?://www\.tcichemicals\.com/)(?P<locale>[A-Z]{2})(/en/)",
    re.IGNORECASE,
)
_SIGMA_LOCALE_RE = re.compile(
    r"(https?://(?:www|b2b)\.sigmaaldrich\.com/)(?P<locale>[A-Z]{2})(/en/)",
    re.IGNORECASE,
)
_FISHER_LOCALE_RE = re.compile(
    r"(https?://www\.fishersci\.com/)(?P<locale>[a-z]{2})(/en/)",
    re.IGNORECASE,
)

_LOCALE_PATTERNS = (_TCI_LOCALE_RE, _SIGMA_LOCALE_RE, _FISHER_LOCALE_RE)


def extract_url_locale(url: str) -> str | None:
    """Return the two-letter locale code embedded in a supplier URL, or None."""
    for pattern in _LOCALE_PATTERNS:
        match = pattern.search(url)
        if match:
            return match.group("locale").upper()
    return None


def normalize_product_url_locale(
    url: str,
    *,
    preferred: str = DEFAULT_LOCALE,
) -> str:
    """Rewrite a supplier URL so the locale segment matches *preferred*.

    If the URL does not contain a recognised locale segment or the locale
    is already the preferred one, the URL is returned unchanged.
    """
    for pattern in _LOCALE_PATTERNS:
        match = pattern.search(url)
        if match:
            current = match.group("locale").upper()
            if current == preferred.upper():
                return url
            prefix = match.group(1)
            suffix = match.group(3)
            rest = url[match.end():]
            return f"{prefix}{preferred.upper()}{suffix}{rest}"
    return url


def is_supported_locale(locale: str) -> bool:
    """Return True when *locale* is in the allowlist."""
    return locale.upper() in SUPPORTED_LOCALES


def _record_dedup_key(record: Mapping[str, Any]) -> str | None:
    """Derive a deduplication key from a supplier record.

    Two records are considered duplicates if they share the same supplier
    + product_code (ignoring locale).
    """
    supplier = str(record.get("supplier") or "").strip().lower()
    product_code = str(record.get("product_code") or "").strip().upper()
    if not supplier or not product_code:
        return None
    return f"{supplier}:{product_code}"


def deduplicate_cross_locale_records(
    records: Sequence[Mapping[str, Any]],
    *,
    preferred_locale: str = DEFAULT_LOCALE,
) -> list[dict[str, Any]]:
    """Merge records that refer to the same product across different locales.

    When duplicates exist, the record whose URL matches *preferred_locale* wins.
    Fields present in one locale but absent in the other are merged.
    """
    by_key: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        key = _record_dedup_key(record)
        if key is None:
            # Cannot deduplicate — keep as-is.
            by_key.setdefault("__no_key__", []).append(dict(record))
            continue
        by_key.setdefault(key, []).append(dict(record))

    result: list[dict[str, Any]] = []
    for key, group in by_key.items():
        if key == "__no_key__" or len(group) == 1:
            result.extend(group)
            continue

        # Pick the preferred-locale record as base, merge others into it.
        preferred_record: dict[str, Any] | None = None
        others: list[dict[str, Any]] = []
        for record in group:
            url = str(record.get("product_url") or "")
            url_locale = extract_url_locale(url)
            if url_locale == preferred_locale.upper():
                preferred_record = record
            else:
                others.append(record)

        base = preferred_record if preferred_record is not None else group[0]
        merged = dict(base)
        merge_sources = others if preferred_record is not None else group[1:]
        for donor in merge_sources:
            for field_key, value in donor.items():
                if value in (None, "", [], {}):
                    continue
                if merged.get(field_key) in (None, "", [], {}):
                    merged[field_key] = value

        # Normalize URL to preferred locale.
        if "product_url" in merged:
            merged["product_url"] = normalize_product_url_locale(
                merged["product_url"], preferred=preferred_locale,
            )
        result.append(merged)

    return result
