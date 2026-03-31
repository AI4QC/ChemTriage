"""TCI-specific supplier adapter and product page parser."""

from __future__ import annotations

import html
import re
from typing import Any, Mapping
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from chemconsensus.tools.supplier_browser import (
    _DEFAULT_USER_AGENT,
    _available_browser_channel,
    fetch_page_html,
    sync_playwright,
)

_TCI_CAS_RE = re.compile(r"CAS RN[:\s]+(?P<cas>\d{2,7}-\d{2}-\d)")
_TCI_CODE_RE = re.compile(r"Product Number[:\s]+(?P<code>[A-Z0-9-]+)")
_TCI_HAZARD_RE = re.compile(r"\bH\d{3}(?:\s*\+\s*H\d{3})?[A-Z]?\b")
_TCI_PRODUCT_URL_RE = re.compile(r"https?://www\.tcichemicals\.com/[A-Z]{2}/en/p/(?P<code>[A-Z0-9-]+)", re.IGNORECASE)
_TCI_PRICE_RE = re.compile(
    r"(?P<size>\d+(?:\.\d+)?\s*(?:ML|mL|L|G|g|KG|kg))\s+"
    r"(?P<currency>\$|¥|US\$|USD)\s*(?P<price>[\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_TCI_PRICE_VALUE_RE = re.compile(r"(?P<currency>\$|¥|US\$|USD)\s*(?P<price>[\d,]+(?:\.\d+)?)", re.IGNORECASE)
_TCI_SECTION_LABELS = {
    "applications",
    "applications & literature",
    "cas rn",
    "condition to avoid",
    "description",
    "explanatory notes for this page",
    "general description",
    "general information",
    "grade",
    "hazard statements",
    "product categories",
    "product documents",
    "physical state",
    "physical state (20 deg.c)",
    "product number",
    "purity",
    "purity / analysis method",
    "safety & regulations",
    "signal word",
    "specifications & properties",
    "storage temperature",
    "synonyms",
}

_TCI_DOCUMENT_LABELS: dict[str, tuple[str, ...]] = {
    "sds": ("sds", "safety data sheet"),
    "specifications": ("specifications",),
    "coa": ("c of a", "certificate of analysis", "c of a & other certificates"),
    "analytical_charts": ("analytical charts",),
}
_TCI_LOCALE_FALLBACKS: tuple[str, ...] = ("US", "JP", "OP", "AU", "TW", "TH")


def _clean_inline_text(value: str) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*,\s*", ",", text)
    text = re.sub(r"\s*-\s*", "-", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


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
            if candidate.lower().rstrip(":") in _TCI_SECTION_LABELS:
                return None
            return candidate
        if normalized.startswith(normalized_label):
            value = stripped[len(label.strip()):].lstrip(" :")
            if value:
                if value.lower().rstrip(":") in _TCI_SECTION_LABELS:
                    return None
                return value
    return None


def _extract_section_values(lines: list[str], label: str) -> list[str]:
    normalized_label = label.strip().lower().rstrip(":")
    values: list[str] = []
    collecting = False
    for line in lines:
        normalized = line.strip().lower().rstrip(":")
        if not collecting:
            if normalized == normalized_label:
                collecting = True
            continue
        if normalized in _TCI_SECTION_LABELS:
            break
        values.append(line.strip())
    return [value for value in values if value]


def _extract_table_values(soup: BeautifulSoup) -> dict[str, str]:
    values: dict[str, str] = {}
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        label = _clean_inline_text(cells[0].get_text(" ", strip=True)).rstrip(":")
        value = _clean_inline_text(cells[1].get_text(" ", strip=True))
        if label and value:
            values[label] = value
    return values


def _normalize_formula(value: str | None) -> str | None:
    if not value:
        return None
    normalized = re.sub(r"__+", "", value)
    normalized = normalized.replace(" ", "")
    return normalized or None


def _extract_synonyms_from_dom(soup: BeautifulSoup) -> list[str]:
    for label in soup.find_all(["div", "span", "td"]):
        text = _clean_inline_text(label.get_text(" ", strip=True)).lower().rstrip(":")
        if text != "synonyms":
            continue
        parent = label.parent if label.parent is not None else label
        for container in (label.find_next_sibling(), parent.find_next_sibling()):
            if container is None:
                continue
            items = [
                _clean_inline_text(item.get_text(" ", strip=True))
                for item in container.find_all("li")
                if _clean_inline_text(item.get_text(" ", strip=True))
            ]
            if items:
                return items
    return []


def _extract_float(text: str) -> float | None:
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _extract_currency(raw: str) -> str:
    value = raw.upper()
    if value in {"$", "US$", "USD"}:
        return "USD"
    if value == "¥":
        return "JPY"
    return value


def _normalize_tci_pack_size(value: str) -> str:
    normalized = value.strip()
    normalized = re.sub(r"(?i)ml\b", "mL", normalized)
    normalized = re.sub(r"(?i)kg\b", "kg", normalized)
    normalized = re.sub(r"(?i)\bg\b", "G", normalized)
    normalized = re.sub(r"\s+", "", normalized)
    return normalized


def _extract_tci_offers_from_table(soup: BeautifulSoup) -> list[dict[str, Any]]:
    pricing_table = soup.select_one("#PricingTable")
    if pricing_table is None:
        return []

    header_cells = pricing_table.select("thead th")
    headers = []
    for cell in header_cells:
        header = _clean_inline_text(cell.get_text(" ", strip=True)).rstrip("*")
        header = re.sub(r",(?=\S)", ", ", header)
        headers.append(header)
    if not headers:
        return []

    ignored_headers = {"Size", "Unit Price", "Quantity", "Shipping Information"}
    location_columns = [
        (index, header)
        for index, header in enumerate(headers)
        if header and header not in ignored_headers
    ]
    shipping_index = next((index for index, header in enumerate(headers) if header == "Shipping Information"), None)

    offers: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in pricing_table.select("tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        size = _normalize_tci_pack_size(_clean_inline_text(cells[0].get_text(" ", strip=True)))
        price_text = _clean_inline_text(cells[1].get_text(" ", strip=True))
        price_match = _TCI_PRICE_VALUE_RE.search(price_text)
        if not size or price_match is None:
            continue
        price = price_match.group("price").replace(",", "")
        currency = _extract_currency(price_match.group("currency"))
        key = (size, price)
        if key in seen:
            continue
        seen.add(key)
        offer: dict[str, Any] = {"package_size": size, "price": price, "currency": currency}

        availability_by_location: dict[str, str] = {}
        for index, header in location_columns:
            if index >= len(cells):
                continue
            value = _clean_inline_text(cells[index].get_text(" ", strip=True))
            if value:
                availability_by_location[header] = value
        if availability_by_location:
            offer["availability_by_location"] = availability_by_location

        if shipping_index is not None and shipping_index < len(cells):
            shipping_value = _clean_inline_text(cells[shipping_index].get_text(" ", strip=True))
            if shipping_value and shipping_value.lower() != "shipping simulation":
                offer["shipping_information"] = shipping_value

        offers.append(offer)
    return offers


def _extract_tci_product_categories(lines: list[str]) -> list[str]:
    categories: list[str] = []
    seen: set[str] = set()
    collecting = False
    stop_labels = {"About TCI", "How To Order", "Contact Us"}
    for line in lines:
        if not collecting:
            if line == "Product Categories":
                collecting = True
            continue
        if line in stop_labels:
            break
        if line == "Product Categories":
            continue
        if line in seen:
            continue
        seen.add(line)
        categories.append(line)
    return categories


def _extract_tci_product_categories_from_dom(soup: BeautifulSoup) -> list[str]:
    categories: list[str] = []
    seen: set[str] = set()
    for link in soup.select('a[href*="/c/"]'):
        label = _clean_inline_text(link.get_text(" ", strip=True))
        if not label or label in seen:
            continue
        seen.add(label)
        categories.append(label)
    return categories


def canonical_tci_product_url(product_url: str = "", *, product_code: str = "") -> str | None:
    """Return the canonical US TCI product URL when a product code is available."""
    code = product_code.strip().upper()
    if not code and product_url:
        match = _TCI_PRODUCT_URL_RE.search(product_url)
        if match:
            code = match.group("code").upper()
    if not code:
        return None
    return f"https://www.tcichemicals.com/US/en/p/{code}"


def _extract_tci_product_code(product_url: str) -> str | None:
    match = _TCI_PRODUCT_URL_RE.search(product_url or "")
    if not match:
        return None
    return match.group("code").upper()


def _extract_tci_locale(product_url: str) -> str | None:
    match = re.search(r"https?://www\.tcichemicals\.com/(?P<locale>[A-Z]{2})/en/p/[A-Z0-9-]+", product_url or "", re.IGNORECASE)
    if not match:
        return None
    return match.group("locale").upper()


def candidate_tci_product_urls(product_url: str = "", *, product_code: str = "") -> list[str]:
    code = product_code.strip().upper() or (_extract_tci_product_code(product_url) or "")
    if not code:
        return [product_url] if product_url else []

    preferred_locale = _extract_tci_locale(product_url)
    ordered_locales: list[str] = ["US"]
    if preferred_locale and preferred_locale not in ordered_locales:
        ordered_locales.append(preferred_locale)
    for locale in _TCI_LOCALE_FALLBACKS:
        if locale not in ordered_locales:
            ordered_locales.append(locale)
    return [f"https://www.tcichemicals.com/{locale}/en/p/{code}" for locale in ordered_locales]


def _resolve_product_document_href(href: str, *, product_url: str) -> str | None:
    cleaned_href = str(href or "").strip()
    if cleaned_href and cleaned_href != "#":
        return urljoin(product_url or "https://www.tcichemicals.com/US/en/", cleaned_href)
    if product_url:
        return f"{product_url}#docomentsSectionPDP"
    return None


def _has_meaningful_tci_details(details: Mapping[str, Any]) -> bool:
    meaningful_keys = (
        "product_title",
        "product_code",
        "cas_number",
        "purity",
        "physical_form",
        "package_sizes",
        "offers",
        "molecular_formula",
        "molecular_weight",
        "storage_temp",
        "signal_word",
    )
    return any(details.get(key) not in (None, "", [], {}) for key in meaningful_keys)


def parse_tci_product_page_html(html_content: str, *, product_url: str = "") -> dict[str, Any]:
    """Parse structured catalog and safety fields from a TCI product page."""
    if not html_content:
        return {}

    soup = BeautifulSoup(html_content, "html.parser")
    text = soup.get_text("\n")
    text = html.unescape(text)
    lines = _extract_lines(text)
    normalized_text = "\n".join(lines)
    table_values = _extract_table_values(soup)

    title = None
    if heading := soup.select_one("h1.name"):
        title = _clean_inline_text(heading.get_text(" ", strip=True))
    if not title:
        for line in lines:
            if line.startswith("# "):
                title = line.lstrip("# ").strip()
                break
    if not title:
        heading_match = re.search(r"#\s+(.+)", normalized_text)
        if heading_match:
            title = heading_match.group(1).strip()

    offers = _extract_tci_offers_from_table(soup)
    if not offers:
        seen_offers: set[tuple[str, str]] = set()
        for match in _TCI_PRICE_RE.finditer(normalized_text):
            size = _normalize_tci_pack_size(match.group("size"))
            price = match.group("price").replace(",", "").strip()
            key = (size, price)
            if key in seen_offers:
                continue
            seen_offers.add(key)
            offers.append({"package_size": size, "price": price, "currency": _extract_currency(match.group("currency"))})

    package_sizes = [offer["package_size"] for offer in offers]
    currency = offers[0]["currency"] if offers else None
    unit_price = offers[0]["price"] if offers else None

    cas_value = None
    if cas_node := soup.select_one("span.cas.productVal"):
        cas_value = _clean_inline_text(cas_node.get_text(" ", strip=True))
    if not cas_value:
        cas_match = _TCI_CAS_RE.search(normalized_text)
        cas_value = cas_match.group("cas") if cas_match else None

    code_value = None
    if code_node := soup.select_one("span.code.productVal"):
        code_value = _clean_inline_text(code_node.get_text(" ", strip=True))
    if not code_value:
        code_match = _TCI_CODE_RE.search(normalized_text)
        code_value = code_match.group("code") if code_match else None

    hazard_codes = list(dict.fromkeys(code.replace(" ", "") for code in _TCI_HAZARD_RE.findall(normalized_text)))
    synonyms = _extract_synonyms_from_dom(soup) or _extract_section_values(lines, "Synonyms")
    formula_and_weight = table_values.get("Molecular Formula / Molecular Weight") or _extract_labeled_value(lines, "Molecular Formula / Molecular Weight") or ""
    formula_match = re.match(r"\s*(?P<formula>[^=]+?)(?:\s*=\s*(?P<weight>-?\d+(?:\.\d+)?))?\s*$", formula_and_weight)
    molecular_formula = None
    molecular_weight = None
    if formula_match:
        molecular_formula = _normalize_formula(formula_match.group("formula"))
        weight_text = formula_match.group("weight")
        molecular_weight = _extract_float(weight_text or "") if weight_text else None

    resolved_product_url = product_url or canonical_tci_product_url(product_code=code_value or "") or ""
    product_documents: dict[str, str] = {}
    for link in soup.find_all("a", href=True):
        href = str(link.get("href") or "").strip()
        text_value = _clean_inline_text(link.get_text(" ", strip=True)).lower()
        if not href or not text_value:
            continue
        for key, labels in _TCI_DOCUMENT_LABELS.items():
            if any(label in text_value for label in labels):
                resolved_href = _resolve_product_document_href(href, product_url=resolved_product_url)
                if resolved_href:
                    product_documents.setdefault(key, resolved_href)
                break

    details: dict[str, Any] = {
        "product_title": title,
        "cas_number": cas_value,
        "product_code": code_value,
        "purity": table_values.get("Purity / Analysis Method") or _extract_labeled_value(lines, "Purity / Analysis Method") or table_values.get("Purity") or _extract_labeled_value(lines, "Purity"),
        "grade": table_values.get("Grade") or _extract_labeled_value(lines, "Grade"),
        "physical_form": (
            table_values.get("Physical State (20 deg.C)")
            or table_values.get("Physical State")
            or
            _extract_labeled_value(lines, "Physical State (20 deg.C)")
            or _extract_labeled_value(lines, "Physical State")
            or _extract_labeled_value(lines, "Form")
            or _extract_labeled_value(lines, "Physical Form")
        ),
        "storage_class": table_values.get("Storage Class") or _extract_labeled_value(lines, "Storage Class"),
        "storage_temp": None,
        "condition_to_avoid": table_values.get("Condition to Avoid") or _extract_labeled_value(lines, "Condition to Avoid"),
        "signal_word": table_values.get("Signal Word") or _extract_labeled_value(lines, "Signal Word"),
        "synonyms": synonyms,
        "molecular_formula": molecular_formula,
        "molecular_weight": molecular_weight,
        "reaxys_registry_number": table_values.get("Reaxys Registry Number") or _extract_labeled_value(lines, "Reaxys Registry Number"),
        "pubchem_substance_id": table_values.get("PubChem Substance ID") or _extract_labeled_value(lines, "PubChem Substance ID"),
        "mdl_number": table_values.get("MDL Number") or _extract_labeled_value(lines, "MDL Number"),
        "product_documents": product_documents,
        "product_categories": _extract_tci_product_categories(lines) or _extract_tci_product_categories_from_dom(soup),
        "package_sizes": package_sizes,
        "offers": offers,
        "unit_price": unit_price,
        "currency": currency,
        "ghs_hazard_codes": hazard_codes,
        "boiling_point_c": _extract_float(table_values.get("Boiling Point") or _extract_labeled_value(lines, "Boiling Point") or ""),
        "flash_point_c": _extract_float(table_values.get("Flash point") or _extract_labeled_value(lines, "Flash point") or ""),
        "density_g_ml": _extract_float(table_values.get("Specific Gravity (20/20)") or _extract_labeled_value(lines, "Specific Gravity (20/20)") or ""),
        "transport_un_number": table_values.get("UN Number (DOT-AIR)") or table_values.get("UN Number") or _extract_labeled_value(lines, "UN Number (DOT-AIR)") or _extract_labeled_value(lines, "UN Number"),
        "transport_hazard_class": table_values.get("Class (DOT-AIR)") or table_values.get("Class") or _extract_labeled_value(lines, "Class (DOT-AIR)") or _extract_labeled_value(lines, "Class"),
        "transport_packing_group": table_values.get("Packing Group (TCI-A)") or table_values.get("Packing Group") or _extract_labeled_value(lines, "Packing Group (TCI-A)") or _extract_labeled_value(lines, "Packing Group"),
        "hs_number": table_values.get("HS Number") or _extract_labeled_value(lines, "HS Number"),
        "product_url": resolved_product_url or None,
    }
    storage_match = re.search(r"Storage Temperature\s+(.+?)(?:CAS RN|Condition to Avoid|Safety & Regulations|Specifications & Properties)", normalized_text, re.IGNORECASE)
    if storage_match:
        details["storage_temp"] = storage_match.group(1).strip()
    elif table_values.get("Storage Temperature"):
        details["storage_temp"] = table_values.get("Storage Temperature")
    elif _extract_labeled_value(lines, "Storage Temperature"):
        details["storage_temp"] = _extract_labeled_value(lines, "Storage Temperature")
    if not details.get("signal_word"):
        signal_match = re.search(r"Signal Word\s+(Danger|Warning)\b", normalized_text, re.IGNORECASE)
        if signal_match:
            details["signal_word"] = signal_match.group(1).title()
    details["_page_section_availability"] = {
        "identity": bool(title or cas_value or code_value or resolved_product_url),
        "commercial": bool(package_sizes or offers or unit_price),
        "storage": bool(
            details.get("storage_class")
            or details.get("storage_temp")
            or details.get("condition_to_avoid")
        ),
        "safety": bool(
            details.get("signal_word")
            or details.get("ghs_hazard_codes")
            or details.get("transport_un_number")
            or details.get("transport_hazard_class")
            or details.get("transport_packing_group")
        ),
        "physchem": bool(
            details.get("molecular_formula")
            or details.get("molecular_weight")
            or details.get("density_g_ml")
            or details.get("flash_point_c")
            or details.get("boiling_point_c")
        ),
    }
    filtered = {key: value for key, value in details.items() if value not in (None, "", [], {})}
    if not _has_meaningful_tci_details(filtered):
        return {}
    return filtered


def search_tci_catalog(
    query: str,
    *,
    timeout_ms: int = 12_000,
    locale: str = "en-US",
    max_results: int = 8,
) -> list[dict[str, str]]:
    """Search the TCI catalog through its on-site search form in a real browser."""
    if sync_playwright is None:
        return []

    launch_attempts: list[dict[str, Any]] = []
    preferred_channel = _available_browser_channel()
    if preferred_channel:
        launch_attempts.append({"headless": True, "channel": preferred_channel})
    launch_attempts.append({"headless": True})

    for launch_kwargs in launch_attempts:
        try:
            with sync_playwright() as playwright_instance:
                browser = playwright_instance.chromium.launch(**launch_kwargs)
                try:
                    page = browser.new_page(locale=locale, user_agent=_DEFAULT_USER_AGENT)
                    search_url = f"https://www.tcichemicals.com/US/en/search/?text={quote_plus(query)}"
                    page.goto(search_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
                    page.wait_for_timeout(300)
                    raw_links = page.eval_on_selector_all(
                        'a[href*="/en/p/"]',
                        """
                        els => Array.from(
                          new Map(
                            els.map(el => [
                              el.href,
                              {
                                href: el.href,
                                text: (el.textContent || "").trim(),
                              },
                            ])
                          ).values()
                        )
                        """,
                    )
                    search_url = page.url
                finally:
                    browser.close()
        except Exception:
            continue

        results: list[dict[str, str]] = []
        for item in raw_links:
            href = str(item.get("href") or "").strip()
            if not href:
                continue
            results.append(
                {
                    "href": href,
                    "text": str(item.get("text") or "").strip(),
                    "search_url": search_url,
                }
            )
            if len(results) >= max_results:
                break
        if results:
            return results
    return []


def enrich_tci_candidate(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Enrich a TCI search candidate with page-level extracted fields."""
    product_url = str(candidate.get("product_url") or "").strip()
    if not product_url:
        return dict(candidate)
    product_code = str(candidate.get("product_code") or "").strip()

    for fetch_url in candidate_tci_product_urls(product_url, product_code=product_code):
        html_content = fetch_page_html(fetch_url, locale="en-US")
        details = parse_tci_product_page_html(html_content or "", product_url=fetch_url)
        if not _has_meaningful_tci_details(details):
            continue
        enriched = dict(candidate)
        for key, value in details.items():
            if value not in (None, "", [], {}):
                enriched[key] = value
        return enriched

    return dict(candidate)
