from unittest.mock import patch

from chemconsensus.tools.fisher_adapter import (
    enrich_fisher_candidate,
    parse_fisher_product_page_html,
    search_fisher_catalog,
)


FISHER_SAMPLE_HTML = """
<html><body>
<script>
var _productServiceResponse = {};
_productServiceResponse.items = [
  {
    "partNumber":"A181",
    "productTitleNoGlyphs":"Acetone (Certified ACS), Fisher Chemical&trade;",
    "orderingAttributes":{"Quantity":{"value":"1 L"},"Packaging":{"value":"HDPE Bottle"}},
    "uncondensedPartNumber":"A18-1",
    "urls":{"seoUrl":"/shop/products/acetone-certified-acs-fisher-chemical-12/A181"},
    "chemicalIdentifiers":{"CAS":"67-64-1"},
    "specifications":{
      "Molecular Formula":"C<sub>3</sub>H<sub>6</sub>O",
      "Molecular Weight (g/mol)":"58.08",
      "Density":"0.790g/cm³",
      "Flash Point":"-20&deg;C",
      "Boiling Point":"56&deg;C",
      "Percent Purity":"&ge;99.5%",
      "Grade":"ACS",
      "Physical Form":"Liquid"
    },
    "safetyAndHandling":{
      "ChemAlertStorageSymbol":"White",
      "RecommendedStorage":"Ambient temperatures",
      "HealthHazard2":"<b>DANGER!</b>",
      "HealthHazard3":"<b>Emergency Overview</b><br/>Flammable liquid and vapor.",
      "DOTInformation":"DOT Class 3, : Flammable Liquid"
    }
  },
  {
    "partNumber":"A184",
    "productTitleNoGlyphs":"Acetone (Certified ACS), Fisher Chemical&trade;",
    "orderingAttributes":{"Quantity":{"value":"4 L"},"Packaging":{"value":"Glass Bottle"}},
    "uncondensedPartNumber":"A18-4",
    "urls":{"seoUrl":"/shop/products/acetone-certified-acs-fisher-chemical-12/A184"},
    "chemicalIdentifiers":{"CAS":"67-64-1"},
    "specifications":{"Density":"0.790g/cm³","Flash Point":"-20&deg;C","Boiling Point":"56&deg;C"}
  }
];
</script>
</body></html>
"""


def test_parse_fisher_product_page_html_extracts_physchem_fields() -> None:
    details = parse_fisher_product_page_html(
        FISHER_SAMPLE_HTML,
        product_url="https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A18-1",
    )

    assert details["product_title"] == "Acetone (Certified ACS), Fisher Chemical™"
    assert details["product_code"] == "A18-1"
    assert details["cas_number"] == "67-64-1"
    assert details["package_sizes"] == ["1 L", "4 L"]
    assert details["offers"][0]["package_size"] == "1 L"
    assert details["offers"][0]["packaging"] == "HDPE Bottle"
    assert details["offers"][1]["product_code"] == "A18-4"
    assert details["purity"] == "≥99.5%"
    assert details["grade"] == "ACS"
    assert details["molecular_formula"] == "C 3 H 6 O"
    assert details["molecular_weight"] == 58.08
    assert details["physical_form"] == "Liquid"
    assert details["storage_class"] == "ChemAlert White"
    assert details["storage_temp"] == "Ambient temperatures"
    assert details["transport_hazard_class"] == "3"
    assert details["transport_hazard_name"] == "Flammable Liquid"
    assert details["signal_word"] == "Danger"
    assert details["flash_point_c"] == -20.0
    assert details["boiling_point_c"] == 56.0
    assert details["density_g_ml"] == 0.79
    assert details["handling_notes"][0].startswith("Emergency Overview")
    assert details["product_url"] == "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A181"


def test_parse_fisher_product_page_html_ignores_percent_only_density() -> None:
    html_content = """
    <html><body><script>
    var _productServiceResponse = {};
    _productServiceResponse.items = [{
      "partNumber":"Z1",
      "productTitleNoGlyphs":"Zinc chloride, 98%, extra pure",
      "orderingAttributes":{"Quantity":{"value":"25 g"},"Packaging":{"value":"Glass Bottle"}},
      "uncondensedPartNumber":"AC196840025",
      "urls":{"seoUrl":"/shop/products/zinc-chloride-98-extra-pure-thermo-scientific/AC196840025"},
      "chemicalIdentifiers":{"CAS":"7646-85-7"},
      "specifications":{"Density":"98%","Boiling Point":"732°C","Flash Point":"","Percent Purity":"98%"}
    }];
    </script></body></html>
    """

    details = parse_fisher_product_page_html(
        html_content,
        product_url="https://www.fishersci.com/shop/products/zinc-chloride-98-extra-pure-thermo-scientific/AC196840025",
    )

    assert "density_g_ml" not in details


def test_enrich_fisher_candidate_merges_page_details() -> None:
    candidate = {
        "supplier": "fisher-scientific",
        "product_url": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A18-1",
        "product_code": "A18-1",
        "product_title": "Acetone",
        "cas_number": "67-64-1",
    }

    with patch("chemconsensus.tools.fisher_adapter.fetch_fisher_page_html", return_value=FISHER_SAMPLE_HTML):
        enriched = enrich_fisher_candidate(candidate)

    assert enriched["package_sizes"] == ["1 L", "4 L"]
    assert enriched["physical_form"] == "Liquid"
    assert enriched["signal_word"] == "Danger"
    assert enriched["flash_point_c"] == -20.0
    assert enriched["transport_hazard_class"] == "3"


def test_parse_fisher_product_page_html_extracts_transport_details_without_chemalert() -> None:
    html_content = """
    <html><body><script>
    var _productServiceResponse = {};
    _productServiceResponse.items = [{
      "partNumber":"A18067",
      "productTitleNoGlyphs":"Phosphoric Acid, 85%, Thermo Scientific Chemicals",
      "orderingAttributes":{"Quantity":{"value":"500 mL"},"Packaging":{"value":"Bottle"}},
      "uncondensedPartNumber":"AAA18067AP",
      "urls":{"seoUrl":"/shop/products/phosphoric-acid-85-aq-soln-thermo-scientific/AAA18067AP"},
      "chemicalIdentifiers":{"CAS":"7664-38-2"},
      "specifications":{"Physical Form":"Liquid"},
      "safetyAndHandling":{
        "RecommendedStorage":"Ambient temperatures",
        "DOTInformation":"Transport Hazard Class: 8; Packing Group: III; Proper Shipping Name: PHOSPHORIC ACID SOLUTION"
      }
    }];
    </script></body></html>
    """

    details = parse_fisher_product_page_html(
        html_content,
        product_url="https://www.fishersci.com/shop/products/phosphoric-acid-85-aq-soln-thermo-scientific/AAA18067AP",
    )

    assert "storage_class" not in details
    assert details["storage_temp"] == "Ambient temperatures"
    assert details["transport_hazard_class"] == "8"
    assert "transport_hazard_name" not in details
    assert details["transport_packing_group"] == "III"
    assert details["transport_shipping_name"] == "PHOSPHORIC ACID SOLUTION"


def test_parse_fisher_product_page_html_marks_storage_unavailable_when_page_lacks_it() -> None:
    html_content = """
    <html><body><script>
    var _productServiceResponse = {};
    _productServiceResponse.items = [{
      "partNumber":"AC388315000",
      "productTitleNoGlyphs":"Potassium cyanide, 97%, extra pure, Thermo Scientific Chemicals",
      "orderingAttributes":{"Quantity":{"value":"500 g"},"Packaging":{"value":"Bottle"}},
      "uncondensedPartNumber":"AC388315000",
      "urls":{"seoUrl":"/shop/products/potassium-cyanide-97-extra-pure-thermo-scientific/AC388315000"},
      "chemicalIdentifiers":{"CAS":"151-50-8"},
      "specifications":{"Physical Form":"Crystalline Powder","Percent Purity":"97%","Formula Weight":"65.12"},
      "safetyAndHandling":{"HealthHazard1":"Fatal if swallowed","HealthHazard2":"Very toxic to aquatic life"}
    }];
    </script></body></html>
    """

    details = parse_fisher_product_page_html(
        html_content,
        product_url="https://www.fishersci.com/shop/products/potassium-cyanide-97-extra-pure-thermo-scientific/AC388315000",
    )

    assert details["_page_section_availability"]["storage"] is False
    assert details["_page_section_availability"]["safety"] is True
    assert details["_page_section_availability"]["physchem"] is True
    assert "storage_temp" not in details


def test_parse_fisher_product_page_html_does_not_mark_storage_available_from_dot_only() -> None:
    html_content = """
    <html><body><script>
    var _productServiceResponse = {};
    _productServiceResponse.items = [{
      "partNumber":"T397500",
      "productTitleNoGlyphs":"Tetrahydrofuran, HPLC grade",
      "orderingAttributes":{"Quantity":{"value":"500 mL"},"Packaging":{"value":"Bottle"}},
      "uncondensedPartNumber":"T397-500",
      "urls":{"seoUrl":"/shop/products/tetrahydrofuran/T397500"},
      "chemicalIdentifiers":{"CAS":"109-99-9"},
      "specifications":{
        "Molecular Formula":"C4H8O",
        "Molecular Weight (g/mol)":"72.11",
        "Boiling Point":"66°C",
        "Density":"0.880g/cm³"
      },
      "safetyAndHandling":{
        "HealthHazard2":"<b>DANGER!</b>",
        "DOTInformation":"Transport Hazard Class: 3"
      }
    }];
    </script></body></html>
    """

    details = parse_fisher_product_page_html(
        html_content,
        product_url="https://www.fishersci.com/shop/products/tetrahydrofuran/T397500",
    )

    assert details["_page_section_availability"]["storage"] is False
    assert details["_page_section_availability"]["safety"] is True
    assert details["molecular_formula"] == "C4H8O"
    assert details["molecular_weight"] == 72.11


def test_parse_fisher_product_page_html_accepts_packaging_group_variant() -> None:
    html_content = """
    <html><body><script>
    var _productServiceResponse = {};
    _productServiceResponse.items = [{
      "partNumber":"AA1252230",
      "productTitleNoGlyphs":"Chromium(VI) oxide, 99%, Thermo Scientific Chemicals",
      "orderingAttributes":{"Quantity":{"value":"25 g"},"Packaging":{"value":"Bottle"}},
      "uncondensedPartNumber":"AA1252230",
      "urls":{"seoUrl":"/shop/products/chromium-vi-oxide-99-thermo-scientific/AA1252230"},
      "chemicalIdentifiers":{"CAS":"1333-82-0"},
      "safetyAndHandling":{
        "RecommendedStorage":"Ambient temperatures",
        "DOTInformation":"Transport Hazard Class: 5.1; Packaging Group: II; Proper Shipping Name: CHROMIUM TRIOXIDE"
      }
    }];
    </script></body></html>
    """

    details = parse_fisher_product_page_html(
        html_content,
        product_url="https://www.fishersci.com/shop/products/chromium-vi-oxide-99-thermo-scientific/AA1252230",
    )

    assert details["transport_hazard_class"] == "5.1"
    assert "transport_hazard_name" not in details
    assert details["transport_packing_group"] == "II"
    assert details["transport_shipping_name"] == "CHROMIUM TRIOXIDE"


def test_search_fisher_catalog_parses_product_links() -> None:
    search_html = """
    <html><body>
      <a href="/shop/products/acetone-certified-acs-fisher-chemical-12/A184"></a>
      <a href="/shop/products/acetone-certified-acs-fisher-chemical-12/A184#?keyword=acetone">
        Acetone (Certified ACS), Fisher Chemical&trade;
      </a>
      <a href="/shop/products/acetone-hplc-fisher-chemical-6/A9494#?keyword=acetone">
        Acetone (HPLC), Fisher Chemical&trade;
      </a>
    </body></html>
    """

    with patch("chemconsensus.tools.fisher_adapter.requests.get") as get:
        get.return_value.ok = True
        get.return_value.text = search_html
        search_fisher_catalog.cache_clear()
        results = search_fisher_catalog("acetone")

    assert len(results) == 2
    assert results[0]["href"] == "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A184"
    assert results[0]["title"] == "Acetone (Certified ACS), Fisher Chemical™"
    assert results[1]["href"].endswith("/A9494")
