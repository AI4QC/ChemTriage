import json
from pathlib import Path
from unittest.mock import patch

import chemconsensus.tools.sigma_enrichment as sigma_enrichment
from chemconsensus.tools.sigma_enrichment import (
    _load_fallback_supplier_index,
    _fetch_sigma_page_html,
    _parse_sigma_search_html,
    _cached_search,
    build_sigma_record,
    discover_sigma_candidate,
    enrich_sigma_record,
    merge_sigma_import_record,
    resolve_fallback_supplier_record,
    should_preserve_existing_sigma_record,
)

sigma_enrichment._ENABLE_SIGMA_DIRECT_SEARCH = False


def test_fetch_sigma_page_html_falls_back_to_browser_fetch() -> None:
    class FakeResponse:
        status_code = 403
        headers = {"content-type": "text/html"}
        text = ""

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def get(self, url: str):
            return FakeResponse()

    with (
        patch("chemconsensus.tools.sigma_enrichment.httpx.Client", FakeClient),
        patch("chemconsensus.tools.sigma_enrichment.fetch_page_html", return_value="<html>sigma</html>") as mocked_browser,
    ):
        html = _fetch_sigma_page_html("https://www.sigmaaldrich.com/US/en/product/sial/123456")

    assert html == "<html>sigma</html>"
    mocked_browser.assert_called_once()


def test_discover_sigma_candidate_prefers_exact_title_match() -> None:
    fallback = {"name": "methanol", "cas_number": "67-56-1"}
    results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/product/sial/230189",
            "title": "Tetrabutylammonium hydroxide 1.0M methanol 2052-49-5",
            "body": "",
        },
        {
            "href": "https://www.sigmaaldrich.com/US/en/product/sial/322415",
            "title": "Methanol Methyl alcohol 67-56-1",
            "body": "",
        },
    ]
    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=results):
        candidate = discover_sigma_candidate("methanol", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "322415"
    assert candidate["cas_number"] == "67-56-1"


def test_discover_sigma_candidate_accepts_sds_hits_and_derives_product_url() -> None:
    fallback = {"name": "ammonium chloride", "cas_number": "12125-02-9"}
    results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/sds/sigma/m9956",
            "title": "Version 6.7",
            "body": "Ammonium chloride 12125-02-9 Sigma - M9956",
        }
    ]
    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=results):
        candidate = discover_sigma_candidate("ammonium chloride", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "m9956"
    assert candidate["product_url"] == "https://www.sigmaaldrich.com/US/en/product/sigma/m9956"
    assert candidate["cas_number"] == "12125-02-9"


def test_discover_sigma_candidate_accepts_b2b_product_urls() -> None:
    fallback = {"name": "dimethyl sulfoxide", "cas_number": "67-68-5"}
    results = [
        {
            "href": "https://b2b.sigmaaldrich.com/US/en/product/mm/107046",
            "title": "Dimethyl sulfoxide, for analysis EMPARTA ACS 67-68-5",
            "body": "",
        }
    ]
    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=results):
        candidate = discover_sigma_candidate("dimethyl sulfoxide", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "107046"
    assert candidate["product_url"] == "https://b2b.sigmaaldrich.com/US/en/product/mm/107046"


def test_discover_sigma_candidate_uses_alias_variants() -> None:
    fallback = {"name": "isopropanol", "cas_number": "67-63-0"}

    def fake_search(query: str, **_: object):
        if "2-propanol" in query.lower():
            return [
                {
                    "href": "https://b2b.sigmaaldrich.com/ES/en/product/sigald/109827",
                    "title": "2-Propanol, Laboratory Reagent, ≥99.5% 67-63-0",
                    "body": "",
                }
            ]
        return []

    with patch("chemconsensus.tools.sigma_enrichment.search_web", side_effect=fake_search):
        sigma_enrichment._SEARCH_CACHE_DATA = {}
        candidate = discover_sigma_candidate("isopropanol", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "109827"
    assert candidate["search_variant"] == "2-propanol"


def test_discover_sigma_candidate_uses_non_site_query_fallback() -> None:
    fallback = {"name": "triethylamine", "cas_number": "121-44-8"}

    def fake_search(query: str, **_: object):
        if query == "triethylamine Sigma-Aldrich":
            return [
                {
                    "href": "https://www.sigmaaldrich.com/US/en/product/sial/471283",
                    "title": "Triethylamine = 99.5 121-44-8",
                    "body": "Sigma-Aldrich 471283 Triethylamine",
                }
            ]
        return []

    with patch("chemconsensus.tools.sigma_enrichment.search_web", side_effect=fake_search):
        sigma_enrichment._SEARCH_CACHE_DATA = {}
        candidate = discover_sigma_candidate("triethylamine", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "471283"
    assert candidate["search_query"] == "triethylamine Sigma-Aldrich"


def test_parse_sigma_search_html_extracts_product_cards() -> None:
    html = """
    <html>
      <body>
        <a href="/US/en/product/aldrich/471283">
          Triethylamine, ReagentPlus, = 99.5%, 121-44-8
        </a>
        <div>Catalog number 471283</div>
      </body>
    </html>
    """

    results = _parse_sigma_search_html(html)

    assert len(results) == 1
    assert results[0]["href"] == "https://www.sigmaaldrich.com/US/en/product/aldrich/471283"
    assert "Triethylamine" in results[0]["title"]


def test_discover_sigma_candidate_uses_direct_sigma_search_results_first() -> None:
    fallback = {"name": "triethylamine", "cas_number": "121-44-8"}
    direct_results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/product/sial/471283",
            "title": "Triethylamine = 99.5 121-44-8",
            "body": "Triethylamine catalog 471283",
        }
    ]

    with patch.object(sigma_enrichment, "_ENABLE_SIGMA_DIRECT_SEARCH", True):
        with patch.object(sigma_enrichment, "_cached_sigma_search_page_results", return_value=direct_results):
            with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=[]):
                sigma_enrichment._SEARCH_CACHE_DATA = {}
                candidate = discover_sigma_candidate("triethylamine", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "471283"
    assert candidate["search_query"] == "sigmaaldrich-search:triethylamine 121-44-8"


def test_discover_sigma_candidate_promotes_substance_results_to_product_candidates() -> None:
    fallback = {"name": "formaldehyde", "cas_number": None}
    search_results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/substance/formaldehydesolution300350000",
            "title": "Formaldehyde solution - Formalin",
            "body": "Product Number 252549 Formaldehyde solution 37 wt. % in H2O",
        }
    ]
    substance_results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/product/sial/252549",
            "title": "Formaldehyde solution, 37 wt. % in H2O, ACS reagent grade, contains 10-15% methanol as stabilizer",
            "body": "CAS 50-00-0",
        }
    ]

    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=search_results):
        with patch.object(sigma_enrichment, "_cached_sigma_substance_page_results", return_value=substance_results):
            sigma_enrichment._SEARCH_CACHE_DATA = {}
            candidate = discover_sigma_candidate("formaldehyde", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "252549"
    assert candidate["cas_number"] == "50-00-0"


def test_build_sigma_record_keeps_fallback_safety_data() -> None:
    fallback = {
        "name": "acetone",
        "supplier": "pubchem",
        "cas_number": "67-64-1",
        "ghs_hazard_codes": ["H225", "H319"],
        "signal_word": "Danger",
    }
    candidate = {
        "product_url": "https://www.sigmaaldrich.com/US/en/product/sigald/179973",
        "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sigald/179973",
        "product_code": "179973",
        "product_title": "Acetone, Laboratory Reagent, >=99.5%",
        "cas_number": "67-64-1",
        "capture_confidence": 0.7,
        "evidence_text": "Sigma search matched",
        "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sigald/179973",
        "search_query": "site:sigmaaldrich.com acetone",
    }

    enriched = build_sigma_record(fallback, candidate)
    assert enriched["supplier"] == "sigma-aldrich"
    assert enriched["product_code"] == "179973"
    assert enriched["ghs_hazard_codes"] == ["H225", "H319"]
    assert enriched["source_capture_method"] == "sigma-search-discovery + pubchem-fallback"


def test_parse_sigma_product_page_html_extracts_physchem_fields() -> None:
    html = """
    <html><body>
      <div>Pack Size SKU Availability Price</div>
      <div>1 L 8.22254.1001 Fulfilment and delivery delayed US$38.90</div>
      <div>2.5 L 8.22254.2501 Fulfilment and delivery delayed US$58.20</div>
      <div>grade</div><div>synthesis grade</div>
      <div>assay</div><div>≥99% (acidimetric)</div>
      <div>storage temp.</div><div>2-30°C</div>
      <div>signalword</div><div>Danger</div>
      <div>GHS02,GHS06,GHS05</div>
      <div>hcodes</div><div>H226,H302,H314,H331</div>
      <div>Storage Class</div><div>3 - Flammable liquids</div>
      <div>flash_point_c</div><div>49.5 °C - closed cup</div>
      <div>boiling point</div><div>100.8 °C</div>
      <div>Density (d 20 °C/ 4 °C): 1.218 - 1.221</div>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sial/822254",
    )

    assert details["package_sizes"] == ["1 L", "2.5 L"]
    assert details["offers"][0]["price"] == "38.90"
    assert details["unit_price"] == "38.90"
    assert details["currency"] == "USD"
    assert details["grade"] == "synthesis grade"
    assert details["purity"] == "≥99% (acidimetric)"
    assert details["storage_temp"] == "2-30°C"
    assert details["signal_word"] == "Danger"
    assert details["ghs_hazard_codes"] == ["GHS02", "GHS06", "GHS05"]
    assert details["hazard_codes"] == ["H226", "H302", "H314", "H331"]
    assert details["storage_class"] == "3 - Flammable liquids"
    assert details["flash_point_c"] == 49.5
    assert details["boiling_point_c"] == 100.8
    assert details["density_g_ml"] == 1.218


def test_parse_sigma_product_page_html_extracts_package_sizes_from_next_data() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "179973",
                "materialIds": [
                  "179973-25L",
                  "179973-4X4L-PB",
                  "179973-1L",
                  "179973-2.5L",
                  "179973-6X1L"
                ]
              }
            }
          }
        }
      }
      </script>
      <div>signalword</div><div>Danger</div>
      <div>Storage Class</div><div>3 - Flammable liquids</div>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/179973",
    )

    assert details["package_sizes"] == ["25 L", "4 x 4 L", "1 L", "2.5 L", "6 x 1 L"]


def test_parse_sigma_product_page_html_extracts_package_sizes_and_sku_variants_from_material_ids() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "693065",
                "materialIds": [
                  "693065-500MG",
                  "693065-100MG",
                  "693065-2X1VL"
                ],
                "descriptions": [
                  {
                    "label": "Packaging",
                    "values": ["is packaged in 5-500ML amber glass bottles"]
                  }
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/693065",
    )

    assert details["package_sizes"] == ["500 mg", "100 mg", "2 x 1 VL", "5 x 500 mL"]
    assert details["supplier_sku_variants"] == ["693065-500MG", "693065-100MG", "693065-2X1VL"]


def test_parse_sigma_product_page_html_extracts_next_data_physchem_and_availability() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "693065",
                "empiricalFormula": "C<SUB>44</SUB>H<SUB>32</SUB>P<SUB>2</SUB>",
                "molecularWeight": "622.67",
                "materialIds": ["693065-500MG"],
                "compliance": [
                  {"key": "storage_class_code", "value": "11 - Combustible Solids"},
                  {"key": "flash_point_c", "value": "Not applicable"}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/693065",
    )

    assert details["molecular_formula"] == "C44H32P2"
    assert details["molecular_weight"] == 622.67
    assert details["storage_class"] == "11 - Combustible Solids"
    assert details["_page_section_availability"]["physchem"] is True
    assert details["_page_section_availability"]["safety"] is False
    assert details["_page_section_availability"]["storage"] is True


def test_parse_sigma_product_page_html_prefers_next_data_attributes_over_brittle_text() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "459844",
                "empiricalFormula": "C<SUB>2</SUB>H<SUB>6</SUB>O",
                "molecularWeight": "46.07",
                "keyAttributes": [
                  {"label": "assay", "values": ["&#8805;99.5%"]},
                  {"label": "grade", "values": ["ACS reagent"]},
                  {"label": "bp", "values": ["78.3&#160;°C"]}
                ],
                "attributes": [
                  {"label": "grade", "values": ["ACS reagent"]},
                  {"label": "assay", "values": ["&#8805;99.5%"]},
                  {"label": "form", "values": ["liquid"]},
                  {"label": "density", "values": ["0.789&#160;g/mL&#160;at 20&#160;°C"]},
                  {"label": "storage temp.", "values": ["room temp"]}
                ],
                "synonyms": ["Ethanol", "absolute alcohol", "non-denatured ethanol"],
                "compliance": [
                  {"key": "storage_class_code", "value": "3 - Flammable liquids"},
                  {"key": "signalword", "value": "Danger"},
                  {"key": "flash_point_c", "value": "13 °C"}
                ],
                "materialIds": ["459844-500ML", "459844-1L"]
              }
            }
          }
        }
      }
      </script>
      <div>grade</div><div>:</div>
      <div>assay</div><div>:</div>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/459844",
    )

    assert details["grade"] == "ACS reagent"
    assert details["purity"] == "≥99.5%"
    assert details["storage_temp"] == "room temp"
    assert details["physical_form"] == "liquid"
    assert details["synonyms"] == ["Ethanol", "absolute alcohol", "non-denatured ethanol"]
    assert details["boiling_point_c"] == 78.3
    assert details["density_g_ml"] == 0.789
    assert details["flash_point_c"] == 13.0


def test_parse_sigma_product_page_html_handles_density_units_and_unicode_minus() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "294993",
                "attributes": [
                  {"label": "density", "values": ["0.7&#160;g/cm<SUP>3</SUP>&#160;at -33&#160;°C"]},
                  {"label": "bp", "values": ["&#8722;33&#160;°C (lit.)"]}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/294993",
    )

    assert details["density_g_ml"] == 0.7
    assert details["boiling_point_c"] == -33.0


def test_parse_sigma_product_page_html_prefers_g_ml_density_when_multiple_values_present() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "DX0796",
                "attributes": [
                  {"label": "density", "values": ["1.25&#160;g/cm<SUP>3</SUP>&#160;at 20&#160;°C", "1.256&#160;g/mL&#160;at 25&#160;°C (lit.)"]},
                  {"label": "bp", "values": ["83&#160;°C (lit.)"]}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigald/dx0796",
    )

    assert details["density_g_ml"] == 1.256
    assert details["boiling_point_c"] == 83.0


def test_parse_sigma_product_page_html_uses_midpoint_for_boiling_point_ranges() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "296309",
                "attributes": [
                  {"label": "bp", "values": ["100-102&#160;°C (lit.)"]}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sial/296309",
    )

    assert details["boiling_point_c"] == 101.0


def test_parse_sigma_product_page_html_ignores_pressure_qualified_boiling_points() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "G5516",
                "attributes": [
                  {"label": "bp", "values": ["182&#160;°C/20&#160;mmHg (lit.)"]}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sigma/g5516",
    )

    assert "boiling_point_c" not in details


def test_parse_sigma_product_page_html_joins_multiple_grade_values() -> None:
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {
        "props": {
          "pageProps": {
            "data": {
              "getProductDetail": {
                "productNumber": "32208",
                "attributes": [
                  {"label": "grade", "values": ["absolute", "puriss."]},
                  {"label": "assay", "values": ["&#8805;99.5% (GC)"]}
                ]
              }
            }
          }
        }
      }
      </script>
    </body></html>
    """

    details = sigma_enrichment._parse_sigma_product_page_html(
        html,
        product_url="https://www.sigmaaldrich.com/US/en/product/sial/32208",
    )

    assert details["grade"] == "absolute, puriss."


def test_discover_sigma_candidate_enriches_from_product_page() -> None:
    fallback = {"name": "formic acid", "cas_number": "64-18-6"}
    results = [
        {
            "href": "https://www.sigmaaldrich.com/US/en/product/sial/822254",
            "title": "Formic acid for synthesis | Sigma-Aldrich",
            "body": "CAS 64-18-6",
        }
    ]

    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=results):
        with patch.object(
            sigma_enrichment,
            "_cached_sigma_product_details",
            return_value={
                "package_sizes": ["1 L"],
                "offers": [{"package_size": "1 L", "price": "38.90", "currency": "USD"}],
                "ghs_hazard_codes": ["GHS02", "GHS06", "GHS05"],
                "hazard_codes": ["H226", "H302", "H314", "H331"],
                "signal_word": "Danger",
                "storage_class": "3 - Flammable liquids",
                "flash_point_c": 49.5,
            },
        ):
            sigma_enrichment._SEARCH_CACHE_DATA = {}
            candidate = discover_sigma_candidate("formic acid", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "822254"
    assert candidate["package_sizes"] == ["1 L"]
    assert candidate["signal_word"] == "Danger"
    assert candidate["flash_point_c"] == 49.5


def test_build_sigma_record_keeps_valid_cas_when_title_contains_prefixed_digits() -> None:
    fallback = {
        "name": "ammonium chloride",
        "supplier": "pubchem",
        "cas_number": "12125-02-9",
    }
    candidate = {
        "product_url": "https://www.sigmaaldrich.com/US/en/product/sigald/213330",
        "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sigald/213330",
        "product_code": "213330",
        "product_title": "Ammonium chloride ACS reagent, = 99.5 12125-02-9",
        "cas_number": "12125-02-9",
        "capture_confidence": 0.7,
        "evidence_text": "Sigma search matched",
        "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sigald/213330",
        "search_query": "site:sigmaaldrich.com ammonium chloride",
    }

    enriched = build_sigma_record(fallback, candidate)
    assert enriched["cas_number"] == "12125-02-9"


def test_discover_sigma_candidate_prefers_fallback_cas_when_result_prepends_digits() -> None:
    fallback = {"name": "nitric acid", "cas_number": "7697-37-2"}
    results = [
        {
            "href": "https://www.sigmaaldrich.com/LU/en/product/sial/695041",
            "title": "Nitricacid ACS reagent, = 90.07697-37-2",
            "body": "",
        }
    ]
    with patch("chemconsensus.tools.sigma_enrichment.search_web", return_value=results):
        sigma_enrichment._SEARCH_CACHE_DATA = {}
        candidate = discover_sigma_candidate("nitric acid", fallback)

    assert candidate is not None
    assert candidate["cas_number"] == "7697-37-2"


def test_cached_search_reuses_saved_payload(tmp_path: Path) -> None:
    cache_path = tmp_path / "sigma_cache.json"
    calls = {"count": 0}

    def fake_search(query: str, **_: object):
        calls["count"] += 1
        return [{"title": "hit", "href": "https://www.sigmaaldrich.com/US/en/product/sial/322415", "body": query}]

    with patch.object(sigma_enrichment, "_SIGMA_SEARCH_CACHE", cache_path):
        with patch("chemconsensus.tools.sigma_enrichment.search_web", side_effect=fake_search):
            sigma_enrichment._SEARCH_CACHE_DATA = None
            first = _cached_search("methanol sigma aldrich", max_results=4)
            second = _cached_search("methanol sigma aldrich", max_results=4)

    assert first == second
    assert calls["count"] == 1


def test_should_preserve_existing_sigma_record_for_manual_entries() -> None:
    record = {
        "supplier": "sigma-aldrich",
        "source_capture_method": "search-assisted manual extraction",
    }
    assert should_preserve_existing_sigma_record(record) is True


def test_should_preserve_existing_sigma_record_for_high_confidence_discovery() -> None:
    record = {
        "supplier": "sigma-aldrich",
        "source_capture_method": "sigma-search-discovery + pubchem-fallback",
        "capture_confidence": 0.91,
        "needs_review": False,
    }
    assert should_preserve_existing_sigma_record(record) is True


def test_enrich_sigma_record_preserves_existing_manual_file(tmp_path: Path) -> None:
    fallback_path = tmp_path / "acetone.json"
    sigma_path = tmp_path / "acetone_sigma.json"
    fallback_path.write_text(json.dumps({"name": "acetone", "cas_number": "67-64-1"}), encoding="utf-8")
    sigma_path.write_text(
        json.dumps(
            {
                "name": "acetone",
                "supplier": "sigma-aldrich",
                "source_capture_method": "search-assisted manual extraction",
                "offers": [{"package_size": "1 L", "price": "80.10"}],
            }
        ),
        encoding="utf-8",
    )

    record, status = enrich_sigma_record(fallback_path, sigma_path)

    assert status["status"] == "preserved"
    assert record is not None
    assert record["supplier"] == "sigma-aldrich"


def test_resolve_fallback_supplier_record_matches_query_name(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "supplier_sds"
    fallback_dir.mkdir()
    (fallback_dir / "triethylamine.json").write_text(
        json.dumps({"name": "triethylamine", "cas_number": "121-44-8"}),
        encoding="utf-8",
    )

    index = _load_fallback_supplier_index(fallback_dir)
    matched = resolve_fallback_supplier_record(index, {"query_name": "triethylamine", "supplier": "sigma-aldrich"})

    assert matched is not None
    assert matched["cas_number"] == "121-44-8"


def test_generate_alias_variants_cover_common_sigma_names() -> None:
    variants = sigma_enrichment._generate_name_variants("n-butanol")
    assert "1-butanol" in variants
    assert "butyl alcohol" in variants


def test_generate_alias_variants_include_fallback_name_hints() -> None:
    fallback = {
        "name": "ethanol",
        "synonyms": ["Ethyl alcohol", "absolute alcohol", "64-17-5", "C2H6O"],
        "iupac_name": "ethanol",
    }

    variants = sigma_enrichment._generate_name_variants("ethanol", fallback_record=fallback)

    assert "Ethyl alcohol" in variants
    assert "absolute alcohol" in variants
    assert "64-17-5" not in variants
    assert "C2H6O" not in variants


def test_merge_sigma_import_record_preserves_fallback_safety_fields() -> None:
    fallback = {
        "name": "triethylamine",
        "supplier": "pubchem",
        "cas_number": "121-44-8",
        "ghs_hazard_codes": ["H225", "H302"],
        "signal_word": "Danger",
    }
    imported = {
        "query_name": "triethylamine",
        "supplier": "sigma-aldrich",
        "product_title": "Triethylamine, ReagentPlus, = 99.5%",
        "product_code": "471283",
        "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/471283",
        "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/471283",
        "package_sizes": ["100 mL", "1 L"],
        "offers": [{"package_size": "100 mL", "price": "30.10"}],
        "capture_confidence": 0.98,
        "evidence_text": "Visible Sigma product card",
        "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sial/471283",
        "source_capture_method": "manual-seed",
    }

    merged = merge_sigma_import_record(fallback, imported)

    assert merged["name"] == "triethylamine"
    assert merged["product_code"] == "471283"
    assert merged["package_sizes"] == ["100 mL", "1 L"]
    assert merged["ghs_hazard_codes"] == ["H225", "H302"]
    assert merged["source_capture_method"] == "manual-seed"


def test_build_sigma_record_prefers_page_level_physchem_fields() -> None:
    fallback = {
        "name": "formic acid",
        "supplier": "pubchem",
        "cas_number": "64-18-6",
        "ghs_hazard_codes": ["H314"],
        "signal_word": "Warning",
    }
    candidate = {
        "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/822254",
        "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/822254",
        "product_code": "822254",
        "product_title": "Formic acid for synthesis",
        "cas_number": "64-18-6",
        "package_sizes": ["1 L"],
        "offers": [{"package_size": "1 L", "price": "38.90", "currency": "USD"}],
        "unit_price": "38.90",
        "currency": "USD",
        "ghs_hazard_codes": ["GHS02", "GHS06", "GHS05"],
        "hazard_codes": ["H226", "H302", "H314", "H331"],
        "signal_word": "Danger",
        "flash_point_c": 49.5,
        "boiling_point_c": 100.8,
        "density_g_ml": 1.218,
        "storage_class": "3 - Flammable liquids",
        "storage_temp": "2-30°C",
        "capture_confidence": 0.92,
        "evidence_text": "Sigma page extracted",
        "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sial/822254",
    }

    enriched = build_sigma_record(fallback, candidate)

    assert enriched["package_sizes"] == ["1 L"]
    assert enriched["offers"][0]["price"] == "38.90"
    assert enriched["signal_word"] == "Danger"
    assert enriched["flash_point_c"] == 49.5
    assert enriched["boiling_point_c"] == 100.8
    assert enriched["density_g_ml"] == 1.218
    assert enriched["storage_class"] == "3 - Flammable liquids"
    assert enriched["source_capture_method"] == "sigma-page-extraction + pubchem-fallback"
