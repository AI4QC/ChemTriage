from unittest.mock import patch

from chemconsensus.tools.tci_adapter import enrich_tci_candidate, parse_tci_product_page_html, search_tci_catalog


TCI_SAMPLE_HTML = """
<html><body>
<div class="product-details page-title">
  <h2><span class="casNo boldText">CAS RN:</span><span class="cas productVal">107-06-2</span> <span class="sku boldText">Product Number:</span><span class="code productVal">D0310</span></h2>
  <h1 class="name">1,2-Dichloroethane [for Spectrophotometry]</h1>
</div>
Purity: >99.5%(GC)
Synonyms:
Ethylene dichloride
1,2-Dichloroethylene
Product Documents:
<a href="/US/en/msds/D0310">SDS</a>
<a href="/US/en/specification/D0310">Specifications</a>
<a href="/US/en/coa/D0310">C of A & Other Certificates</a>
Size Unit Price Saitama (Kawaguchi) Hyogo (Amagasaki)
250ML
¥4,600
General Information
Product Number D0310
Purity / Analysis Method >99.5%(GC)
Molecular Formula / Molecular Weight C2H4Cl2 = 98.96
Grade SG
Physical State (20 deg.C) Liquid
Storage Temperature Room Temperature (Recommended in a cool and dark place, &lt;15°C)
CAS RN 107-06-2
Reaxys Registry Number 635691
PubChem Substance ID 24847763
MDL Number MFCD00000881
Specifications & Properties
Boiling Point 82 °C
Flash point 17 °C
Specific Gravity (20/20) 1.26
Safety & Regulations
Signal Word Danger
Hazard Statements H331 : Toxic if inhaled.
H302 : Harmful if swallowed.
H225 : Highly flammable liquid and vapor.
</body></html>
"""


def test_parse_tci_product_page_html_extracts_physchem_fields() -> None:
    details = parse_tci_product_page_html(
        TCI_SAMPLE_HTML,
        product_url="https://www.tcichemicals.com/JP/en/p/D0310",
    )

    assert details["product_title"] == "1,2-Dichloroethane [for Spectrophotometry]"
    assert details["product_code"] == "D0310"
    assert details["cas_number"] == "107-06-2"
    assert details["purity"] == ">99.5%(GC)"
    assert details["grade"] == "SG"
    assert details["synonyms"] == ["Ethylene dichloride", "1,2-Dichloroethylene"]
    assert details["molecular_formula"] == "C2H4Cl2"
    assert details["molecular_weight"] == 98.96
    assert details["reaxys_registry_number"] == "635691"
    assert details["pubchem_substance_id"] == "24847763"
    assert details["mdl_number"] == "MFCD00000881"
    assert details["product_url"] == "https://www.tcichemicals.com/JP/en/p/D0310"
    assert details["product_documents"]["sds"] == "https://www.tcichemicals.com/US/en/msds/D0310"
    assert details["product_documents"]["specifications"] == "https://www.tcichemicals.com/US/en/specification/D0310"
    assert details["product_documents"]["coa"] == "https://www.tcichemicals.com/US/en/coa/D0310"
    assert details["package_sizes"] == ["250mL"]
    assert details["offers"][0]["price"] == "4600"
    assert details["offers"][0]["currency"] == "JPY"
    assert details["unit_price"] == "4600"
    assert details["currency"] == "JPY"
    assert details["storage_temp"].startswith("Room Temperature")
    assert details["signal_word"] == "Danger"
    assert details["ghs_hazard_codes"] == ["H331", "H302", "H225"]
    assert details["boiling_point_c"] == 82.0
    assert details["flash_point_c"] == 17.0
    assert details["density_g_ml"] == 1.26


def test_parse_tci_product_page_html_extracts_transport_inventory_and_categories() -> None:
    html_content = """
    <html><body>
      <div class="product-details page-title">
        <h2><span class="cas productVal">1122-58-3</span> <span class="code productVal">D1450</span></h2>
        <h1 class="name">4-Dimethylaminopyridine</h1>
      </div>
      <table id="PricingTable">
        <thead>
          <tr>
            <th>Size</th>
            <th>Unit Price</th>
            <th>Philadelphia, PA</th>
            <th>Portland, OR</th>
            <th>Japan*</th>
            <th>Quantity</th>
            <th>Shipping Information</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>25G</td>
            <td>$26.00</td>
            <td>1</td>
            <td>Ships from Philadelphia the same day*</td>
            <td>&ge;40</td>
            <td>0</td>
            <td>Shipping Simulation</td>
          </tr>
        </tbody>
      </table>
      <table>
        <tr><td>Condition to Avoid</td><td>Light Sensitive</td></tr>
        <tr><td>UN Number (DOT-AIR)</td><td>UN2811</td></tr>
        <tr><td>Class (DOT-AIR)</td><td>6.1</td></tr>
        <tr><td>Packing Group (TCI-A)</td><td>I</td></tr>
        <tr><td>HS Number</td><td>2933.39.9200</td></tr>
      </table>
      <div id="sectionCategoryTree">
        <a href="/US/en/c/12603">Synthetic Reagents</a>
        <a href="/US/en/c/12624">Coupling [Synthetic Reagents]</a>
      </div>
    </body></html>
    """

    details = parse_tci_product_page_html(html_content, product_url="https://www.tcichemicals.com/US/en/p/D1450")

    assert details["package_sizes"] == ["25G"]
    assert details["offers"] == [
        {
            "package_size": "25G",
            "price": "26.00",
            "currency": "USD",
            "availability_by_location": {
                "Philadelphia, PA": "1",
                "Portland, OR": "Ships from Philadelphia the same day*",
                "Japan": "≥40",
            },
        }
    ]
    assert details["condition_to_avoid"] == "Light Sensitive"
    assert details["transport_un_number"] == "UN2811"
    assert details["transport_hazard_class"] == "6.1"
    assert details["transport_packing_group"] == "I"
    assert details["hs_number"] == "2933.39.9200"
    assert details["product_categories"] == [
        "Synthetic Reagents",
        "Coupling [Synthetic Reagents]",
    ]


def test_parse_tci_product_page_html_marks_empty_safety_section_unavailable() -> None:
    html_content = """
    <html><body>
      <div class="product-details page-title">
        <h2><span class="cas productVal">115-39-9</span> <span class="code productVal">B0631</span></h2>
        <h1 class="name">Bromophenol Blue</h1>
      </div>
      <table id="PricingTable">
        <tbody><tr><td>25G</td><td>$21.00</td></tr></tbody>
      </table>
      Product Number B0631
      Molecular Formula / Molecular Weight C19H10Br4O5S = 669.96
      Physical State (20 deg.C) Solid
      Storage Temperature Room Temperature
      Safety & Regulations
      GHS
      <table class="productDetailTable"></table>
    </body></html>
    """

    details = parse_tci_product_page_html(
        html_content,
        product_url="https://www.tcichemicals.com/US/en/p/B0631",
    )

    assert details["_page_section_availability"]["commercial"] is True
    assert details["_page_section_availability"]["storage"] is True
    assert details["_page_section_availability"]["physchem"] is True
    assert details["_page_section_availability"]["safety"] is False


def test_enrich_tci_candidate_merges_page_details() -> None:
    candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/JP/en/p/D0310",
        "product_code": "D0310",
        "product_title": "1,2-Dichloroethane",
        "cas_number": "107-06-2",
    }

    with patch("chemconsensus.tools.tci_adapter.fetch_page_html", return_value=TCI_SAMPLE_HTML):
        enriched = enrich_tci_candidate(candidate)

    assert enriched["package_sizes"] == ["250mL"]
    assert enriched["unit_price"] == "4600"
    assert enriched["signal_word"] == "Danger"
    assert enriched["flash_point_c"] == 17.0
    assert enriched["molecular_formula"] == "C2H4Cl2"
    assert enriched["product_url"] == "https://www.tcichemicals.com/US/en/p/D0310"
    assert enriched["product_documents"]["sds"] == "https://www.tcichemicals.com/US/en/msds/D0310"


def test_enrich_tci_candidate_prefers_canonical_us_product_url() -> None:
    candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/JP/en/p/D0310",
        "product_code": "D0310",
    }

    calls: list[str] = []

    def fake_fetch(url: str, locale: str = "en-US") -> str:
        calls.append(url)
        return TCI_SAMPLE_HTML

    with patch("chemconsensus.tools.tci_adapter.fetch_page_html", side_effect=fake_fetch):
        enriched = enrich_tci_candidate(candidate)

    assert calls == ["https://www.tcichemicals.com/US/en/p/D0310"]
    assert enriched["product_url"] == "https://www.tcichemicals.com/US/en/p/D0310"


def test_enrich_tci_candidate_falls_back_to_original_locale_when_us_page_is_sparse() -> None:
    candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/JP/en/p/D0310",
        "product_code": "D0310",
    }

    calls: list[str] = []

    def fake_fetch(url: str, locale: str = "en-US") -> str:
        calls.append(url)
        if url.endswith("/US/en/p/D0310"):
            return "<html><body>Page Not Found</body></html>"
        return TCI_SAMPLE_HTML

    with patch("chemconsensus.tools.tci_adapter.fetch_page_html", side_effect=fake_fetch):
        enriched = enrich_tci_candidate(candidate)

    assert calls == [
        "https://www.tcichemicals.com/US/en/p/D0310",
        "https://www.tcichemicals.com/JP/en/p/D0310",
    ]
    assert enriched["product_url"] == "https://www.tcichemicals.com/JP/en/p/D0310"
    assert enriched["package_sizes"] == ["250mL"]


def test_enrich_tci_candidate_tries_known_locale_fallbacks_for_sparse_us_records() -> None:
    candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/P0453",
        "product_code": "P0453",
    }

    calls: list[str] = []

    def fake_fetch(url: str, locale: str = "en-US") -> str:
        calls.append(url)
        if url.endswith("/US/en/p/P0453"):
            return "<html><body>Page Not Found</body></html>"
        if url.endswith("/JP/en/p/P0453"):
            return TCI_SAMPLE_HTML.replace("D0310", "P0453").replace("107-06-2", "110-89-4").replace(
                "1,2-Dichloroethane [for Spectrophotometry]",
                "Piperidine",
            )
        return ""

    with patch("chemconsensus.tools.tci_adapter.fetch_page_html", side_effect=fake_fetch):
        enriched = enrich_tci_candidate(candidate)

    assert calls[:2] == [
        "https://www.tcichemicals.com/US/en/p/P0453",
        "https://www.tcichemicals.com/JP/en/p/P0453",
    ]
    assert enriched["product_url"] == "https://www.tcichemicals.com/JP/en/p/P0453"


def test_parse_tci_product_page_html_prefers_dom_identity_fields() -> None:
    html_content = """
    <html><body>
      <title>N,N-Diisopropylethylamine | 7087-68-5 | TCI AMERICA</title>
      <div class="product-details page-title">
        <h2><span class="cas productVal">7087-68-5</span> <span class="code productVal">D1599</span></h2>
        <h1 class="name"><i>N</i>,<i>N</i>-Diisopropylethylamine</h1>
      </div>
      Product Number D2937
      CAS RN 1122-58-3
      Physical State (20 deg.C) Liquid
      Storage Temperature Room Temperature
    </body></html>
    """

    details = parse_tci_product_page_html(html_content, product_url="https://www.tcichemicals.com/US/en/p/D1599")

    assert details["product_title"] == "N,N-Diisopropylethylamine"
    assert details["product_code"] == "D1599"
    assert details["cas_number"] == "7087-68-5"
    assert details["physical_form"] == "Liquid"


def test_parse_tci_product_page_html_resolves_document_section_anchors() -> None:
    html_content = """
    <html><body>
      <div class="product-details page-title">
        <h2><span class="cas productVal">1122-58-3</span> <span class="code productVal">D1450</span></h2>
        <h1 class="name">4-Dimethylaminopyridine</h1>
      </div>
      <a href="#docomentsSectionPDP">SDS</a>
      <a href="#">Specifications<input type="hidden" value="D1450" class="js-specification-productCode"></a>
      <a href="#docomentsSectionPDP">C of A &amp; Other Certificates</a>
    </body></html>
    """

    details = parse_tci_product_page_html(html_content, product_url="https://www.tcichemicals.com/AU/en/p/D1450")

    assert details["product_url"] == "https://www.tcichemicals.com/AU/en/p/D1450"
    assert details["product_documents"]["sds"] == "https://www.tcichemicals.com/AU/en/p/D1450#docomentsSectionPDP"
    assert details["product_documents"]["specifications"] == "https://www.tcichemicals.com/AU/en/p/D1450#docomentsSectionPDP"


def test_search_tci_catalog_uses_direct_search_url() -> None:
    seen: dict[str, object] = {}

    class FakePage:
        url = "https://www.tcichemicals.com/US/en/search/?text=4-dimethylaminopyridine"

        def goto(self, url: str, wait_until: str, timeout: int) -> None:
            seen["goto_url"] = url
            seen["wait_until"] = wait_until
            seen["timeout"] = timeout

        def wait_for_load_state(self, state: str, timeout: int) -> None:
            seen["load_state"] = (state, timeout)

        def wait_for_timeout(self, timeout: int) -> None:
            seen["wait_for_timeout"] = timeout

        def eval_on_selector_all(self, selector: str, script: str) -> list[dict[str, str]]:
            seen["selector"] = selector
            return [
                {
                    "href": "https://www.tcichemicals.com/US/en/p/D1450",
                    "text": "4-Dimethylaminopyridine",
                }
            ]

    class FakeBrowser:
        def new_page(self, **kwargs):
            seen["new_page"] = kwargs
            return FakePage()

        def close(self) -> None:
            seen["closed"] = True

    class FakeChromium:
        def launch(self, **kwargs):
            seen["launch"] = kwargs
            return FakeBrowser()

    class FakePlaywright:
        chromium = FakeChromium()

    class FakeManager:
        def __enter__(self):
            return FakePlaywright()

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

    with (
        patch("chemconsensus.tools.tci_adapter.sync_playwright", return_value=FakeManager()),
        patch("chemconsensus.tools.tci_adapter._available_browser_channel", return_value="chrome"),
    ):
        results = search_tci_catalog("4-dimethylaminopyridine", max_results=4)

    assert results == [
        {
            "href": "https://www.tcichemicals.com/US/en/p/D1450",
            "text": "4-Dimethylaminopyridine",
            "search_url": "https://www.tcichemicals.com/US/en/search/?text=4-dimethylaminopyridine",
        }
    ]
    assert seen["goto_url"] == "https://www.tcichemicals.com/US/en/search/?text=4-dimethylaminopyridine"
    assert seen["wait_for_timeout"] == 300
