# Adding a New Supplier Adapter | 新增供应商适配器指南

This guide explains how to add a new chemical supplier to the ChemConsensus
unified crawling pipeline.

---

## Architecture Overview

The supplier pipeline has a **plug-in adapter model** — each supplier is
defined by a `SupplierSearchAdapter` dataclass containing metadata and URL
patterns.  The pipeline itself (`supplier_pipeline.py`) handles orchestration:
discover → fetch → parse → score → normalize.

```
┌─────────────────┐     ┌──────────────┐     ┌────────────────┐
│ Adapter declares │────▶│ Pipeline      │────▶│  Output JSON    │
│ domains, patterns│     │ orchestrates  │     │  + Registry     │
└─────────────────┘     └──────────────┘     └────────────────┘
```

---

## Step 1: Declare the Adapter

Open `src/chemconsensus/tools/supplier_adapters.py` and create a new
`SupplierSearchAdapter` instance.

```python
EXAMPLE_ADAPTER = SupplierSearchAdapter(
    supplier_key="example-chemicals",          # Canonical key (lowercase + hyphens)
    display_name="Example Chemicals",
    domains=["www.examplechem.com"],            # Domains for URL matching
    brand_terms=["Example", "ExChem"],          # Brand keywords for search queries
    product_url_patterns=[                      # Regex to identify product pages
        re.compile(r"examplechem\.com/[a-z]{2}/product/(?P<code>[A-Z0-9]+)"),
    ],
    product_code_pattern=re.compile(r"^[A-Z]\d{4,6}$"),  # Product code format
    locale_fallbacks=("US", "JP"),              # Locale priority order
)
```

Then register it in the `_SUPPLIER_ADAPTERS` dict at the bottom of the file:

```python
_SUPPLIER_ADAPTERS["example-chemicals"] = EXAMPLE_ADAPTER
```

---

## Step 2: Implement the HTML Fetcher

Create `src/chemconsensus/tools/example_adapter.py` with a fetch function:

```python
"""HTML fetcher and parser for Example Chemicals."""

import httpx

def fetch_example_page_html(product_url: str) -> str | None:
    """Fetch raw HTML from an Example Chemicals product page."""
    try:
        with httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 ..."},
        ) as client:
            resp = client.get(product_url)
            resp.raise_for_status()
            return resp.text
    except Exception:
        return None
```

> **Tip**: If the supplier uses JavaScript rendering (like TCI), use
> `supplier_browser.fetch_page_html()` which wraps Playwright.

---

## Step 3: Implement the HTML Parser

In the same adapter file, add a parser that extracts structured fields:

```python
from bs4 import BeautifulSoup

def parse_example_product_page_html(
    html_content: str,
    *,
    product_url: str,
) -> dict[str, Any]:
    """Parse Example Chemicals product page HTML into structured fields."""
    soup = BeautifulSoup(html_content, "html.parser")
    
    record = {}
    
    # Product identity
    record["product_title"] = _extract_title(soup)
    record["cas_number"] = _extract_cas(soup)
    record["product_code"] = _extract_product_code(soup)
    
    # Safety data
    record["signal_word"] = _extract_signal_word(soup)
    record["ghs_hazard_codes"] = _extract_hazard_codes(soup)
    
    # Physical/chemical properties
    record["molecular_formula"] = _extract_formula(soup)
    record["molecular_weight"] = _extract_mw(soup)
    record["density_g_ml"] = _extract_density(soup)
    record["flash_point_c"] = _extract_flash_point(soup)
    record["boiling_point_c"] = _extract_boiling_point(soup)
    
    # Commercial data
    record["package_sizes"] = _extract_packages(soup)
    record["offers"] = _extract_offers(soup)
    
    # Storage
    record["storage_temp"] = _extract_storage_temp(soup)
    record["storage_class"] = _extract_storage_class(soup)
    
    # Page section availability (important for fair completeness scoring)
    record["_page_section_availability"] = {
        "identity": True,
        "commercial": bool(soup.select("#pricing, .pricing")),
        "storage": bool(soup.select(".storage-info")),
        "safety": bool(soup.select(".safety-data, .ghs-info")),
        "physchem": bool(soup.select(".properties, .specifications")),
    }
    
    return record
```

> **Important**: The `_page_section_availability` dict tells the completeness
> scorer which sections actually exist on the page.  Without this, a page
> that legitimately has no pricing section would be marked as "incomplete".

---

## Step 4: Wire Into the Pipeline

In `src/chemconsensus/tools/supplier_pipeline.py`, update two dispatcher
functions:

### `_fetch_raw_supplier_html()`

```python
def _fetch_raw_supplier_html(supplier: str, product_url: str) -> str | None:
    canonical = get_supplier_canonical_name(supplier)
    # ... existing suppliers ...
    if canonical == "example-chemicals":
        from chemconsensus.tools.example_adapter import fetch_example_page_html
        return fetch_example_page_html(product_url)
    return None
```

### `_parse_raw_supplier_html()`

```python
def _parse_raw_supplier_html(supplier: str, html_content: str, *, product_url: str) -> dict[str, Any]:
    canonical = get_supplier_canonical_name(supplier)
    # ... existing suppliers ...
    if canonical == "example-chemicals":
        from chemconsensus.tools.example_adapter import parse_example_product_page_html
        return parse_example_product_page_html(html_content, product_url=product_url)
    return {}
```

---

## Step 5: Add a Data Directory

Create the output directory for crawled records:

```bash
mkdir -p data/knowledge_base/supplier_sds/base_example
```

Update `_DEFAULT_SDS_DIR_NAMES` in `commercial_db.py` to include
`"supplier_sds_example"` so the Commercial Reagent DB picks up the new
supplier's records.

---

## Step 6: Test

### Smoke Test (Single Reagent)

```bash
PYTHONPATH=src python scripts/run_supplier_pipeline.py acetone \
    --supplier example --format tool
```

### Audit

```bash
PYTHONPATH=src python scripts/audit_supplier_field_coverage.py example
```

### Batch Enrichment

```bash
PYTHONPATH=src python scripts/enrich_supplier_catalog.py \
    --supplier example --max 5
```

---

## Checklist

- [ ] `SupplierSearchAdapter` instance declared and registered
- [ ] Fetch function implemented (httpx or Playwright)
- [ ] Parse function implemented with `_page_section_availability`
- [ ] Pipeline dispatchers updated (`_fetch_raw_supplier_html`, `_parse_raw_supplier_html`)
- [ ] `data/knowledge_base/supplier_sds/base_{name}/` directory created
- [ ] Smoke test passes
- [ ] Field coverage audit shows reasonable results

---

## Reference: Output Schema

All supplier parsers must output a dict compatible with this schema
(empty/null values are fine — the completeness scorer handles missing fields):

```json
{
  "product_title": "string",
  "cas_number": "string",
  "product_code": "string",
  "signal_word": "Danger | Warning | null",
  "ghs_hazard_codes": ["H225", "H319"],
  "flash_point_c": -18.0,
  "boiling_point_c": 56.2,
  "density_g_ml": 0.79,
  "molecular_formula": "string",
  "molecular_weight": 58.08,
  "storage_class": "string",
  "storage_temp": "string",
  "package_sizes": ["100 mL", "500 mL"],
  "offers": [{"package_size": "100 mL", "price": "25.00"}],
  "_page_section_availability": {
    "identity": true,
    "commercial": true,
    "storage": true,
    "safety": true,
    "physchem": true
  }
}
```
