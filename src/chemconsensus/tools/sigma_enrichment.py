"""Search-assisted Sigma-Aldrich catalog enrichment helpers.

This module does not rely on direct HTTP access to Sigma product pages.
Instead it uses isolated search-engine discovery to recover Sigma product
URLs and product identity metadata, then merges the result with the local
PubChem SDS fallback record.
"""

from __future__ import annotations

import html
import json
import os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote, urlparse

import httpx
from bs4 import BeautifulSoup

from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.search import search_web
from chemconsensus.tools.supplier_name_variants import build_supplier_name_variants
from chemconsensus.tools.supplier_browser import fetch_page_html

_SIGMA_SEARCH_TIMEOUT = 4.0
_SIGMA_DIRECT_SEARCH_TIMEOUT = float(os.environ.get("CHEMCONSENSUS_SIGMA_DIRECT_SEARCH_TIMEOUT", "5.0"))
_SIGMA_BROWSER_FALLBACK_TIMEOUT = float(os.environ.get("CHEMCONSENSUS_SIGMA_BROWSER_TIMEOUT", "20.0"))
_SIGMA_SEARCH_BACKEND = "google,yandex,brave"
_SIGMA_SEARCH_CACHE = Path(os.environ.get("CHEMCONSENSUS_SIGMA_CACHE", "data/cache/sigma_search_cache.json"))
_ENABLE_SIGMA_DIRECT_SEARCH = os.environ.get("CHEMCONSENSUS_SIGMA_DIRECT_SEARCH", "1").strip().lower() not in {"0", "false", "no"}

_SIGMA_ITEM_RE = re.compile(
    r"https://(?:www|b2b)\.sigmaaldrich\.com/(?P<locale>[A-Z]{2})/en/(?P<section>product|sds)/(?P<brand>[^/]+)/(?P<code>[^/?#]+)",
    re.IGNORECASE,
)
_SIGMA_SUBSTANCE_RE = re.compile(
    r"https://(?:www|b2b)\.sigmaaldrich\.com/(?P<locale>[A-Z]{2})/en/substance/(?P<slug>[^/?#]+)",
    re.IGNORECASE,
)
_SIGMA_ANCHOR_RE = re.compile(
    r'<a[^>]+href=["\'](?P<href>(?:https://(?:www|b2b)\.sigmaaldrich\.com)?/[A-Za-z]{2}/en/(?:product|sds)/[^"\']+)["\'][^>]*>(?P<text>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_CAS_RE = re.compile(r"(?<!\d)\d{2,7}-\d{2}-\d(?!\d)")
_PURITY_RE = re.compile(r"(?:≥|>=|=)\s*\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\s*(?:%|wt\.?\s*%)", re.IGNORECASE)
_GRADE_HINTS = (
    "ACS reagent",
    "HPLC grade",
    "Laboratory Reagent",
    "ReagentPlus",
    "reagent grade",
    "analytical standard",
    "suitable for chromatography",
    "for analysis",
    "for UHPLC",
    "for mass spectrometry",
    "suitable for HPLC",
    "spectrophotometric grade",
    "trace metals basis",
    "JIS special grade",
    "anhydrous",
)
_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "isopropanol": ("2-propanol", "isopropyl alcohol"),
    "tetrahydrofuran": ("THF",),
    "dimethyl sulfoxide": ("DMSO",),
    "n-methyl-2-pyrrolidone": ("NMP",),
    "methyl tert-butyl ether": ("MTBE",),
    "dbu": ("1,8-diazabicyclo[5.4.0]undec-7-ene",),
    "dcc": ("dicyclohexylcarbodiimide",),
    "dmap": ("4-dimethylaminopyridine",),
    "dppf": ("1,1'-bis(diphenylphosphino)ferrocene",),
    "edc": ("1-ethyl-3-(3-dimethylaminopropyl)carbodiimide", "EDC HCl"),
    "hatu": ("O-(7-azabenzotriazol-1-yl)-N,N,N',N'-tetramethyluronium hexafluorophosphate",),
    "hbtu": ("O-benzotriazol-1-yl-N,N,N',N'-tetramethyluronium hexafluorophosphate",),
    "binap": ("2,2'-bis(diphenylphosphino)-1,1'-binaphthyl",),
    "boc anhydride": ("di-tert-butyl dicarbonate", "Boc2O"),
    "cbz chloride": ("benzyl chloroformate", "carbobenzyloxy chloride"),
    "fmoc chloride": ("9-fluorenylmethyl chloroformate",),
    "dibal-h": ("diisobutylaluminum hydride", "DIBAL"),
    "dess-martin periodinane": ("Dess-Martin periodinane", "DMP"),
    "m-cpba": ("meta-chloroperoxybenzoic acid", "mCPBA"),
    "tempo": ("2,2,6,6-tetramethylpiperidine 1-oxyl", "TEMPO"),
    "l-selectride": ("lithium tri-sec-butylborohydride",),
    "n-butanol": ("1-butanol", "butyl alcohol"),
    "formaldehyde": ("formaldehyde solution", "formalin"),
    "p-toluenesulfonic acid": ("p-toluenesulfonic acid monohydrate", "p-toluenesulphonic acid", "PTSA"),
    "jones reagent": ("chromium trioxide sulfuric acid",),
    "diglyme": ("diethylene glycol dimethyl ether",),
}
_SEARCH_CACHE_DATA: dict[str, list[dict[str, Any]]] | None = None
_SIZE_TOKEN_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mL|ml|L|g|kg|KG|G|mg|MG|VL)\b")
_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(?P<payload>.*?)</script>', re.DOTALL)
_SIGMA_MATERIAL_SIZE_RE = re.compile(
    r"(?:(?P<count>\d{1,2})\s*[-xX]\s*)?(?P<size>\d+(?:\.\d+)?)\s*(?P<unit>ML|L|MG|G|KG|VL)\b",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokenize(text: str) -> set[str]:
    return {token for token in _normalize_text(text).split() if token}


def _clean_sigma_url(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    cleaned = parsed._replace(query="", fragment="")
    return cleaned.geturl()


def _sigma_request_headers() -> dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }


def _ensure_cache_loaded() -> dict[str, list[dict[str, Any]]]:
    global _SEARCH_CACHE_DATA
    if _SEARCH_CACHE_DATA is not None:
        return _SEARCH_CACHE_DATA
    if _SIGMA_SEARCH_CACHE.exists():
        try:
            _SEARCH_CACHE_DATA = json.loads(_SIGMA_SEARCH_CACHE.read_text(encoding="utf-8"))
        except Exception:
            _SEARCH_CACHE_DATA = {}
    else:
        _SEARCH_CACHE_DATA = {}
    return _SEARCH_CACHE_DATA


def _persist_cache() -> None:
    cache = _ensure_cache_loaded()
    _SIGMA_SEARCH_CACHE.parent.mkdir(parents=True, exist_ok=True)
    _SIGMA_SEARCH_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _cached_search(query: str, *, max_results: int) -> list[dict[str, Any]]:
    cache = _ensure_cache_loaded()
    cache_key = f"{max_results}:{query}"
    if cache_key in cache:
        return list(cache[cache_key])
    results = search_web(
        query,
        max_results=max_results,
        timeout=_SIGMA_SEARCH_TIMEOUT,
        backend=_SIGMA_SEARCH_BACKEND,
    )
    cache[cache_key] = list(results)
    _persist_cache()
    return results


def _cached_sigma_search_page_results(query: str, *, locale: str = "US") -> list[dict[str, Any]]:
    cache = _ensure_cache_loaded()
    cache_key = f"direct:{locale}:{query}"
    if cache_key in cache:
        return list(cache[cache_key])
    results = _fetch_sigma_search_page_results(query, locale=locale)
    cache[cache_key] = list(results)
    _persist_cache()
    return results


def _cached_sigma_substance_page_results(substance_url: str) -> list[dict[str, Any]]:
    cache = _ensure_cache_loaded()
    cleaned_url = _clean_sigma_url(substance_url)
    cache_key = f"substance:{cleaned_url}"
    if cache_key in cache:
        return list(cache[cache_key])
    results = _fetch_sigma_substance_page_results(cleaned_url)
    cache[cache_key] = list(results)
    _persist_cache()
    return results


def _cached_sigma_product_details(product_url: str) -> dict[str, Any]:
    cache = _ensure_cache_loaded()
    cleaned_url = _clean_sigma_url(product_url)
    cache_key = f"product:{cleaned_url}"
    if cache_key in cache:
        return dict(cache[cache_key][0]) if cache[cache_key] else {}
    html_content = _fetch_sigma_page_html(cleaned_url)
    details = _parse_sigma_product_page_html(html_content or "", product_url=cleaned_url)
    cache[cache_key] = [details] if details else []
    _persist_cache()
    return details


def _extract_sigma_item_path(url: str) -> tuple[str, str, str] | None:
    match = _SIGMA_ITEM_RE.search(url)
    if not match:
        return None
    return match.group("section"), match.group("brand"), match.group("code")


def _extract_sigma_substance_path(url: str) -> tuple[str, str] | None:
    match = _SIGMA_SUBSTANCE_RE.search(url)
    if not match:
        return None
    return match.group("locale"), match.group("slug")


def _clean_title(title: str) -> str:
    title = re.sub(r"\s*\|\s*Sigma-Aldrich.*$", "", title, flags=re.IGNORECASE)
    title = title.replace("Sigma-Aldrich", " ")
    title = title.replace("CAS No.", " ")
    title = re.sub(r"^Version\s+\d+(?:\.\d+)?\s*", "", title, flags=re.IGNORECASE)
    title = re.sub(r"^\s*SAFETY DATA SHEET\s*", "", title, flags=re.IGNORECASE)
    title = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", title)
    title = re.sub(r"(?<=\d)(?=[A-Z])", " ", title)
    title = re.sub(r"(?<=[%)])(?=[A-Za-z])", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -|")
    return title


def _candidate_title(result: Mapping[str, Any]) -> str:
    title = _clean_title(str(result.get("title") or ""))
    if title and not title.lower().startswith("version "):
        return title

    body = str(result.get("body") or "")
    match = re.search(
        r"([A-Z][A-Za-z0-9,\-()\/ ]+?)\s+(?:\d{2,7}-\d{2}-\d)\b",
        body,
    )
    if match:
        return _clean_title(match.group(1))
    return title


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _strip_formula_fragment(text: str) -> str:
    stripped = BeautifulSoup(html.unescape(str(text or "")), "html.parser").get_text("", strip=True)
    return re.sub(r"\s+", " ", stripped).strip()


def _extract_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if line:
            lines.append(line)
    return lines


def _extract_labeled_value(lines: list[str], label: str) -> str | None:
    normalized_label = label.strip().lower().rstrip(":")
    for index, line in enumerate(lines):
        stripped = line.strip()
        normalized = stripped.lower().rstrip(":")
        if normalized == normalized_label and index + 1 < len(lines):
            candidate = lines[index + 1].strip()
            if re.search(r"[A-Za-z0-9]", candidate):
                return candidate
        if normalized.startswith(normalized_label):
            value = stripped[len(label.strip()):].lstrip(" :")
            if value and re.search(r"[A-Za-z0-9]", value):
                return value
    return None


def _extract_float_from_text(text: str | None) -> float | None:
    if not text:
        return None
    normalized = str(text).replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\xa0", " ")
    normalized = re.sub(r"(?<=\d),(?=\d)", ".", normalized)
    match = re.search(r"-?\d+(?:\.\d+)?", normalized)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _extract_sigma_temperature_c(text: str | None, *, reject_pressure_qualified: bool = False) -> float | None:
    if not text:
        return None
    normalized = str(text).replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\xa0", " ")
    normalized = re.sub(r"(?<=\d),(?=\d)", ".", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if reject_pressure_qualified and re.search(r"\b(?:mmhg|mbar|torr|kpa|atm)\b", normalized, re.IGNORECASE):
        return None
    range_match = re.search(r"(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\s*°?\s*C", normalized, re.IGNORECASE)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        return (low + high) / 2.0
    return _extract_float_from_text(normalized)


def _extract_density_from_text(text: str) -> float | None:
    normalized = str(text or "").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\xa0", " ")
    normalized = re.sub(r"(?<=\d),(?=\d)", ".", normalized)
    normalized = re.sub(r"cm\s*(?:3|³)\b", "cm3", normalized, flags=re.IGNORECASE)
    unit_matches = re.findall(r"(-?\d+(?:\.\d+)?)\s*g\s*/\s*(mL|cm3)\b", normalized, flags=re.IGNORECASE)
    if unit_matches:
        for number, unit in unit_matches:
            if unit.lower() == "ml":
                return _extract_float_from_text(number)
        return _extract_float_from_text(unit_matches[0][0])
    colon_match = re.search(r":\s*(-?\d+(?:\.\d+)?)", normalized)
    if colon_match:
        return _extract_float_from_text(colon_match.group(1))
    matches = re.findall(r"-?\d+(?:\.\d+)?", normalized)
    if not matches:
        return None
    try:
        return float(matches[-2] if len(matches) >= 2 else matches[-1])
    except ValueError:
        return None


def _extract_sigma_offers(text: str) -> tuple[list[dict[str, Any]], list[str], str | None]:
    offers: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    currency: str | None = None
    normalized = re.sub(r"\s+", " ", text)
    price_re = re.compile(
        r"(?P<size>\d+(?:\.\d+)?\s*(?:mL|ml|L|g|kg|KG|G))\s+"
        r"(?P<sku>[A-Z0-9.]+)\s+"
        r"(?P<availability>.*?)\s+"
        r"(?P<currency>US\$|USD\$|USD|EUR|HK\$|SGD|JPY)\s*"
        r"(?P<price>\d+(?:\.\d+)?)",
        re.IGNORECASE,
    )
    for match in price_re.finditer(normalized):
        size = match.group("size").strip()
        price = match.group("price").strip()
        key = (size, price)
        if key in seen:
            continue
        seen.add(key)
        availability = match.group("availability").strip(" -")
        raw_currency = match.group("currency").upper().replace("US$", "USD").replace("USD$", "USD").replace("HK$", "HKD")
        currency = currency or raw_currency
        offer = {"package_size": size, "price": price, "currency": raw_currency}
        if availability:
            offer["availability"] = availability
        offers.append(offer)
    package_sizes = [offer["package_size"] for offer in offers]
    return offers, package_sizes, currency


def _normalize_sigma_size_token(value: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    upper = text.upper()
    upper = re.sub(r"-(?:PB|CS|BX|PK)$", "", upper)
    multi_match = re.fullmatch(r"(?P<count>\d+)X(?P<size>\d+(?:\.\d+)?)(?P<unit>ML|L|KG|G)", upper)
    if multi_match:
        inner = f"{multi_match.group('size')} {_normalize_sigma_unit(multi_match.group('unit'))}"
        return f"{multi_match.group('count')} x {inner}"
    single_match = re.fullmatch(r"(?P<size>\d+(?:\.\d+)?)(?P<unit>ML|L|KG|G)", upper)
    if single_match:
        return f"{single_match.group('size')} {_normalize_sigma_unit(single_match.group('unit'))}"
    return None


def _normalize_sigma_unit(unit: str) -> str:
    normalized = unit.upper()
    return {
        "ML": "mL",
        "L": "L",
        "MG": "mg",
        "G": "g",
        "KG": "kg",
        "VL": "VL",
    }.get(normalized, normalized)


def _sigma_product_detail_from_next_data(html_content: str) -> Mapping[str, Any]:
    match = _NEXT_DATA_RE.search(html_content)
    if not match:
        return {}
    try:
        payload = json.loads(match.group("payload"))
    except Exception:
        return {}
    product = (((payload.get("props") or {}).get("pageProps") or {}).get("data") or {}).get("getProductDetail") or {}
    return product if isinstance(product, Mapping) else {}


def _normalize_sigma_property_value(value: Any) -> str | None:
    text = _strip_html(str(value or ""))
    if not text:
        return None
    text = text.replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def _collect_sigma_property_map(product: Mapping[str, Any], soup: BeautifulSoup) -> dict[str, list[str]]:
    property_map: dict[str, list[str]] = {}

    def add_value(label: Any, value: Any) -> None:
        normalized_label = str(label or "").strip().lower().rstrip(":")
        normalized_value = _normalize_sigma_property_value(value)
        if not normalized_label or not normalized_value:
            return
        values = property_map.setdefault(normalized_label, [])
        if normalized_value not in values:
            values.append(normalized_value)

    for collection_name in ("keyAttributes", "attributes"):
        items = product.get(collection_name) or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, Mapping):
                continue
            label = item.get("label") or item.get("name")
            values = item.get("values")
            if values in (None, "", [], {}):
                values = item.get("value")
            if isinstance(values, list):
                for value in values:
                    add_value(label, value)
            else:
                add_value(label, values)

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        script_text = script.string or script.get_text()
        if not script_text or "additionalProperty" not in script_text:
            continue
        try:
            payload = json.loads(script_text)
        except Exception:
            continue
        if not isinstance(payload, Mapping):
            continue
        additional_properties = payload.get("additionalProperty") or []
        if not isinstance(additional_properties, list):
            continue
        for item in additional_properties:
            if not isinstance(item, Mapping):
                continue
            values = item.get("value")
            if isinstance(values, list):
                for value in values:
                    add_value(item.get("name"), value)
            else:
                add_value(item.get("name"), values)

    return property_map


def _first_sigma_property_value(property_map: Mapping[str, list[str]], *labels: str) -> str | None:
    for label in labels:
        values = property_map.get(label.strip().lower().rstrip(":")) or []
        if values:
            return values[0]
    return None


def _all_sigma_property_values(property_map: Mapping[str, list[str]], *labels: str) -> list[str]:
    collected: list[str] = []
    for label in labels:
        values = property_map.get(label.strip().lower().rstrip(":")) or []
        for value in values:
            if value and value not in collected:
                collected.append(value)
    return collected


def _join_sigma_property_values(property_map: Mapping[str, list[str]], *labels: str) -> str | None:
    values = _all_sigma_property_values(property_map, *labels)
    if not values:
        return None
    return ", ".join(values)


def _extract_sigma_material_ids_from_next_data(html_content: str) -> list[str]:
    product = _sigma_product_detail_from_next_data(html_content)
    material_ids = product.get("materialIds") or []
    if not isinstance(material_ids, list):
        return []
    seen: set[str] = set()
    variants: list[str] = []
    for material_id in material_ids:
        raw = str(material_id or "").strip()
        if not raw or raw in seen:
            continue
        seen.add(raw)
        variants.append(raw)
    return variants


def _sigma_material_id_suffix_candidates(raw: str, *, product_number: str) -> list[str]:
    raw = str(raw or "").strip()
    if not raw:
        return []

    candidates: list[str] = []
    normalized_product = re.sub(r"[^A-Z0-9]+", "", product_number.upper())
    upper_raw = raw.upper()
    if not normalized_product:
        candidates.append(raw)
    if normalized_product:
        prefixes = {
            normalized_product,
            f"MDA_CHEM-{normalized_product}",
            f"EMD_CHEM-{normalized_product}",
            f"US1{normalized_product}",
            f"IN2{normalized_product}",
            f"IN2RCM{normalized_product}",
            f"CN-{normalized_product}",
        }
        for prefix in prefixes:
            if upper_raw.startswith(prefix):
                suffix = raw[len(prefix):].lstrip("-./_")
                if suffix:
                    candidates.append(suffix)
    if "." in raw and not _SIGMA_MATERIAL_SIZE_RE.search(raw):
        tail = raw.rsplit(".", 1)[-1].strip()
        if tail:
            candidates.append(tail)
    if "-" in raw:
        tail = raw.rsplit("-", 1)[-1].strip()
        if tail:
            candidates.append(tail)
    if "/" in raw:
        tail = raw.rsplit("/", 1)[-1].strip()
        if tail:
            candidates.append(tail)

    seen: set[str] = set()
    ordered: list[str] = []
    for candidate in candidates:
        cleaned = candidate.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        ordered.append(cleaned)
    return ordered


def _extract_sigma_packaging_sizes_from_descriptions(html_content: str) -> list[str]:
    product = _sigma_product_detail_from_next_data(html_content)
    descriptions = product.get("descriptions") or []
    if not isinstance(descriptions, list):
        return []

    package_sizes: list[str] = []
    seen: set[str] = set()
    for description in descriptions:
        if not isinstance(description, Mapping):
            continue
        label = str(description.get("label") or "").strip().lower()
        values = description.get("values") or []
        if not isinstance(values, list):
            continue
        if label not in {"packaging", "application"}:
            continue
        for value in values:
            text = html.unescape(str(value or ""))
            for match in _SIGMA_MATERIAL_SIZE_RE.finditer(text):
                size = match.group("size")
                unit = _normalize_sigma_unit(match.group("unit"))
                count = match.group("count")
                normalized = f"{size} {unit}"
                if count:
                    normalized = f"{count} x {normalized}"
                if normalized not in seen:
                    seen.add(normalized)
                    package_sizes.append(normalized)
    return package_sizes


def _extract_sigma_package_sizes_from_next_data(html_content: str) -> list[str]:
    product = _sigma_product_detail_from_next_data(html_content)
    product_number = str(product.get("productNumber") or product.get("productKey") or "").strip()
    material_ids = _extract_sigma_material_ids_from_next_data(html_content)

    package_sizes: list[str] = []
    seen: set[str] = set()
    for material_id in material_ids:
        for suffix in _sigma_material_id_suffix_candidates(material_id, product_number=product_number):
            normalized = _normalize_sigma_size_token(suffix)
            if normalized and normalized not in seen:
                seen.add(normalized)
                package_sizes.append(normalized)
            match = _SIGMA_MATERIAL_SIZE_RE.fullmatch(suffix.strip()) or _SIGMA_MATERIAL_SIZE_RE.search(suffix)
            if not match:
                continue
            size = match.group("size")
            unit = _normalize_sigma_unit(match.group("unit"))
            count = match.group("count")
            normalized = f"{size} {unit}"
            if count:
                normalized = f"{count} x {normalized}"
            if normalized not in seen:
                seen.add(normalized)
                package_sizes.append(normalized)
    for package_size in _extract_sigma_packaging_sizes_from_descriptions(html_content):
        if package_size not in seen:
            seen.add(package_size)
            package_sizes.append(package_size)
    return package_sizes


def _parse_sigma_product_page_html(html_content: str, *, product_url: str = "") -> dict[str, Any]:
    if not html_content:
        return {}

    soup = BeautifulSoup(html_content, "html.parser")
    text = soup.get_text("\n")
    text = html.unescape(text)
    lines = _extract_lines(text)
    normalized_text = "\n".join(lines)
    product = _sigma_product_detail_from_next_data(html_content)
    property_map = _collect_sigma_property_map(product, soup)
    compliance_items = product.get("compliance") or []
    if not isinstance(compliance_items, list):
        compliance_items = []
    compliance_map: dict[str, str] = {}
    for item in compliance_items:
        if not isinstance(item, Mapping):
            continue
        key = str(item.get("key") or item.get("label") or "").strip().lower()
        value = str(item.get("value") or "").strip()
        if key and value:
            compliance_map[key] = html.unescape(value)
    key_attributes = product.get("keyAttributes") or []
    if not isinstance(key_attributes, list):
        key_attributes = []

    offers, package_sizes, currency = _extract_sigma_offers(normalized_text)
    if not package_sizes:
        package_sizes = _extract_sigma_package_sizes_from_next_data(html_content)
    sku_variants = _extract_sigma_material_ids_from_next_data(html_content)
    ghs_codes = list(dict.fromkeys(re.findall(r"\bGHS\d{2}\b", normalized_text)))
    hcodes_text = _extract_labeled_value(lines, "hcodes") or ""
    hazard_codes = list(dict.fromkeys(re.findall(r"\bH\d{3}[A-Z]?\b", hcodes_text)))

    density_text = _extract_labeled_value(lines, "Density") or _extract_labeled_value(lines, "density")
    property_density_values = _all_sigma_property_values(property_map, "density")
    property_density = " ".join(property_density_values) if property_density_values else None
    property_boiling = _first_sigma_property_value(property_map, "boiling point", "bp")
    details: dict[str, Any] = {
        "offers": offers,
        "package_sizes": package_sizes,
        "supplier_sku_variants": sku_variants,
        "unit_price": offers[0]["price"] if offers else None,
        "currency": currency,
        "grade": _join_sigma_property_values(property_map, "grade") or _extract_labeled_value(lines, "Grade") or _extract_labeled_value(lines, "grade"),
        "purity": _first_sigma_property_value(property_map, "assay") or _extract_labeled_value(lines, "Assay") or _extract_labeled_value(lines, "assay"),
        "storage_temp": _first_sigma_property_value(property_map, "storage temp.", "storage temp") or _extract_labeled_value(lines, "storage temp.") or _extract_labeled_value(lines, "storage temp"),
        "signal_word": _extract_labeled_value(lines, "signalword") or _extract_labeled_value(lines, "signal word"),
        "storage_class": _extract_labeled_value(lines, "Storage Class"),
        "molecular_formula": _strip_formula_fragment(product.get("empiricalFormula") or product.get("linearFormula") or ""),
        "molecular_weight": _extract_float_from_text(str(product.get("molecularWeight") or "")),
        "synonyms": [
            synonym
            for synonym in (
                _normalize_sigma_property_value(value)
                for value in (product.get("synonyms") or [])
            )
            if synonym
        ] or None,
        "physical_form": _first_sigma_property_value(property_map, "physical form", "form"),
        "ghs_hazard_codes": ghs_codes or None,
        "hazard_codes": hazard_codes or None,
        "flash_point_c": _extract_float_from_text(_extract_labeled_value(lines, "flash_point_c") or ""),
        "boiling_point_c": _extract_sigma_temperature_c(
            property_boiling or _extract_labeled_value(lines, "boiling point") or _extract_labeled_value(lines, "bp"),
            reject_pressure_qualified=True,
        ),
        "density_g_ml": _extract_density_from_text(property_density or density_text or ""),
        "product_url": product_url or None,
    }

    if not details["purity"]:
        details["purity"] = _extract_purity(normalized_text)
    if not details["grade"]:
        details["grade"] = _extract_grade(normalized_text)
    if not details["grade"]:
        for attribute in key_attributes:
            if not isinstance(attribute, Mapping):
                continue
            label = str(attribute.get("label") or "").strip().lower()
            values = attribute.get("values") or []
            if label == "grade" and isinstance(values, list) and values:
                details["grade"] = _strip_html(str(values[0]))
                break
    if not details["storage_class"]:
        storage_match = re.search(r"Storage Class\s*([^\n]+)", normalized_text, re.IGNORECASE)
        if storage_match:
            details["storage_class"] = storage_match.group(1).strip()
    if not details["storage_class"]:
        details["storage_class"] = compliance_map.get("storage_class_code")
    if not details["signal_word"]:
        details["signal_word"] = compliance_map.get("signalword")
    if not details["hazard_codes"] and compliance_map.get("hcodes"):
        details["hazard_codes"] = list(dict.fromkeys(re.findall(r"\bH\d{3}[A-Z]?\b", compliance_map["hcodes"]))) or None
    if not details["ghs_hazard_codes"] and compliance_map.get("pictograms"):
        details["ghs_hazard_codes"] = list(dict.fromkeys(re.findall(r"\bGHS\d{2}\b", compliance_map["pictograms"]))) or None
    if not details["flash_point_c"]:
        flash_match = re.search(r"flash[_ ]point(?:_c)?\s*([-\d.]+)\s*°?\s*C", normalized_text, re.IGNORECASE)
        if flash_match:
            details["flash_point_c"] = _extract_float_from_text(flash_match.group(1))
    if not details["flash_point_c"] and compliance_map.get("flash_point_c"):
        details["flash_point_c"] = _extract_float_from_text(compliance_map["flash_point_c"])
    if not details["boiling_point_c"]:
        boil_match = re.search(r"boiling point\s*([-\d.]+)\s*°?\s*C", normalized_text, re.IGNORECASE)
        if boil_match:
            details["boiling_point_c"] = _extract_sigma_temperature_c(boil_match.group(1))

    details["_page_section_availability"] = {
        "identity": True,
        "commercial": bool(sku_variants or package_sizes or offers),
        "storage": bool(
            details.get("storage_temp")
            or details.get("storage_class")
            or re.search(r"storage temp|storage class", normalized_text, re.IGNORECASE)
        ),
        "safety": bool(
            details.get("signal_word")
            or details.get("ghs_hazard_codes")
            or details.get("hazard_codes")
            or compliance_map.get("hazcat")
            or compliance_map.get("pictograms")
            or compliance_map.get("hcodes")
        ),
        "physchem": bool(
            details.get("molecular_formula")
            or details.get("molecular_weight")
            or details.get("density_g_ml")
            or details.get("flash_point_c")
            or details.get("boiling_point_c")
        ),
    }

    return {key: value for key, value in details.items() if value not in (None, "", [], {})}


def _parse_sigma_search_html(html_content: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for match in _SIGMA_ANCHOR_RE.finditer(html_content):
        href = html.unescape(match.group("href"))
        if href.startswith("/"):
            href = f"https://www.sigmaaldrich.com{href}"
        cleaned_href = _clean_sigma_url(href)
        if cleaned_href in seen:
            continue
        if not _extract_sigma_item_path(cleaned_href):
            continue

        anchor_text = _strip_html(match.group("text"))
        block_start = max(0, match.start() - 500)
        block_end = min(len(html_content), match.end() + 1200)
        block_text = _strip_html(html_content[block_start:block_end])

        title = _clean_title(anchor_text) or _candidate_title({"body": block_text})
        if not title:
            continue

        results.append({"href": cleaned_href, "title": title, "body": block_text})
        seen.add(cleaned_href)

    return results


def _fetch_sigma_page_html(url: str) -> str | None:
    timeout = httpx.Timeout(connect=3.0, read=_SIGMA_DIRECT_SEARCH_TIMEOUT, write=3.0, pool=3.0)
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=_sigma_request_headers(),
            http2=False,
        ) as client:
            response = client.get(url)
            if response.status_code != 200:
                raise RuntimeError(f"unexpected sigma status: {response.status_code}")
            content_type = response.headers.get("content-type", "")
            if "html" not in content_type.lower():
                raise RuntimeError(f"unexpected sigma content type: {content_type}")
            return response.text
    except Exception:
        pass

    return fetch_page_html(
        url,
        timeout_ms=int(max(_SIGMA_BROWSER_FALLBACK_TIMEOUT, _SIGMA_DIRECT_SEARCH_TIMEOUT, 5.0) * 1000),
        locale="en-US",
        user_agent=_sigma_request_headers()["User-Agent"],
        wait_until="domcontentloaded",
    )


def _fetch_sigma_search_page_results(query: str, *, locale: str = "US") -> list[dict[str, Any]]:
    endpoints = [
        f"https://www.sigmaaldrich.com/{locale}/en/search/{quote(query)}?focus=products",
        (
            f"https://www.sigmaaldrich.com/{locale}/en/search"
            f"?focus=products&type=product&page=1&perpage=24&sort=relevance&term={quote(query)}"
        ),
    ]
    for url in endpoints:
        html_content = _fetch_sigma_page_html(url)
        if not html_content:
            continue
        results = _parse_sigma_search_html(html_content)
        if results:
            return results
    return []


def _fetch_sigma_substance_page_results(substance_url: str) -> list[dict[str, Any]]:
    html_content = _fetch_sigma_page_html(substance_url)
    if not html_content:
        return []
    return _parse_sigma_search_html(html_content)


def _generate_name_variants(
    reagent_name: str,
    fallback_record: Mapping[str, Any] | None = None,
) -> list[str]:
    canonical = reagent_name.strip()
    replacement_rules = (
        ("ferric ", "iron(iii) "),
        ("ferrous ", "iron(ii) "),
        ("cupric ", "copper(ii) "),
        ("cuprous ", "copper(i) "),
    )
    return build_supplier_name_variants(
        canonical,
        fallback_record=fallback_record,
        static_aliases=_ALIAS_MAP.get(canonical.lower(), ()),
        replacement_rules=replacement_rules,
    )


def _load_fallback_supplier_index(base_dir: str | Path) -> dict[str, dict[str, Any]]:
    records_by_slug: dict[str, dict[str, Any]] = {}
    records_by_cas: dict[str, dict[str, Any]] = {}
    directory = Path(base_dir)
    if not directory.exists():
        return {"by_slug": records_by_slug, "by_cas": records_by_cas}

    for path in sorted(directory.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        name = str(record.get("name") or path.stem).strip()
        records_by_slug[path.stem] = record
        records_by_slug[slugify_record_name(name, fallback=path.stem)] = record
        cas_number = str(record.get("cas_number") or "").strip()
        if cas_number:
            records_by_cas[cas_number] = record
    return {"by_slug": records_by_slug, "by_cas": records_by_cas}


def resolve_fallback_supplier_record(
    fallback_index: Mapping[str, Mapping[str, Any]],
    record: Mapping[str, Any],
) -> dict[str, Any] | None:
    by_slug = fallback_index.get("by_slug", {})
    by_cas = fallback_index.get("by_cas", {})

    for value in (record.get("query_name"), record.get("name")):
        if value in (None, ""):
            continue
        slug = slugify_record_name(str(value))
        matched = by_slug.get(slug)
        if matched:
            return dict(matched)

    cas_number = str(record.get("cas_number") or "").strip()
    if cas_number and cas_number in by_cas:
        return dict(by_cas[cas_number])
    return None


def _extract_cas(*texts: str) -> str | None:
    for text in texts:
        if not text:
            continue
        match = _CAS_RE.search(text)
        if match:
            return match.group(0)
    return None


def _resolve_cas(fallback_cas: str | None, *texts: str) -> str | None:
    extracted = _extract_cas(*texts)
    if fallback_cas and extracted:
        if extracted == fallback_cas:
            return fallback_cas
        if extracted.endswith(fallback_cas):
            return fallback_cas
        if extracted.startswith("0") and extracted[1:] == fallback_cas:
            return fallback_cas
    return extracted or fallback_cas


def merge_sigma_import_record(
    fallback_record: Mapping[str, Any],
    sigma_record: Mapping[str, Any],
) -> dict[str, Any]:
    candidate = {
        "product_url": sigma_record.get("product_url"),
        "sds_url": sigma_record.get("sds_url"),
        "product_code": sigma_record.get("product_code"),
        "product_title": sigma_record.get("product_title") or sigma_record.get("name") or sigma_record.get("query_name"),
        "cas_number": sigma_record.get("cas_number") or fallback_record.get("cas_number"),
        "purity": sigma_record.get("purity"),
        "grade": sigma_record.get("grade"),
        "capture_confidence": sigma_record.get("capture_confidence"),
        "evidence_text": sigma_record.get("evidence_text"),
        "evidence_url": sigma_record.get("evidence_url"),
        "search_query": sigma_record.get("sigma_search_query") or sigma_record.get("query_name"),
        "search_variant": sigma_record.get("query_name") or sigma_record.get("name"),
    }
    merged = build_sigma_record(fallback_record, candidate)

    for key in (
        "query_name",
        "capture_status",
        "package_sizes",
        "offers",
        "unit_price",
        "currency",
        "ghs_hazard_codes",
        "signal_word",
        "flash_point_c",
        "boiling_point_c",
        "density_g_ml",
        "ld50_oral_rat_mg_kg",
        "storage_class",
        "storage_temp",
        "handling_notes",
        "commercially_available",
        "needs_review",
        "capture_confidence",
        "evidence_text",
        "evidence_url",
        "captured_at",
        "source_capture_method",
        "exposure_limits",
    ):
        value = sigma_record.get(key)
        if value not in (None, "", [], {}):
            merged[key] = deepcopy(value)

    if "source_capture_method" not in merged:
        merged["source_capture_method"] = "sigma-manual-import + pubchem-fallback"
    merged["supplier"] = "sigma-aldrich"
    return merged


def _extract_purity(text: str) -> str | None:
    match = _PURITY_RE.search(text)
    if not match:
        return None
    return match.group(0).replace("=", ">=").replace("  ", " ").strip()


def _extract_grade(text: str) -> str | None:
    for hint in _GRADE_HINTS:
        if hint.lower() in text.lower():
            return hint
    return None


def _derive_product_url(href: str) -> str | None:
    cleaned_href = _clean_sigma_url(href)
    path_info = _extract_sigma_item_path(cleaned_href)
    if not path_info:
        return None
    section, brand, code = path_info
    if section.lower() == "product":
        return cleaned_href
    match = re.search(r"/([A-Z]{2})/en/", cleaned_href, flags=re.IGNORECASE)
    locale = match.group(1).upper() if match else "US"
    return f"https://www.sigmaaldrich.com/{locale}/en/product/{brand}/{code}"


def _score_candidate(reagent_name: str, fallback_cas: str | None, result: Mapping[str, Any]) -> float:
    href = str(result.get("href") or "")
    title = _candidate_title(result)
    body = str(result.get("body") or "")
    if "sigmaaldrich.com" not in href or ("/product/" not in href and "/sds/" not in href):
        return -1.0

    reagent_norm = _normalize_text(reagent_name)
    title_norm = _normalize_text(title)
    title_tokens = _tokenize(title)
    reagent_tokens = _tokenize(reagent_name)

    score = 0.0
    if title_norm.startswith(reagent_norm):
        score += 8.0
    if reagent_norm and reagent_norm in title_norm:
        score += 4.0

    shared = reagent_tokens & title_tokens
    score += float(len(shared))

    if fallback_cas and fallback_cas in f"{title} {body}":
        score += 3.0
    elif _extract_cas(title, body):
        score += 1.5

    cleaned_href = _clean_sigma_url(href)
    path_info = _extract_sigma_item_path(cleaned_href)
    if path_info:
        section, _, code = path_info
        score += 1.0
        if section.lower() == "product":
            score += 1.0
        else:
            score += 0.25
        if code and any(char.isdigit() for char in code):
            score += 0.5

    first_word = reagent_norm.split(" ", 1)[0] if reagent_norm else ""
    if first_word and title_norm.startswith(first_word):
        score += 1.5
    if "/US/en/" in cleaned_href:
        score += 0.5

    return score


def _iter_result_candidates(
    reagent_name: str,
    fallback_cas: str | None,
    result: Mapping[str, Any],
    *,
    bonus: float = 0.0,
) -> list[dict[str, Any]]:
    href = str(result.get("href") or "")
    if "sigmaaldrich.com" not in href:
        return []

    cleaned_href = _clean_sigma_url(href)
    candidates: list[dict[str, Any]] = []

    if _extract_sigma_item_path(cleaned_href):
        score = _score_candidate(reagent_name, fallback_cas, result) + bonus
        candidates.append(
            {
                "href": cleaned_href,
                "title": _candidate_title(result),
                "body": str(result.get("body") or ""),
                "score": score,
            }
        )
        return candidates

    if _extract_sigma_substance_path(cleaned_href):
        for nested in _cached_sigma_substance_page_results(cleaned_href):
            nested_href = str(nested.get("href") or "")
            if not _extract_sigma_item_path(nested_href):
                continue
            score = _score_candidate(reagent_name, fallback_cas, nested) + bonus + 0.75
            candidates.append(
                {
                    "href": _clean_sigma_url(nested_href),
                    "title": _candidate_title(nested),
                    "body": str(nested.get("body") or ""),
                    "score": score,
                }
            )
    return candidates


def discover_sigma_candidate(reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
    """Return the best Sigma product candidate for a reagent via web search."""
    fallback_cas = str(fallback_record.get("cas_number") or "").strip() or None
    deduped: dict[str, dict[str, Any]] = {}
    for variant in _generate_name_variants(reagent_name, fallback_record=fallback_record):
        if _ENABLE_SIGMA_DIRECT_SEARCH:
            direct_queries = [variant]
            if fallback_cas:
                direct_queries.insert(0, f"{variant} {fallback_cas}")
            for direct_query in direct_queries:
                results = _cached_sigma_search_page_results(direct_query)
                for result in results:
                    for candidate_result in _iter_result_candidates(variant, fallback_cas, result, bonus=1.5):
                        payload = {
                            **candidate_result,
                            "query": f"sigmaaldrich-search:{direct_query}",
                            "variant": variant,
                        }
                        previous = deduped.get(payload["href"])
                        if previous is None or payload["score"] > previous["score"]:
                            deduped[payload["href"]] = payload
                if deduped and max(item["score"] for item in deduped.values()) >= 10.0:
                    break

        queries = []
        if fallback_cas:
            queries.append(f"{variant} Sigma-Aldrich {fallback_cas} site:sigmaaldrich.com")
            queries.append(f"{variant} Sigma-Aldrich {fallback_cas}")
        queries.append(f"{variant} Sigma-Aldrich site:sigmaaldrich.com")
        queries.append(f"{variant} Sigma-Aldrich")
        for query in queries:
            results = _cached_search(query, max_results=max_results)
            for result in results:
                for candidate_result in _iter_result_candidates(variant, fallback_cas, result):
                    payload = {
                        **candidate_result,
                        "query": query,
                        "variant": variant,
                    }
                    previous = deduped.get(payload["href"])
                    if previous is None or payload["score"] > previous["score"]:
                        deduped[payload["href"]] = payload
            if deduped and max(item["score"] for item in deduped.values()) >= 10.0:
                break
        if deduped and max(item["score"] for item in deduped.values()) >= 10.0:
            break

    if not deduped:
        return None

    best = max(deduped.values(), key=lambda item: item["score"])
    if best["score"] < 3.0:
        return None

    path_info = _extract_sigma_item_path(best["href"])
    if not path_info:
        return None
    section, brand, code = path_info
    title = _clean_title(best["title"])
    cas_number = _resolve_cas(fallback_cas, title, best["body"])
    product_url = _derive_product_url(best["href"])
    if not product_url:
        return None
    locale_match = re.search(r"/([A-Z]{2})/en/", product_url, flags=re.IGNORECASE)
    locale = locale_match.group(1).upper() if locale_match else "US"
    return {
        **_cached_sigma_product_details(product_url),
        "product_url": product_url,
        "sds_url": f"https://www.sigmaaldrich.com/{locale}/en/sds/{brand}/{code}",
        "brand": brand,
        "product_code": code,
        "product_title": title,
        "cas_number": cas_number,
        "purity": _extract_purity(title),
        "grade": _extract_grade(title),
        "capture_confidence": min(0.99, round(best["score"] / 16.0, 3)),
        "evidence_text": f'Sigma search matched "{best["title"]}"',
        "evidence_url": best["href"],
        "search_query": best["query"],
        "search_variant": best.get("variant") or reagent_name,
        "search_result_type": section.lower(),
    }


def should_preserve_existing_sigma_record(record: Mapping[str, Any]) -> bool:
    """Return True when an existing Sigma record is richer than discovery output."""
    method = str(record.get("source_capture_method") or "")
    if "manual extraction" in method.lower():
        return True
    if "sigma-search-discovery" in method.lower():
        confidence = record.get("capture_confidence")
        try:
            confidence_value = float(confidence)
        except (TypeError, ValueError):
            confidence_value = 0.0
        if confidence_value >= 0.6 and not record.get("needs_review"):
            return True
    if record.get("offers") or record.get("package_sizes"):
        return True
    return False


def build_sigma_record(
    fallback_record: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    preserve_fallback_safety: bool = True,
) -> dict[str, Any]:
    """Merge Sigma catalog metadata with the local fallback SDS record."""
    merged = deepcopy(dict(fallback_record))
    merged["supplier"] = "sigma-aldrich"
    merged["commercially_available"] = True
    merged["product_title"] = candidate.get("product_title")
    merged["product_code"] = candidate.get("product_code")
    merged["product_url"] = candidate.get("product_url")
    merged["sds_url"] = candidate.get("sds_url")
    merged["cas_number"] = candidate.get("cas_number") or merged.get("cas_number")
    if candidate.get("purity"):
        merged["purity"] = candidate["purity"]
    if candidate.get("grade"):
        merged["grade"] = candidate["grade"]
    for key in (
        "package_sizes",
        "offers",
        "supplier_sku_variants",
        "unit_price",
        "currency",
        "storage_temp",
        "boiling_point_c",
        "density_g_ml",
    ):
        if candidate.get(key) not in (None, "", [], {}):
            merged[key] = deepcopy(candidate[key])
    if candidate.get("hazard_codes") and not candidate.get("ghs_hazard_codes"):
        candidate = {**candidate, "ghs_hazard_codes": candidate["hazard_codes"]}
    for key in ("ghs_hazard_codes", "signal_word", "flash_point_c", "storage_class"):
        if candidate.get(key) not in (None, "", [], {}):
            merged[key] = deepcopy(candidate[key])

    if preserve_fallback_safety:
        if any(candidate.get(key) for key in ("offers", "package_sizes", "supplier_sku_variants", "ghs_hazard_codes", "flash_point_c", "storage_class", "boiling_point_c", "density_g_ml")):
            merged["source_capture_method"] = "sigma-page-extraction + pubchem-fallback"
        else:
            merged["source_capture_method"] = "sigma-search-discovery + pubchem-fallback"
    else:
        for key in (
            "ghs_hazard_codes",
            "signal_word",
            "flash_point_c",
            "ld50_oral_rat_mg_kg",
            "storage_class",
            "handling_notes",
        ):
            merged.pop(key, None)
        merged["source_capture_method"] = "sigma-search-discovery"

    merged["capture_confidence"] = candidate.get("capture_confidence")
    merged["needs_review"] = bool((candidate.get("capture_confidence") or 0.0) < 0.45)
    merged["evidence_text"] = candidate.get("evidence_text")
    merged["evidence_url"] = candidate.get("evidence_url")
    merged["sigma_search_query"] = candidate.get("search_query")
    if candidate.get("search_variant"):
        merged["sigma_search_variant"] = candidate.get("search_variant")
    return merged


def enrich_sigma_record(
    fallback_path: str | Path,
    existing_sigma_path: str | Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Return an enriched Sigma record and a status dict for one fallback record."""
    fallback_file = Path(fallback_path)
    fallback_record = json.loads(fallback_file.read_text(encoding="utf-8"))
    name = str(fallback_record.get("name") or fallback_file.stem.replace("_", " ")).strip()

    if existing_sigma_path:
        sigma_file = Path(existing_sigma_path)
        if sigma_file.exists():
            existing = json.loads(sigma_file.read_text(encoding="utf-8"))
            if should_preserve_existing_sigma_record(existing):
                return existing, {"name": name, "status": "preserved"}

    candidate = discover_sigma_candidate(name, fallback_record)
    if not candidate:
        return None, {"name": name, "status": "not_found"}

    record = build_sigma_record(fallback_record, candidate)
    return record, {"name": name, "status": "enriched", "product_code": record.get("product_code")}
