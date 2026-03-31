"""Fisher Scientific supplier adapter and product page parser."""

from __future__ import annotations

import html
import json
from functools import lru_cache
import re
from typing import Any, Iterable, Mapping

import requests
from bs4 import BeautifulSoup

from chemconsensus.tools.supplier_browser import fetch_page_html

_FISHER_BASE_URL = "https://www.fishersci.com"
_FISHER_SEARCH_URL = f"{_FISHER_BASE_URL}/us/en/catalog/search/products"
_FISHER_ITEMS_MARKER = "_productServiceResponse.items ="
_FISHER_SIGNAL_RE = re.compile(r"\b(DANGER|WARNING|CAUTION)\b", re.IGNORECASE)
_FISHER_HAZARD_RE = re.compile(r"\bH\d{3}(?:\s*\+\s*H\d{3})?[A-Z]?\b")
_FISHER_FLOAT_RE = re.compile(r"-?\d+(?:\.\d+)?")
_DOT_CLASS_RE = re.compile(r"(?:DOT\s+Class|Transport\s+Hazard\s+Class)\s*:?\s*(?P<class>\d+(?:\.\d+)?)", re.IGNORECASE)
_DOT_PACKING_GROUP_RE = re.compile(r"Pack(?:ing|aging)\s+Group\s*:?\s*(?P<group>[IVX]+)", re.IGNORECASE)
_DOT_SHIPPING_NAME_RE = re.compile(r"Proper\s+Shipping\s+Name\s*:?\s*(?P<name>[^;]+)", re.IGNORECASE)
_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _normalize_code(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _strip_markup(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    text = html.unescape(str(value))
    return BeautifulSoup(text, "html.parser").get_text(" ", strip=True)


def _extract_float(value: Any) -> float | None:
    text = _strip_markup(value)
    match = _FISHER_FLOAT_RE.search(text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _extract_density_float(value: Any) -> float | None:
    text = _strip_markup(value)
    if not text:
        return None

    lowered = text.lower()
    unit_markers = ("g/cm", "g/ml", "g per ml", "specific gravity", "sp. gr", "sp gr")
    if "%" in lowered and not any(marker in lowered for marker in unit_markers):
        return None

    matches = []
    for match in _FISHER_FLOAT_RE.finditer(text):
        try:
            number = float(match.group(0))
        except ValueError:
            continue
        if 0.0 < number <= 25.0:
            matches.append(number)
    if not matches:
        return None
    return matches[0]


def _normalize_storage_class(value: Any) -> str | None:
    text = _strip_markup(value)
    if not text:
        return None
    normalized = text.strip()
    chemalert_colors = {"white", "blue", "red", "yellow", "green", "orange"}
    if normalized.lower() in chemalert_colors:
        return f"ChemAlert {normalized.title()}"
    return normalized


def _parse_dot_information(value: Any) -> dict[str, str]:
    text = _strip_markup(value)
    if not text:
        return {}

    details: dict[str, str] = {}
    if class_match := _DOT_CLASS_RE.search(text):
        details["transport_hazard_class"] = class_match.group("class")
    if group_match := _DOT_PACKING_GROUP_RE.search(text):
        details["transport_packing_group"] = group_match.group("group")
    if shipping_match := _DOT_SHIPPING_NAME_RE.search(text):
        details["transport_shipping_name"] = shipping_match.group("name").strip(" .")

    if "transport_hazard_name" not in details:
        if class_match := _DOT_CLASS_RE.search(text):
            tail = text[class_match.end() :].strip(" ,:;-")
            if tail:
                tail = tail.split(";", 1)[0].strip(" ,:")
                if tail and not re.match(r"^(pack(?:ing|aging)\s+group|proper\s+shipping\s+name)\b", tail, re.IGNORECASE):
                    details["transport_hazard_name"] = tail
    return details


def _page_section_availability(
    specs: Mapping[str, Any],
    safety: Mapping[str, Any],
    *,
    has_items: bool,
    has_identity: bool,
) -> dict[str, bool]:
    spec_keys = {str(key).strip().lower() for key in specs}
    {str(key).strip().lower() for key in safety}

    def _contains_fragment(keys: set[str], *fragments: str) -> bool:
        return any(fragment in key for key in keys for fragment in fragments)

    storage_available = (
        _contains_fragment(spec_keys, "storage", "condition")
        or any(
            _strip_markup(safety.get(key))
            for key in ("RecommendedStorage", "ChemAlertStorageSymbol")
        )
    )
    safety_available = bool(
        any(
            _strip_markup(safety.get(key))
            for key in (
                "HealthHazard1",
                "HealthHazard2",
                "HealthHazard3",
                "DOTInformation",
                "SignalWord",
                "HazardStatements",
                "Pictograms",
                "UNNumber",
            )
        )
        or _contains_fragment(spec_keys, "un number", "hazard", "signal")
    )
    storage_available = (
        storage_available
    )
    physchem_available = _contains_fragment(
        spec_keys,
        "formula weight",
        "molecular formula",
        "molecular weight",
        "linear formula",
        "density",
        "specific gravity",
        "flash point",
        "boiling point",
        "melting point",
        "refractive index",
        "physical form",
    )

    return {
        "identity": has_identity,
        "commercial": has_items,
        "storage": storage_available,
        "safety": safety_available,
        "physchem": physchem_available,
    }


def _extract_array_literal(text: str, marker: str) -> str | None:
    marker_index = text.find(marker)
    if marker_index < 0:
        return None
    start = text.find("[", marker_index)
    if start < 0:
        return None

    depth = 0
    in_string: str | None = None
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if escape:
            escape = False
            continue
        if in_string:
            if char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue
        if char in {'"', "'"}:
            in_string = char
            continue
        if char == "[":
            depth += 1
            continue
        if char == "]":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def _iter_fisher_items(html_content: str) -> Iterable[dict[str, Any]]:
    if not html_content:
        return []
    soup = BeautifulSoup(html_content, "html.parser")
    for script in soup.find_all("script"):
        text = script.string or script.get_text() or ""
        if _FISHER_ITEMS_MARKER not in text:
            continue
        literal = _extract_array_literal(text, _FISHER_ITEMS_MARKER)
        if not literal:
            continue
        try:
            payload = json.loads(literal)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
    return []


def _select_item(items: list[dict[str, Any]], product_url: str) -> dict[str, Any] | None:
    if not items:
        return None
    target_code = _normalize_code(product_url.rstrip("/").rsplit("/", 1)[-1])
    if not target_code:
        return items[0]

    for item in items:
        candidates = [
            _normalize_code(str(item.get("uncondensedPartNumber") or "")),
            _normalize_code(str(item.get("partNumber") or "")),
        ]
        seo_url = str(item.get("urls", {}).get("seoUrl") or "")
        if seo_url:
            candidates.append(_normalize_code(seo_url.rstrip("/").rsplit("/", 1)[-1]))
        if target_code in candidates:
            return item
    return items[0]


def _build_offers(items: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    package_sizes: list[str] = []
    offers: list[dict[str, Any]] = []
    seen_sizes: set[str] = set()

    for item in items:
        ordering = item.get("orderingAttributes") or {}
        quantity = _strip_markup(((ordering.get("Quantity") or {}) or {}).get("value"))
        packaging = _strip_markup(((ordering.get("Packaging") or {}) or {}).get("value"))
        product_code = _strip_markup(item.get("uncondensedPartNumber") or item.get("partNumber"))
        if quantity and quantity not in seen_sizes:
            seen_sizes.add(quantity)
            package_sizes.append(quantity)
        offer = {
            "package_size": quantity,
            "packaging": packaging,
            "product_code": product_code,
        }
        offer = {key: value for key, value in offer.items() if value not in ("", None)}
        if offer:
            offers.append(offer)
    return package_sizes, offers


def _clean_href(href: str) -> str:
    href = href.split("#", 1)[0].strip()
    if href.startswith("/"):
        return f"{_FISHER_BASE_URL}{href}"
    return href


def _parse_fisher_search_html(html_content: str) -> list[dict[str, Any]]:
    if not html_content:
        return []
    soup = BeautifulSoup(html_content, "html.parser")
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = _clean_href(anchor["href"])
        if "/shop/products/" not in href:
            continue
        title = _strip_markup(anchor.get_text(" ", strip=True))
        if not title:
            continue
        if href in seen:
            continue
        seen.add(href)
        body = _strip_markup(anchor.parent.get_text(" ", strip=True))
        results.append({"href": href, "title": title, "body": body})
    return results


def _find_spec_value(specs: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        for actual_key, value in specs.items():
            if actual_key.lower() == key.lower():
                return value
    return None


def fetch_fisher_page_html(url: str, *, timeout_s: float = 30.0) -> str | None:
    """Fetch a Fisher Scientific product page using direct HTTP, then browser fallback."""
    try:
        response = requests.get(url, headers=_DEFAULT_HEADERS, timeout=timeout_s)
        if response.ok and "fishersci.com" in response.url:
            return response.text
    except Exception:
        pass
    return fetch_page_html(url, locale="en-US")


@lru_cache(maxsize=256)
def search_fisher_catalog(keyword: str) -> list[dict[str, Any]]:
    """Fetch Fisher's own product search page and parse product result links."""
    query = keyword.strip()
    if not query:
        return []
    try:
        response = requests.get(
            _FISHER_SEARCH_URL,
            params={"keyword": query},
            headers=_DEFAULT_HEADERS,
            timeout=30.0,
        )
    except Exception:
        return []
    if not response.ok:
        return []
    return _parse_fisher_search_html(response.text)


def parse_fisher_product_page_html(html_content: str, *, product_url: str = "") -> dict[str, Any]:
    """Parse structured catalog and physicochemical fields from a Fisher product page."""
    items = list(_iter_fisher_items(html_content))
    if not items:
        return {}

    selected = _select_item(items, product_url)
    if not selected:
        return {}

    specs = selected.get("specifications") or {}
    identifiers = selected.get("chemicalIdentifiers") or {}
    safety = selected.get("safetyAndHandling") or {}
    package_sizes, offers = _build_offers(items)

    product_title = _strip_markup(selected.get("productTitleNoGlyphs") or selected.get("productTitle"))
    canonical_url = _strip_markup(selected.get("urls", {}).get("seoUrl"))
    if canonical_url.startswith("/"):
        canonical_url = f"{_FISHER_BASE_URL}{canonical_url}"

    safety_text = "\n".join(_strip_markup(value) for value in safety.values() if value not in (None, "", [], {}))
    signal_match = _FISHER_SIGNAL_RE.search(safety_text)
    hazard_codes = list(dict.fromkeys(code.replace(" ", "") for code in _FISHER_HAZARD_RE.findall(safety_text)))
    handling_notes = [
        note
        for note in (
            _strip_markup(safety.get("HealthHazard3")),
            _strip_markup(safety.get("DOTInformation")),
        )
        if note
    ]

    purity = _strip_markup(_find_spec_value(specs, "Percent Purity", "Assay Percent Range", "Assay"))
    grade = _strip_markup(_find_spec_value(specs, "Grade"))
    physical_form = _strip_markup(_find_spec_value(specs, "Physical Form"))
    molecular_formula = _strip_markup(_find_spec_value(specs, "Molecular Formula", "Linear Formula"))
    molecular_weight = _extract_float(_find_spec_value(specs, "Molecular Weight (g/mol)", "Formula Weight", "Molecular Weight"))
    dot_information = safety.get("DOTInformation")
    transport_details = _parse_dot_information(dot_information)
    storage_class = _normalize_storage_class(
        safety.get("ChemAlertStorageSymbol")
        or _find_spec_value(specs, "Storage Class")
    )
    storage_temp = _strip_markup(
        _find_spec_value(specs, "Storage Temperature", "Storage")
        or safety.get("RecommendedStorage")
    )
    page_section_availability = _page_section_availability(
        specs,
        safety,
        has_items=bool(items),
        has_identity=bool(product_title or canonical_url or product_url),
    )

    details: dict[str, Any] = {
        "product_title": product_title or None,
        "cas_number": _strip_markup(identifiers.get("CAS")) or None,
        "product_code": _strip_markup(selected.get("uncondensedPartNumber") or selected.get("partNumber")) or None,
        "package_sizes": package_sizes,
        "offers": offers,
        "purity": purity or None,
        "grade": grade or None,
        "molecular_formula": molecular_formula or None,
        "molecular_weight": molecular_weight,
        "signal_word": signal_match.group(1).title() if signal_match else None,
        "ghs_hazard_codes": hazard_codes,
        "flash_point_c": _extract_float(_find_spec_value(specs, "Flash Point")),
        "boiling_point_c": _extract_float(_find_spec_value(specs, "Boiling Point")),
        "density_g_ml": _extract_density_float(_find_spec_value(specs, "Density", "Specific Gravity")),
        "physical_form": physical_form or None,
        "storage_class": storage_class or None,
        "product_url": canonical_url or product_url or None,
        "handling_notes": handling_notes,
        "_page_section_availability": page_section_availability,
    }
    details.update(transport_details)
    if storage_temp not in ("", None):
        details["storage_temp"] = storage_temp
    return {key: value for key, value in details.items() if value not in (None, "", [], {})}


def enrich_fisher_candidate(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Enrich a Fisher search candidate with page-level extracted fields."""
    product_url = str(candidate.get("product_url") or "").strip()
    if not product_url:
        return dict(candidate)
    html_content = fetch_fisher_page_html(product_url)
    details = parse_fisher_product_page_html(html_content or "", product_url=product_url)
    if not details:
        return dict(candidate)
    enriched = dict(candidate)
    for key, value in details.items():
        if value not in (None, "", [], {}):
            enriched[key] = value
    return enriched
