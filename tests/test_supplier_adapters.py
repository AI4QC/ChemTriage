import json
import pytest
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

from scripts.enrich_supplier_catalog import _build_token_yield_priors, _score_auto_batch_path
from chemconsensus.tools.supplier_adapters import (
    build_search_supplier_record,
    discover_supplier_candidate,
    get_supplier_adapter,
    refresh_supplier_candidate_from_existing_record,
)


ROOT = Path(__file__).resolve().parents[1]


def test_tci_adapter_discovers_product_result() -> None:
    fallback = {"name": "acetone", "cas_number": "67-64-1", "ghs_hazard_codes": ["H225"]}
    results = [
        {
            "href": "https://www.tcichemicals.com/US/en/p/A0097",
            "title": "Acetone | TCI America | 67-64-1",
            "body": "Tokyo Chemical Industry product A0097",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "acetone", fallback)

    assert candidate is not None
    assert candidate["supplier"] == "tci"
    assert candidate["product_code"] == "A0097"
    assert candidate["cas_number"] == "67-64-1"


def test_tci_adapter_extracts_purity_from_search_snippet() -> None:
    fallback = {"name": "1,2-dichloroethane", "cas_number": "107-06-2"}
    results = [
        {
            "href": "https://www.tcichemicals.com/JP/en/c/03728",
            "title": "α,ω-Dichloroalkanes [Chemical Structural Class]",
            "body": (
                "Compare 1,2-Dichloroethane [for Spectrophotometry] "
                "Product Number D0310 CAS RN 107-06-2 "
                "Purity / Analysis Method: >99.5% (GC)"
            ),
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "1,2-dichloroethane", fallback)

    assert candidate is not None
    assert candidate["purity"] == ">99.5%"


def test_tci_adapter_tries_multiple_search_backends() -> None:
    fallback = {"name": "acetone", "cas_number": "67-64-1"}

    def fake_search(query: str, max_results: int = 8, timeout: float | None = None, backend: str = "auto") -> list[dict[str, str]]:
        if backend == "google":
            return []
        if backend == "brave":
            return [
                {
                    "href": "https://www.tcichemicals.com/US/en/p/A0097",
                    "title": "Acetone | TCI America | 67-64-1",
                    "body": "Tokyo Chemical Industry product A0097",
                }
            ]
        return []

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=fake_search),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "acetone", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "A0097"
    assert candidate["capture_confidence"] >= 0.7


def test_tci_adapter_uses_fisher_partner_search_fallback() -> None:
    fallback = {"name": "hbtu", "cas_number": "94790-37-1"}
    fisher_results = [
        {
            "href": "https://www.fishersci.com/shop/products/o-benzotriazol-1-yl-n-n-n-n-tetramethyluronium-hexafluorophosphate-98-thermo-scientific/AAB2359722",
            "title": "O-(1H-Benzotriazol-1-yl)-N,N,N',N'-tetramethyluronium hexafluorophosphate, 98%, TCI America™",
            "body": "CAS 94790-37-1 TCI America AAB2359722",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=fisher_results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "physical_form": "Powder"},
        ),
    ):
        candidate = discover_supplier_candidate("tci", "hbtu", fallback)

    assert candidate is not None
    assert candidate["supplier"] == "tci"
    assert candidate["product_code"] == "AAB2359722"
    assert candidate["product_url"].startswith("https://www.fishersci.com/")


def test_tci_adapter_uses_browser_site_search_before_web_search() -> None:
    fallback = {"name": "dmap", "cas_number": "1122-58-3"}
    browser_results = [
        {
            "href": "https://www.tcichemicals.com/US/en/p/D1450",
            "text": "4-Dimethylaminopyridine",
            "search_url": "https://www.tcichemicals.com/US/en/search/?text=4-dimethylaminopyridine",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=browser_results),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_tci_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "product_title": "4-Dimethylaminopyridine",
                "product_code": "D1450",
                "cas_number": "1122-58-3",
                "package_sizes": ["25G"],
                "signal_word": "Warning",
            },
        ),
    ):
        candidate = discover_supplier_candidate("tci", "dmap", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "D1450"
    assert candidate["cas_number"] == "1122-58-3"
    assert candidate["search_query"] == "tci-browser-search:4-dimethylaminopyridine"


def test_tci_adapter_uses_fallback_synonym_variant_for_browser_search() -> None:
    fallback = {
        "name": "ethanol",
        "cas_number": "64-17-5",
        "synonyms": ["Ethyl alcohol", "absolute alcohol", "64-17-5", "C2H6O"],
    }

    def fake_search_tci_catalog(query: str, max_results: int = 8) -> list[dict[str, str]]:
        if query == "Ethyl alcohol":
            return [
                {
                    "href": "https://www.tcichemicals.com/US/en/p/E0001",
                    "text": "Ethyl alcohol",
                    "search_url": "https://www.tcichemicals.com/US/en/search/?text=Ethyl+alcohol",
                }
            ]
        return []

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", side_effect=fake_search_tci_catalog),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_tci_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "product_title": "Ethyl alcohol",
                "product_code": "E0001",
                "cas_number": "64-17-5",
            },
        ),
    ):
        candidate = discover_supplier_candidate("tci", "ethanol", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "E0001"
    assert candidate["search_variant"] == "Ethyl alcohol"


def test_tci_adapter_skips_slow_web_fallbacks_when_browser_fetch_is_available() -> None:
    fallback = {"name": "ethanol", "cas_number": "64-17-5"}

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=True),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
    ):
        candidate = discover_supplier_candidate("tci", "ethanol", fallback)

    assert candidate is None


def test_sigma_adapter_rejects_nonreagent_generator_title() -> None:
    fallback = {"name": "diazomethane", "cas_number": "334-88-3"}

    with patch(
        "chemconsensus.tools.supplier_adapters.discover_sigma_candidate",
        return_value={
            "supplier": "sigma-aldrich",
            "product_url": "https://www.sigmaaldrich.com/US/en/product/aldrich/z411736",
            "product_code": "z411736",
            "product_title": "Aldrich diazomethane generator",
            "capture_confidence": 0.8,
        },
    ):
        candidate = discover_supplier_candidate("sigma", "diazomethane", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_nonreagent_generator_title() -> None:
    fallback = {"name": "diazomethane", "cas_number": "334-88-3"}
    fisher_results = [
        {
            "href": "https://www.fishersci.com/shop/products/diazomethane-generator/GEN123",
            "title": "Diazomethane Generator, Fisher Chemical",
            "body": "Generator apparatus",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=fisher_results),
        patch("chemconsensus.tools.supplier_adapters.enrich_fisher_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("fisher", "diazomethane", fallback)

    assert candidate is None


def test_sigma_adapter_rejects_specific_variant_when_query_is_generic_parent() -> None:
    fallback = {"name": "potassium trifluoroborate", "cas_number": None}

    with patch(
        "chemconsensus.tools.supplier_adapters.discover_sigma_candidate",
        return_value={
            "supplier": "sigma-aldrich",
            "product_url": "https://www.sigmaaldrich.com/KR/en/product/aldrich/718947",
            "product_code": "718947",
            "product_title": "Potassium(iodomethyl) trifluoroborate 888711-47-5",
            "cas_number": "888711-47-5",
            "capture_confidence": 0.7,
        },
    ):
        candidate = discover_supplier_candidate("sigma", "potassium trifluoroborate", fallback)

    assert candidate is None


def test_tci_adapter_prefers_fisher_partner_search_before_web_search() -> None:
    fallback = {"name": "dmap", "cas_number": "1122-58-3"}
    fisher_results = [
        {
            "href": "https://www.fishersci.com/shop/products/4-dimethylaminopyridine-tci-america-3/D145025G",
            "title": "4-Dimethylaminopyridine 99.0+%, TCI America™",
            "body": "CAS 1122-58-3 TCI America D145025G",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=fisher_results),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", side_effect=AssertionError("should not call tci browser search")),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "physical_form": "Powder"},
        ),
    ):
        candidate = discover_supplier_candidate("tci", "dmap", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "D145025G"


def test_tci_adapter_rejects_fisher_partner_false_positive_with_cas_mismatch() -> None:
    fallback = {"name": "ethanol", "cas_number": "64-17-5"}
    fisher_results = [
        {
            "href": "https://www.fishersci.com/shop/products/2-m-tolyl-ethanol-98-tci-america/M1376",
            "title": "2-(m-Tolyl)ethanol, 98.0+%, TCI America™",
            "body": "CAS 1875-89-4 TCI America M1376",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=fisher_results),
    ):
        candidate = discover_supplier_candidate("tci", "ethanol", fallback)

    assert candidate is None


def test_tci_adapter_rejects_fisher_partner_structural_variant_without_safe_descriptors() -> None:
    fallback = {"name": "1,2-dichloroethane", "cas_number": "107-06-2"}
    fisher_results = [
        {
            "href": "https://www.fishersci.com/shop/products/2-2-bis-4-chlorophenyl-1-1-dichloroethane-tci-america-2/B01321G",
            "title": "2,2-Bis(4-chlorophenyl)-1,1-dichloroethane 98.0+%, TCI America™",
            "body": "TCI America B01321G",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=fisher_results),
    ):
        candidate = discover_supplier_candidate("tci", "1,2-dichloroethane", fallback)

    assert candidate is None


def test_fisher_adapter_discovers_product_result() -> None:
    fallback = {"name": "toluene", "cas_number": "108-88-3"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/toluene-fisher-chemical/T324",
            "title": "Toluene, Fisher Chemical",
            "body": "CAS 108-88-3 Fisher Scientific T324",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["4 L"], "flash_point_c": 4.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "toluene", fallback)

    assert candidate is not None
    assert candidate["supplier"] == "fisher-scientific"
    assert candidate["product_code"] == "T324"
    assert candidate["product_url"].endswith("/T324")


def test_fisher_adapter_requires_page_level_details() -> None:
    fallback = {"name": "acetone", "cas_number": "67-64-1"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A18-1",
            "title": "Acetone, Fisher Chemical",
            "body": "CAS 67-64-1 Fisher Scientific A18-1",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.enrich_fisher_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("fisher", "acetone", fallback)

    assert candidate is None


def test_fisher_adapter_uses_direct_site_search_before_web_search() -> None:
    fallback = {"name": "acetone", "cas_number": "67-64-1"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A18-1",
            "title": "Acetone (Certified ACS), Fisher Chemical™",
            "body": "CAS 67-64-1 Fisher Scientific A18-1",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["1 L"], "flash_point_c": -20.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "acetone", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "A18-1"


def test_fisher_adapter_skips_web_fallback_when_site_search_misses() -> None:
    fallback = {"name": "acetaldehyde", "cas_number": "75-07-0"}

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
    ):
        candidate = discover_supplier_candidate("fisher", "acetaldehyde", fallback)

    assert candidate is None


def test_fisher_adapter_uses_common_aliases() -> None:
    fallback = {"name": "dichloromethane", "cas_number": "75-09-2"}

    def fake_fisher_search(query: str):
        if "methylene chloride" not in query.lower():
            return []
        return [
            {
                "href": "https://www.fishersci.com/shop/products/methylene-chloride-certified-acs-fisher-chemical-4/D37-4",
                "title": "Methylene Chloride (Certified ACS), Fisher Chemical™",
                "body": "CAS 75-09-2 Fisher Scientific D37-4",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", side_effect=fake_fisher_search),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["4 L"], "boiling_point_c": 40.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "dichloromethane", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "D37-4"
    assert candidate["search_variant"] == "methylene chloride"


def test_fisher_adapter_accepts_generic_thermo_scientific_result() -> None:
    fallback = {"name": "aniline", "cas_number": "62-53-3"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/aniline-99-8-pure-thermo-scientific/AC158191000",
            "title": "Aniline, 99.8%, pure",
            "body": "CAS 62-53-3 Thermo Scientific AC158191000",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["100 mL"], "boiling_point_c": 181.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "aniline", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AC158191000"


def test_fisher_adapter_accepts_metals_basis_descriptor_variant() -> None:
    fallback = {"name": "cesium carbonate", "cas_number": "534-17-8"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/cesium-carbonate-99-metals-basis-thermo-scientific/AA1288718",
            "title": "Cesium carbonate, 99% (metals basis)",
            "body": "Thermo Scientific AA1288718 CAS 534-17-8",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "package_sizes": ["50 g"],
                "density_g_ml": 4.072,
                "purity": "99% (metals basis)",
            },
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "cesium carbonate", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AA1288718"


def test_fisher_adapter_uses_m_cpba_alias() -> None:
    fallback = {"name": "m-cpba", "cas_number": "937-14-4"}

    def fake_fisher_search(query: str):
        if "3-chloroperoxybenzoic acid" not in query.lower():
            return []
        return [
            {
                "href": "https://www.fishersci.com/shop/products/3-chloroperoxybenzoic-acid-70-75-balance-3-chlorobenzoic-acid-water-thermo-scientific/AC255790250",
                "title": "3-Chloroperoxybenzoic Acid, 70-75%, balance 3-Chlorobenzoic Acid and water",
                "body": "CAS 937-14-4 Thermo Scientific AC255790250",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", side_effect=fake_fisher_search),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "flash_point_c": 50.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "m-cpba", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AC255790250"
    assert candidate["search_variant"] == "3-chloroperoxybenzoic acid"


def test_fisher_adapter_uses_diisopropylethylamine_alias() -> None:
    fallback = {"name": "diisopropylethylamine", "cas_number": "7087-68-5"}

    def fake_fisher_search(query: str):
        if "n,n-diisopropylethylamine" not in query.lower():
            return []
        return [
            {
                "href": "https://www.fishersci.com/shop/products/n-n-diisopropylethylamine-99-5-thermo-scientific/AC367840500",
                "title": "N,N-Diisopropylethylamine, 99.5+%",
                "body": "CAS 7087-68-5 Thermo Scientific AC367840500",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", side_effect=fake_fisher_search),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["500 mL"], "boiling_point_c": 127.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "diisopropylethylamine", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AC367840500"
    assert candidate["search_variant"] == "N,N-diisopropylethylamine"


def test_fisher_adapter_uses_phosphorus_pentachloride_alias_for_scoring() -> None:
    fallback = {"name": "phosphorus pentachloride", "cas_number": "10026-13-8"}

    def fake_fisher_search(query: str):
        if "phosphorus(v) chloride" not in query.lower():
            return []
        return [
            {
                "href": "https://www.fishersci.com/shop/products/phosphorus-v-chloride-98-thermo-scientific/AA1052357",
                "title": "Phosphorus(V) chloride, 98%, Thermo Scientific Chemicals",
                "body": "CAS 10026-13-8 Thermo Scientific AA1052357",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", side_effect=fake_fisher_search),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "flash_point_c": 70.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "phosphorus pentachloride", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AA1052357"
    assert candidate["search_variant"] == "phosphorus(V) chloride"


def test_fisher_adapter_accepts_valence_variant_title() -> None:
    fallback = {"name": "ruthenium chloride", "cas_number": None}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/ruthenium-iii-chloride-hydrate-35-40-ru-thermo-scientific/AC195480050",
            "title": "Ruthenium(III) chloride hydrate, 35 - 40% Ru",
            "body": "Thermo Scientific AC195480050",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["50 mg"], "boiling_point_c": 100.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "ruthenium chloride", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AC195480050"


def test_fisher_adapter_accepts_dimer_descriptor_variant() -> None:
    fallback = {"name": "rhodium acetate", "cas_number": None}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/rhodium-ii-acetate-dimer-98-thermo-scientific/AC198600010",
            "title": "Rhodium(II) acetate, dimer, 98+%",
            "body": "Thermo Scientific AC198600010",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["10 mg"], "physical_form": "Powder"},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "rhodium acetate", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "AC198600010"


def test_fisher_adapter_rejects_tci_hosted_result() -> None:
    fallback = {"name": "allyl bromide", "cas_number": "106-95-6"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/allyl-bromide-tci-america-2/B064325G",
            "title": "Allyl Bromide 98.0+%, TCI America",
            "body": "CAS 106-95-6 TCI America B064325G",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=AssertionError("should not call web search")),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "flash_point_c": 20.0},
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "allyl bromide", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_enriched_cas_mismatch_false_positive() -> None:
    fallback = {"name": "benzaldehyde", "cas_number": "100-52-7"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/benzaldehyde-dimethyl-acetal-98-thermo-scientific/AC209792500",
            "title": "Benzaldehyde dimethyl acetal, 98%",
            "body": "Thermo Scientific AC209792500",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "cas_number": "1125-88-8",
                "package_sizes": ["250 mL"],
                "flash_point_c": 69.0,
            },
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "benzaldehyde", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_false_positive_without_fallback_cas() -> None:
    fallback = {"name": "benzaldehyde", "cas_number": None}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/benzaldehyde-dimethyl-acetal-98-thermo-scientific/AC209792500",
            "title": "Benzaldehyde dimethyl acetal, 98%",
            "body": "Thermo Scientific AC209792500",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "cas_number": "1125-88-8",
                "package_sizes": ["250 mL"],
                "flash_point_c": 69.0,
            },
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "benzaldehyde", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_elemental_metal_false_positive() -> None:
    fallback = {"name": "sodium metal", "cas_number": "7440-23-5"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/sodium-carbonate-99-999-trace-metal-basis-thermo-scientific/AC436800250",
            "title": "Sodium carbonate, 99.999%, (trace metal basis)",
            "body": "Thermo Scientific AC436800250",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "cas_number": "497-19-8",
                "package_sizes": ["250 g"],
                "boiling_point_c": 1600.0,
            },
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "sodium metal", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_mercury_i_for_generic_mercury_chloride() -> None:
    fallback = {"name": "mercury chloride", "cas_number": None}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/mercury-i-chloride-acs-reagent-thermo-scientific/AC447591000",
            "title": "Mercury(I) chloride, ACS reagent",
            "body": "Thermo Scientific AC447591000 CAS 10112-91-1",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "product_title": "Mercury(I) chloride, ACS reagent",
                "cas_number": "10112-91-1",
                "package_sizes": ["100 g"],
                "boiling_point_c": 302.0,
            },
        ),
    ):
        candidate = discover_supplier_candidate("acros", "mercury chloride", fallback)

    assert candidate is None


def test_fisher_adapter_allows_hydrate_cas_variant_with_review() -> None:
    fallback = {"name": "ferric chloride", "cas_number": "7705-08-0"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/ferric-chloride-hexahydrate-lumps-certified-acs-fisher-chemical-2/I88500",
            "title": "Ferric Chloride Hexahydrate (Lumps/Certified ACS), Fisher Chemical™",
            "body": "Fisher Chemical I88500",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {
                **candidate,
                "cas_number": "10025-77-1",
                "package_sizes": ["500 g"],
                "boiling_point_c": 280.0,
            },
        ),
    ):
        candidate = discover_supplier_candidate("fisher", "ferric chloride", fallback)

    assert candidate is not None
    assert candidate["needs_review"] is True
    assert "supplier CAS differs from fallback record (10025-77-1 vs 7705-08-0)" in candidate["review_reasons"]


def test_acros_adapter_discovers_acroseal_result() -> None:
    fallback = {"name": "pyridine", "cas_number": "110-86-1"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/pyridine-99-5-extra-dry-acroseal-thermo-scientific/AC339420010",
            "title": "Pyridine, 99.5%, Extra Dry, AcroSeal™",
            "body": "CAS 110-86-1 Thermo Scientific code AC339420010",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["100 mL"], "flash_point_c": 20.0},
        ),
    ):
        candidate = discover_supplier_candidate("acros", "pyridine", fallback)

    assert candidate is not None
    assert candidate["supplier"] == "acros-organics"
    assert candidate["product_code"] == "AC339420010"


def test_acros_adapter_rejects_alfa_style_code() -> None:
    fallback = {"name": "ninhydrin", "cas_number": "485-47-2"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/ninhydrin-acs-reagent-3/AA4384614",
            "title": "Thermo Scientific Chemicals Ninhydrin, ACS reagent",
            "body": "CAS 485-47-2 code AA4384614",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "flash_point_c": 100.0},
        ),
    ):
        candidate = discover_supplier_candidate("acros", "ninhydrin", fallback)

    assert candidate is None


def test_alfa_adapter_discovers_thermo_scientific_aa_code_result() -> None:
    fallback = {"name": "ninhydrin", "cas_number": "485-47-2"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/ninhydrin-acs-reagent-3/AA4384614",
            "title": "Thermo Scientific Chemicals Ninhydrin, ACS reagent",
            "body": "CAS 485-47-2 code AA4384614",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch(
            "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
            side_effect=lambda candidate: {**candidate, "package_sizes": ["25 g"], "flash_point_c": 100.0},
        ),
    ):
        candidate = discover_supplier_candidate("alfa", "ninhydrin", fallback)

    assert candidate is not None
    assert candidate["supplier"] == "alfa-aesar"
    assert candidate["product_code"] == "AA4384614"


def test_alfa_adapter_rejects_suffix_match_false_positive() -> None:
    fallback = {"name": "benzene", "cas_number": "71-43-2"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/1-4-bis-2-methylstyryl-benzene-99-thermo-scientific/AAA1353406",
            "title": "1,4-Bis(2-methylstyryl)benzene, 99%, Thermo Scientific Chemicals",
            "body": "code AAA1353406",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.enrich_fisher_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("alfa", "benzene", fallback)

    assert candidate is None


def test_alfa_adapter_rejects_acros_style_code() -> None:
    fallback = {"name": "barium chloride", "cas_number": "10361-37-2"}
    results = [
        {
            "href": "https://www.fishersci.com/shop/products/barium-chloride-anhydrous-thermo-scientific/AC612281000",
            "title": "Barium chloride, anhydrous, Thermo Scientific Chemicals",
            "body": "CAS 10361-37-2 code AC612281000",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.enrich_fisher_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("alfa", "barium chloride", fallback)

    assert candidate is None


def test_fisher_adapter_rejects_browse_pages_without_product_code() -> None:
    fallback = {"name": "ethanol", "cas_number": "64-17-5"}
    results = [
        {
            "href": "https://www.fishersci.com/us/en/browse/80013631/ethanol?filter=brands_ss:Honeywell+Chemicals",
            "title": "Ethanol Products",
            "body": "Fisher Scientific browse page",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=results),
    ):
        candidate = discover_supplier_candidate("fisher", "ethanol", fallback)

    assert candidate is None


def test_tci_adapter_rejects_wrong_suffix_match_when_cas_disagrees() -> None:
    fallback = {"name": "ethanol", "cas_number": "64-17-5"}
    results = [
        {
            "href": "https://www.tcichemicals.com/TW/en/p/M1376",
            "title": "2-(m-Tolyl)ethanol| 1875-89-4 |TokyoChemicalIndustryCo., Ltd.",
            "body": "TCI product M1376",
        }
    ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", return_value=results),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "ethanol", fallback)

    assert candidate is None


def test_tci_adapter_uses_common_aliases() -> None:
    fallback = {"name": "1-hydroxybenzotriazole", "cas_number": "2592-95-2"}

    def fake_search(query: str, max_results: int = 8, timeout: float | None = None, backend: str = "auto") -> list[dict[str, str]]:
        if "HOBt" not in query:
            return []
        return [
            {
                "href": "https://www.tcichemicals.com/JP/en/p/H0420",
                "title": "1-Hydroxybenzotriazole Monohydrate | TCI | 2592-95-2",
                "body": "Tokyo Chemical Industry product H0420",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=fake_search),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "1-hydroxybenzotriazole", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "H0420"
    assert candidate["cas_number"] == "2592-95-2"


def test_tci_adapter_uses_dmap_alias() -> None:
    fallback = {"name": "dmap", "cas_number": "1122-58-3"}

    def fake_search(query: str, max_results: int = 8, timeout: float | None = None, backend: str = "auto") -> list[dict[str, str]]:
        if "4-dimethylaminopyridine" not in query:
            return []
        return [
            {
                "href": "https://www.tcichemicals.com/JP/en/p/D1599",
                "title": "4-Dimethylaminopyridine | TCI | 1122-58-3",
                "body": "Tokyo Chemical Industry product D1599",
            }
        ]

    with (
        patch("chemconsensus.tools.supplier_adapters._SEARCH_CACHE_DATA", {}),
        patch("chemconsensus.tools.supplier_adapters._persist_cache"),
        patch("chemconsensus.tools.supplier_adapters.browser_fetch_available", return_value=False),
        patch("chemconsensus.tools.supplier_adapters.search_fisher_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_tci_catalog", return_value=[]),
        patch("chemconsensus.tools.supplier_adapters.search_web", side_effect=fake_search),
        patch("chemconsensus.tools.supplier_adapters.enrich_tci_candidate", side_effect=lambda candidate: candidate),
    ):
        candidate = discover_supplier_candidate("tci", "dmap", fallback)

    assert candidate is not None
    assert candidate["product_code"] == "D1599"
    assert candidate["cas_number"] == "1122-58-3"


def test_build_search_supplier_record_preserves_fallback_safety_fields() -> None:
    fallback = {
        "name": "acetone",
        "supplier": "pubchem",
        "cas_number": "67-64-1",
        "ghs_hazard_codes": ["H225", "H319"],
        "signal_word": "Danger",
    }
    candidate = {
        "supplier": "tci",
        "product_code": "A0097",
        "product_title": "Acetone",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
        "capture_confidence": 0.82,
        "evidence_text": "tci match",
        "evidence_url": "https://www.tcichemicals.com/US/en/p/A0097",
        "search_query": "acetone TCI",
        "search_variant": "acetone",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["supplier"] == "tci"
    assert merged["product_code"] == "A0097"
    assert merged["ghs_hazard_codes"] == ["H225", "H319"]
    assert merged["source_capture_method"] == "tci-search-discovery + pubchem-fallback"
    assert merged["needs_review"] is False


def test_build_search_supplier_record_keeps_page_level_fields() -> None:
    fallback = {
        "name": "1,2-dichloroethane",
        "supplier": "pubchem",
        "cas_number": "107-06-2",
    }
    candidate = {
        "supplier": "tci",
        "product_code": "D0310",
        "product_title": "1,2-Dichloroethane [for Spectrophotometry]",
        "product_url": "https://www.tcichemicals.com/JP/en/p/D0310",
        "package_sizes": ["250mL"],
        "offers": [{"package_size": "250mL", "price": "4600", "currency": "JPY"}],
        "unit_price": "4600",
        "currency": "JPY",
        "ghs_hazard_codes": ["H331", "H302", "H225"],
        "signal_word": "Danger",
        "flash_point_c": 17.0,
        "boiling_point_c": 82.0,
        "density_g_ml": 1.26,
        "storage_temp": "Room Temperature (Recommended in a cool and dark place, <15°C)",
        "capture_confidence": 0.88,
        "evidence_text": "tci page extracted",
        "evidence_url": "https://www.tcichemicals.com/JP/en/p/D0310",
        "search_query": "1,2-dichloroethane TCI",
        "search_variant": "1,2-dichloroethane",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["package_sizes"] == ["250mL"]
    assert merged["offers"][0]["currency"] == "JPY"
    assert merged["flash_point_c"] == 17.0
    assert merged["boiling_point_c"] == 82.0
    assert merged["density_g_ml"] == 1.26
    assert merged["source_capture_method"] == "tci-page-extraction + pubchem-fallback"


def test_build_search_supplier_record_preserves_extended_tci_metadata() -> None:
    fallback = {
        "name": "dmap",
        "supplier": "pubchem",
        "cas_number": "1122-58-3",
    }
    candidate = {
        "supplier": "tci",
        "product_code": "D1450",
        "product_title": "4-Dimethylaminopyridine",
        "product_url": "https://www.tcichemicals.com/US/en/p/D1450",
        "synonyms": ["4-(Dimethylamino)pyridine"],
        "molecular_formula": "C7H10N2",
        "molecular_weight": 122.17,
        "reaxys_registry_number": "605332",
        "pubchem_substance_id": "87574652",
        "mdl_number": "MFCD00006371",
        "product_documents": {
            "sds": "/US/en/msds/D1450",
            "specifications": "/US/en/specification/D1450",
        },
        "product_categories": ["Synthetic Reagents", "Coupling Reagents (Other)"],
        "physical_form": "Solid",
        "storage_temp": "Room Temperature (Recommended in a cool and dark place, <15°C)",
        "condition_to_avoid": "Light Sensitive",
        "transport_un_number": "UN2811",
        "transport_hazard_class": "6.1",
        "transport_packing_group": "I",
        "hs_number": "2933.39.9200",
        "capture_confidence": 0.91,
        "evidence_text": "tci browser page extracted",
        "evidence_url": "https://www.tcichemicals.com/US/en/p/D1450",
        "search_query": "tci-browser-search:4-dimethylaminopyridine",
        "search_variant": "4-dimethylaminopyridine",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["synonyms"] == ["4-(Dimethylamino)pyridine"]
    assert merged["molecular_formula"] == "C7H10N2"
    assert merged["molecular_weight"] == 122.17
    assert merged["reaxys_registry_number"] == "605332"
    assert merged["pubchem_substance_id"] == "87574652"
    assert merged["mdl_number"] == "MFCD00006371"
    assert merged["product_documents"]["sds"] == "/US/en/msds/D1450"
    assert merged["product_categories"] == ["Synthetic Reagents", "Coupling Reagents (Other)"]
    assert merged["condition_to_avoid"] == "Light Sensitive"
    assert merged["transport_un_number"] == "UN2811"
    assert merged["transport_hazard_class"] == "6.1"
    assert merged["transport_packing_group"] == "I"
    assert merged["hs_number"] == "2933.39.9200"


def test_refresh_supplier_candidate_from_existing_record_uses_existing_product_url() -> None:
    record = {
        "supplier": "fisher-scientific",
        "product_url": "https://www.fishersci.com/shop/products/phosphoric-acid-85-aq-soln-thermo-scientific/AAA18067AP",
        "product_code": "AAA18067AP",
        "product_title": "Phosphoric Acid, 85%",
    }

    with patch(
        "chemconsensus.tools.supplier_adapters.enrich_fisher_candidate",
        side_effect=lambda candidate: {
            **candidate,
            "storage_temp": "Ambient temperatures",
            "transport_hazard_class": "8",
            "transport_packing_group": "III",
        },
    ):
        refreshed = refresh_supplier_candidate_from_existing_record("fisher", record)

    assert refreshed is not None
    assert refreshed["storage_temp"] == "Ambient temperatures"
    assert refreshed["transport_hazard_class"] == "8"


def test_build_search_supplier_record_flags_solution_products_for_review() -> None:
    fallback = {
        "name": "copper sulfate",
        "supplier": "pubchem",
        "cas_number": "7758-99-8",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "SC92031",
        "product_title": "Copper Sulfate Solution (For AOAC Method 948.10), Fisher Chemical™",
        "product_url": "https://www.fishersci.com/shop/products/copper-sulfate-solution-for-aoac-method-948-10-fisher-chemical/SC92031",
        "package_sizes": ["1 L"],
        "capture_confidence": 0.91,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/copper-sulfate-solution-for-aoac-method-948-10-fisher-chemical/SC92031",
        "search_query": "copper sulfate Fisher Scientific",
        "search_variant": "copper sulfate",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a prepared solution" in merged["review_reasons"]
    assert "product title indicates a method-specific formulation" in merged["review_reasons"]


def test_build_search_supplier_record_flags_concentration_specific_formulation() -> None:
    fallback = {
        "name": "hydrofluoric acid",
        "supplier": "pubchem",
        "cas_number": "7664-39-3",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA38746AP",
        "product_title": "Hydrofluoric acid, Environmental Grade Plus, 47-51%, Thermo Scientific Chemicals",
        "product_url": "https://www.fishersci.com/shop/products/hydrofluoric-acid-environmental-grade-plus-47-51-thermo-scientific/AA38746AP",
        "purity": "51%",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/hydrofluoric-acid-environmental-grade-plus-47-51-thermo-scientific/AA38746AP",
        "search_query": "hydrofluoric acid Alfa Aesar",
        "search_variant": "hydrofluoric acid",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "listed concentration is a concentration-specific formulation (47%)" in merged["review_reasons"]


def test_build_search_supplier_record_flags_high_strength_solution_formulation() -> None:
    fallback = {
        "name": "sulfuric acid",
        "supplier": "pubchem",
        "cas_number": "7664-93-9",
    }
    candidate = {
        "supplier": "acros-organics",
        "product_code": "AC424525000",
        "product_title": "Sulfuric acid, ACS reagent, 95% solution in water",
        "product_url": "https://www.fishersci.com/shop/products/sulfuric-acid-analysis-acs-95-solution-water-thermo-scientific/AC424525000",
        "purity": "98.0%",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.84,
        "evidence_text": "acros page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/sulfuric-acid-analysis-acs-95-solution-water-thermo-scientific/AC424525000",
        "search_query": "sulfuric acid Acros",
        "search_variant": "sulfuric acid",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert merged["purity"] == "95%"
    assert "product title indicates a prepared solution" in merged["review_reasons"]
    assert "listed concentration is a concentration-specific formulation (95%)" in merged["review_reasons"]


def test_build_search_supplier_record_flags_buffer_solution_formulation() -> None:
    fallback = {
        "name": "sodium bicarbonate",
        "supplier": "pubchem",
        "cas_number": "144-55-8",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AAJ60408AP",
        "product_title": "Sodium bicarbonate, 1M buffer soln., pH 8.5",
        "product_url": "https://www.fishersci.com/shop/products/sodium-bicarbonate-1m-buffer-soln-ph-8-5-thermo-scientific/AAJ60408AP",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/sodium-bicarbonate-1m-buffer-soln-ph-8-5-thermo-scientific/AAJ60408AP",
        "search_query": "sodium bicarbonate Alfa Aesar",
        "search_variant": "sodium bicarbonate",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a prepared solution" in merged["review_reasons"]
    assert "product title indicates a buffer formulation" in merged["review_reasons"]


def test_build_search_supplier_record_flags_molar_formulation() -> None:
    fallback = {
        "name": "lead nitrate",
        "supplier": "pubchem",
        "cas_number": "10099-74-8",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_title": "Lead Nitrate, 0.100 M (M/10), Ricca Chemical",
        "product_url": "https://www.fishersci.com/shop/products/lead-nitrate-0-100-molar-ricca-chemical/430832",
        "product_code": "430832",
        "capture_confidence": 0.9,
        "evidence_text": "lead nitrate match",
        "evidence_url": "https://www.fishersci.com/shop/products/lead-nitrate-0-100-molar-ricca-chemical/430832",
        "search_query": "lead nitrate Fisher",
        "search_variant": "lead nitrate",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a molar formulation" in merged["review_reasons"]


def test_build_search_supplier_record_flags_ranged_molar_formulation() -> None:
    fallback = {
        "name": "samarium diiodide",
        "supplier": "pubchem",
        "cas_number": "32248-43-4",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "AA22360AP",
        "product_title": "Samarium(II) iodide, 0.07 - 0.12M in THF, stab.",
        "product_url": "https://www.fishersci.com/shop/products/samarium-ii-iodide-0-07-0-12m-thf-stab-thermo-scientific/AA22360AP",
        "capture_confidence": 0.84,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/samarium-ii-iodide-0-07-0-12m-thf-stab-thermo-scientific/AA22360AP",
        "search_query": "samarium diiodide Fisher",
        "search_variant": "samarium diiodide",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a molar formulation" in merged["review_reasons"]
    assert "listed concentration is dilute (0.07%)" not in merged["review_reasons"]


def test_build_search_supplier_record_drops_dilute_formulation_percent_from_purity() -> None:
    fallback = {
        "name": "acetaldehyde",
        "supplier": "pubchem",
        "cas_number": "75-07-0",
    }
    candidate = {
        "supplier": "tci",
        "product_code": "A1640",
        "product_title": "Acetaldehyde (ca . 2% in N,N-Dimethylformamide) [for Detection of Primary and Secondary Amines]",
        "product_url": "https://www.tcichemicals.com/US/en/p/A1640",
        "purity": "2%",
        "capture_confidence": 0.88,
        "evidence_text": "tci page extracted",
        "evidence_url": "https://www.tcichemicals.com/US/en/p/A1640",
        "search_query": "tci-browser-search:acetaldehyde",
        "search_variant": "acetaldehyde",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged.get("purity") is None
    assert merged["needs_review"] is True
    assert "listed concentration is dilute (2%)" in merged["review_reasons"]


def test_build_search_supplier_record_flags_solvent_borne_formulation() -> None:
    fallback = {
        "name": "bromine",
        "supplier": "pubchem",
        "cas_number": "7726-95-6",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_title": "Bromine Water (Saturated at 20°C/Reagent), Fisher Chemical",
        "product_url": "https://www.fishersci.com/shop/products/bromine-water-saturated-20c-reagent-fisher-chemical/SB84I500",
        "product_code": "SB84I500",
        "capture_confidence": 0.9,
        "evidence_text": "bromine water match",
        "evidence_url": "https://www.fishersci.com/shop/products/bromine-water-saturated-20c-reagent-fisher-chemical/SB84I500",
        "search_query": "bromine Fisher",
        "search_variant": "bromine",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a solvent-borne formulation" in merged["review_reasons"]


def test_build_search_supplier_record_flags_dispersion_formulation() -> None:
    fallback = {
        "name": "sodium hydride",
        "supplier": "pubchem",
        "cas_number": "7646-69-7",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA1343118",
        "product_title": "Sodium hydride, 57-63% oil dispersion",
        "product_url": "https://www.fishersci.com/shop/products/sodium-hydride-57-63-oil-dispersion-thermo-scientific/AA1343118",
        "purity": "57-63%",
        "package_sizes": ["100 g"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/sodium-hydride-57-63-oil-dispersion-thermo-scientific/AA1343118",
        "search_query": "sodium hydride Alfa Aesar",
        "search_variant": "sodium hydride",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a prepared dispersion" in merged["review_reasons"]
    assert "listed concentration is a concentration-specific formulation (57%)" in merged["review_reasons"]


def test_build_search_supplier_record_does_not_flag_palladium_content_as_solution_strength() -> None:
    fallback = {
        "name": "palladium acetate",
        "supplier": "pubchem",
        "cas_number": "3375-31-3",
    }
    candidate = {
        "supplier": "acros-organics",
        "product_code": "AC195180010",
        "product_title": "Palladium(II) acetate, 47.5% Pd",
        "product_url": "https://www.fishersci.com/shop/products/palladium-ii-acetate-47-5-pd-thermo-scientific/AC195180010",
        "purity": "47.5%",
        "package_sizes": ["1 g"],
        "capture_confidence": 0.84,
        "evidence_text": "acros page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/palladium-ii-acetate-47-5-pd-thermo-scientific/AC195180010",
        "search_query": "palladium acetate Acros",
        "search_variant": "palladium acetate",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is False
    assert merged["active_metal"] == "palladium"
    assert merged["metal_content_percent"] == "47.5%"
    assert merged["purity_basis"] == "metal content"


def test_build_search_supplier_record_does_not_flag_platinum_content_as_solution_strength() -> None:
    fallback = {
        "name": "platinum oxide",
        "supplier": "pubchem",
        "cas_number": "1314-15-4",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "AC195320050",
        "product_title": "Platinum(IV) oxide, 83% Pt",
        "product_url": "https://www.fishersci.com/shop/products/platinum-iv-oxide-83-pt-thermo-scientific/AC195320050",
        "purity": "83% (Pt)",
        "package_sizes": ["5 g"],
        "capture_confidence": 0.84,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/platinum-iv-oxide-83-pt-thermo-scientific/AC195320050",
        "search_query": "platinum oxide Fisher",
        "search_variant": "platinum oxide",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is False
    assert merged["active_metal"] == "platinum"
    assert merged["metal_content_percent"] == "83%"
    assert merged["purity_basis"] == "metal content"


def test_build_search_supplier_record_does_not_flag_supported_catalyst_loading_as_dilution() -> None:
    fallback = {
        "name": "palladium on carbon",
        "supplier": "pubchem",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AAA1201209",
        "product_title": "Palladium, 10% on carbon, Type 487, dry",
        "product_url": "https://www.fishersci.com/shop/products/palladium-10-carbon-type-487-dry-thermo-scientific/AAA1201209",
        "purity": "10%",
        "package_sizes": ["1 g"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/palladium-10-carbon-type-487-dry-thermo-scientific/AAA1201209",
        "search_query": "palladium on carbon Alfa Aesar",
        "search_variant": "palladium on carbon",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is False
    assert merged["active_metal"] == "palladium"
    assert merged["metal_content_percent"] == "10%"
    assert merged["support_material"] == "carbon"
    assert merged["supported_catalyst"] is True
    assert merged["purity_basis"] == "supported catalyst loading"


def test_build_search_supplier_record_flags_denatured_formulation() -> None:
    fallback = {
        "name": "ethanol",
        "supplier": "pubchem",
        "cas_number": "64-17-5",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA33361K2",
        "product_title": "Ethanol, Alcohol Reagent, anhydrous, denatured, ACS, 94-96%",
        "product_url": "https://www.fishersci.com/shop/products/ethanol-alcohol-reagent-anhydrous-denatured-acs-94-96-thermo-scientific/AA33361K2",
        "purity": "94-96%",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/ethanol-alcohol-reagent-anhydrous-denatured-acs-94-96-thermo-scientific/AA33361K2",
        "search_query": "ethanol Alfa Aesar",
        "search_variant": "ethanol",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates a denatured formulation" in merged["review_reasons"]


def test_build_search_supplier_record_flags_isotopic_formulation() -> None:
    fallback = {
        "name": "nitromethane",
        "supplier": "pubchem",
        "cas_number": "75-52-5",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA4233806",
        "product_title": "Nitromethane-d{3}, 99%(Isotopic), Thermo Scientific Chemicals",
        "product_url": "https://www.fishersci.com/shop/products/nitromethane-d-3-99-isotopic-thermo-scientific/AA4233806",
        "purity": "99%",
        "package_sizes": ["5 g"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/nitromethane-d-3-99-isotopic-thermo-scientific/AA4233806",
        "search_query": "nitromethane Alfa Aesar",
        "search_variant": "nitromethane",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "product title indicates an isotopically labeled formulation" in merged["review_reasons"]


def test_build_search_supplier_record_boosts_fisher_page_extraction_confidence() -> None:
    fallback = {
        "name": "acetone",
        "supplier": "pubchem",
        "cas_number": "67-64-1",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "A18-4",
        "product_title": "Acetone (Certified ACS), Fisher Chemical™",
        "product_url": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A184",
        "package_sizes": ["4 L"],
        "flash_point_c": -20.0,
        "capture_confidence": 0.5,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A184",
        "search_query": "acetone Fisher Scientific",
        "search_variant": "acetone",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["capture_confidence"] == 0.82
    assert merged["needs_review"] is False
    assert "review_reasons" not in merged


def test_apply_supplier_quality_review_clears_stale_review_flag_for_page_extraction() -> None:
    from chemconsensus.tools.supplier_adapters import apply_supplier_quality_review

    revised = apply_supplier_quality_review(
        {
            "name": "acetone",
            "supplier": "fisher-scientific",
            "product_title": "Acetone (Certified ACS), Fisher Chemical™",
            "source_capture_method": "fisher-scientific-page-extraction + pubchem-fallback",
            "capture_confidence": 0.5,
            "needs_review": True,
        }
    )

    assert revised["capture_confidence"] == 0.82
    assert revised["needs_review"] is False


def test_build_search_supplier_record_keeps_fisher_physchem_fields() -> None:
    fallback = {
        "name": "acetone",
        "supplier": "pubchem",
        "cas_number": "67-64-1",
        "ghs_hazard_codes": ["H225", "H319"],
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "A18-1",
        "product_title": "Acetone (Certified ACS), Fisher Chemical™",
        "product_url": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A181",
        "package_sizes": ["1 L", "4 L"],
        "offers": [{"package_size": "1 L", "packaging": "HDPE Bottle", "product_code": "A18-1"}],
        "purity": "≥99.5%",
        "grade": "ACS",
        "physical_form": "Liquid",
        "signal_word": "Danger",
        "flash_point_c": -20.0,
        "boiling_point_c": 56.0,
        "density_g_ml": 0.79,
        "handling_notes": ["Emergency Overview Flammable liquid and vapor."],
        "capture_confidence": 0.86,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/acetone-certified-acs-fisher-chemical-12/A181",
        "search_query": "acetone Fisher Scientific",
        "search_variant": "acetone",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["physical_form"] == "Liquid"
    assert merged["handling_notes"][0].startswith("Emergency Overview")
    assert merged["boiling_point_c"] == 56.0
    assert merged["density_g_ml"] == 0.79
    assert merged["source_capture_method"] == "fisher-scientific-page-extraction + pubchem-fallback"


def test_build_search_supplier_record_prefers_min_qualifier_from_title() -> None:
    fallback = {
        "name": "diethyl ether",
        "supplier": "pubchem",
        "cas_number": "60-29-7",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA1676762",
        "product_title": "Diethyl ether, anhydrous, ACS, 99% min, stab. with BHT",
        "product_url": "https://www.fishersci.com/shop/products/diethyl-ether-anhydrous-acs-99-min-stab-bht-thermo-scientific/AA1676762",
        "purity": "≤99%",
        "grade": "ACS",
        "package_sizes": ["500 g"],
        "capture_confidence": 0.82,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/diethyl-ether-anhydrous-acs-99-min-stab-bht-thermo-scientific/AA1676762",
        "search_query": "diethyl ether Alfa Aesar",
        "search_variant": "diethyl ether",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["purity"] == "≥99%"


def test_build_search_supplier_record_preserves_range_purity() -> None:
    fallback = {
        "name": "oxalic acid",
        "supplier": "pubchem",
        "cas_number": "6153-56-6",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA33262A1",
        "product_title": "Oxalic acid dihydrate, ACS, 99.5-102.5%",
        "product_url": "https://www.fishersci.com/shop/products/oxalic-acid-dihydrate-acs-99-5-102-5-thermo-scientific/AA33262A1",
        "purity": "102.5%",
        "grade": "ACS",
        "package_sizes": ["100 g"],
        "capture_confidence": 0.82,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/oxalic-acid-dihydrate-acs-99-5-102-5-thermo-scientific/AA33262A1",
        "search_query": "oxalic acid Alfa Aesar",
        "search_variant": "oxalic acid",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["purity"] == "99.5-102.5%"


def test_build_search_supplier_record_prefers_title_concentration_for_aqueous_solutions() -> None:
    fallback = {
        "name": "phosphoric acid",
        "supplier": "pubchem",
        "cas_number": "7664-38-2",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AAA18067AP",
        "product_title": "Phosphoric acid, 85% aq. soln.",
        "product_url": "https://www.fishersci.com/shop/products/phosphoric-acid-85-aq-soln-thermo-scientific/AAA18067AP",
        "purity": "98%",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.82,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/phosphoric-acid-85-aq-soln-thermo-scientific/AAA18067AP",
        "search_query": "phosphoric acid Alfa Aesar",
        "search_variant": "phosphoric acid",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["purity"] == "85%"


def test_build_search_supplier_record_falls_back_when_candidate_density_is_implausible() -> None:
    fallback = {
        "name": "zinc chloride",
        "supplier": "pubchem",
        "cas_number": "7646-85-7",
        "density_g_ml": 2.9,
    }
    candidate = {
        "supplier": "acros-organics",
        "product_code": "AC196840025",
        "product_title": "Zinc chloride, 98%, extra pure",
        "product_url": "https://www.fishersci.com/shop/products/zinc-chloride-98-extra-pure-thermo-scientific/AC196840025",
        "purity": "≥98%",
        "density_g_ml": 98.0,
        "capture_confidence": 0.82,
        "evidence_text": "acros page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/zinc-chloride-98-extra-pure-thermo-scientific/AC196840025",
        "search_query": "zinc chloride Acros",
        "search_variant": "zinc chloride",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["density_g_ml"] == 2.9


def test_build_search_supplier_record_uses_peer_density_when_fallback_missing() -> None:
    fallback = {
        "name": "ethanol",
        "supplier": "pubchem",
        "cas_number": "64-17-5",
    }
    candidate = {
        "supplier": "acros-organics",
        "product_code": "AC615110010",
        "product_title": "Ethanol, 190 proof, 95%, Reagent ACS, Spectrophotometric Grade",
        "product_url": "https://www.fishersci.com/shop/products/ethanol-190-proof-95-reagent-acs-spectrophotometric-grade-thermo-scientific/AC615110010",
        "purity": "≥95.0%",
        "density_g_ml": 1.59,
        "capture_confidence": 0.82,
        "evidence_text": "acros page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/ethanol-190-proof-95-reagent-acs-spectrophotometric-grade-thermo-scientific/AC615110010",
        "search_query": "ethanol Acros",
        "search_variant": "ethanol",
    }

    with patch("chemconsensus.tools.supplier_adapters._collect_reference_densities", return_value=[0.789]):
        merged = build_search_supplier_record(fallback, candidate)

    assert merged["density_g_ml"] == 0.789


def test_build_search_supplier_record_ignores_stabilizer_percent_when_flagging_solution_strength() -> None:
    fallback = {
        "name": "formaldehyde",
        "supplier": "pubchem",
        "cas_number": "50-00-0",
    }
    candidate = {
        "supplier": "alfa-aesar",
        "product_code": "AA33314AP",
        "product_title": "Formaldehyde, 37% in aq. soln., ACS, 36.5-38.0%, stab. with 10-15% methanol",
        "product_url": "https://www.fishersci.com/shop/products/formaldehyde-37-aq-soln-acs-36-5-38-0-stab-10-15-methanol/AA33314AP",
        "purity": "37%",
        "package_sizes": ["500 mL"],
        "capture_confidence": 0.84,
        "evidence_text": "alfa page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/formaldehyde-37-aq-soln-acs-36-5-38-0-stab-10-15-methanol/AA33314AP",
        "search_query": "formaldehyde Alfa Aesar",
        "search_variant": "formaldehyde",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["needs_review"] is True
    assert "listed concentration is dilute (10%)" not in merged["review_reasons"]
    assert "listed concentration is a concentration-specific formulation (37%)" in merged["review_reasons"]


def test_build_search_supplier_record_prefers_title_percent_formulation_over_fallback_purity() -> None:
    fallback = {
        "name": "n-butanol",
        "supplier": "pubchem",
        "cas_number": "71-36-3",
        "purity": "≥99%",
    }
    candidate = {
        "supplier": "fisher-scientific",
        "product_code": "SB9575-4",
        "product_title": "n-Butanol, 7.5% v/v, Fisher Chemical™",
        "product_url": "https://www.fishersci.com/shop/products/n-butanol-7-5-v-v-fisher-chemical/SB9575-4",
        "capture_confidence": 0.82,
        "evidence_text": "fisher page extracted",
        "evidence_url": "https://www.fishersci.com/shop/products/n-butanol-7-5-v-v-fisher-chemical/SB9575-4",
        "search_query": "n-butanol Fisher",
        "search_variant": "n-butanol",
    }

    merged = build_search_supplier_record(fallback, candidate)

    assert merged["purity"] == "7.5%"
    assert merged["needs_review"] is True
    assert "listed concentration is dilute (7.5%)" in merged["review_reasons"]


def test_get_supplier_adapter_accepts_aliases() -> None:
    assert get_supplier_adapter("sigma").supplier == "sigma-aldrich"
    assert get_supplier_adapter("fisher").supplier == "fisher-scientific"


def test_enrich_supplier_catalog_script_writes_records(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "cas_number": "67-64-1", "ghs_hazard_codes": ["H225"]}),
        encoding="utf-8",
    )
    output_dir = tmp_path / "supplier_sds_tci"

    pipeline_result = {
        "pipeline_status": "parsed_complete",
        "normalized_record": {
            "name": "acetone",
            "supplier": "tci",
            "product_code": "A0097",
            "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
        },
        "completeness": {
            "status": "complete",
            "score": 1.0,
            "sections": {"identity": True},
            "missing_sections": [],
        },
        "fetch": {
            "source": "snapshot",
            "html_path": str(tmp_path / "snapshots" / "tci" / "A0097.html"),
            "meta_path": str(tmp_path / "snapshots" / "tci" / "A0097.json"),
        },
        "discovery": {"status": "registry_hit"},
        "registry_entry": {
            "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
            "html_path": str(tmp_path / "snapshots" / "tci" / "A0097.html"),
            "updated_at": "2026-03-30T12:00:00Z",
        },
    }

    with (
        patch.object(
            sys,
            "argv",
            [
                "enrich_supplier_catalog.py",
                "--supplier",
                "tci",
                "--input-dir",
                str(input_dir),
                "--output-dir",
                str(output_dir),
            ],
        ),
        patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", return_value=pipeline_result),
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["supplier"] == "tci"
    assert payload["product_code"] == "A0097"
    assert payload["crawl_pipeline_status"] == "parsed_complete"
    assert payload["crawl_registry_replayable"] is True


def test_enrich_supplier_catalog_script_honors_names_file_order(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    for name in ("acetone", "ethanol"):
        (input_dir / f"{name}.json").write_text(
            json.dumps({"name": name, "cas_number": "dummy"}),
            encoding="utf-8",
        )
    names_file = tmp_path / "priority.txt"
    names_file.write_text("ethanol\nmissing\n", encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_tci"

    def fake_pipeline(supplier: str, reagent_name: str, **_: object) -> dict[str, object]:
        return {
            "pipeline_status": "parsed_complete",
            "normalized_record": {
                "name": reagent_name,
                "supplier": "tci",
                "product_code": "E0001",
                "product_title": "Ethanol",
                "product_url": "https://www.tcichemicals.com/US/en/p/E0001",
            },
            "completeness": {"status": "complete", "score": 1.0, "sections": {}, "missing_sections": []},
            "fetch": {"source": "live"},
            "discovery": {"status": "hit"},
            "registry_entry": {},
        }

    with patch.object(
        sys,
        "argv",
        [
            "enrich_supplier_catalog.py",
            "--supplier",
            "tci",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--names-file",
            str(names_file),
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", side_effect=fake_pipeline):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    assert (output_dir / "ethanol.json").exists()
    assert not (output_dir / "acetone.json").exists()


def test_backfill_pubchem_name_hints_script_updates_missing_fields(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "ethanol.json").write_text(
        json.dumps({"name": "ethanol", "cas_number": "64-17-5", "supplier": "pubchem"}),
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    class _Compound:
        synonyms = ["Ethyl alcohol", "absolute alcohol", "64-17-5", "C2H6O"]
        iupac_name = "ethanol"

    with patch.object(
        sys,
        "argv",
        [
            "backfill_pubchem_name_hints.py",
            "--output-dir",
            str(input_dir),
            "--report",
            str(report_path),
        ],
    ), patch("chemconsensus.tools.pubchem.get_compound_by_name", return_value=_Compound()):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "backfill_pubchem_name_hints.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((input_dir / "ethanol.json").read_text(encoding="utf-8"))
    assert payload["iupac_name"] == "ethanol"
    assert payload["synonyms"] == ["Ethyl alcohol", "absolute alcohol"]
    assert payload["name_hints"] == ["Ethyl alcohol", "absolute alcohol"]
    assert payload["name_hint_source"] == "pubchem"
    assert payload["name_hint_status"] == "variant_ready"
    assert payload["name_hint_updated_at"].endswith("Z")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["updated"] == 1
    assert report["hint_ready"] == 1


def test_backfill_pubchem_name_hints_script_derives_name_hints_from_existing_record_fields(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "ethanol.json").write_text(
        json.dumps(
            {
                "name": "ethanol",
                "cas_number": "64-17-5",
                "supplier": "pubchem",
                "synonyms": ["Ethyl alcohol", "absolute alcohol"],
                "iupac_name": "ethanol",
            }
        ),
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    with patch.object(
        sys,
        "argv",
        [
            "backfill_pubchem_name_hints.py",
            "--output-dir",
            str(input_dir),
            "--report",
            str(report_path),
        ],
    ), patch("chemconsensus.tools.pubchem.get_compound_by_name") as mocked_lookup:
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "backfill_pubchem_name_hints.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    mocked_lookup.assert_not_called()
    payload = json.loads((input_dir / "ethanol.json").read_text(encoding="utf-8"))
    assert payload["name_hints"] == ["Ethyl alcohol", "absolute alcohol"]
    assert payload["name_hint_source"] == "record_fields"
    assert payload["name_hint_status"] == "variant_ready"
    assert payload["name_hint_updated_at"].endswith("Z")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["updated"] == 1
    assert report["hint_ready"] == 1


def test_backfill_pubchem_name_hints_script_marks_canonical_only_records(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "mercury_chloride.json").write_text(
        json.dumps({"name": "mercury chloride", "supplier": "pubchem"}),
        encoding="utf-8",
    )

    class _Compound:
        synonyms: list[str] = []
        iupac_name = "mercury chloride"

    with patch.object(
        sys,
        "argv",
        [
            "backfill_pubchem_name_hints.py",
            "--output-dir",
            str(input_dir),
        ],
    ), patch("chemconsensus.tools.pubchem.get_compound_by_name", return_value=_Compound()):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "backfill_pubchem_name_hints.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((input_dir / "mercury_chloride.json").read_text(encoding="utf-8"))
    assert payload["iupac_name"] == "mercury chloride"
    assert payload["name_hints"] == []
    assert payload["name_hint_source"] == "pubchem"
    assert payload["name_hint_status"] == "canonical_only"
    assert payload["name_hint_updated_at"].endswith("Z")


def test_enrich_supplier_catalog_script_auto_batch_prioritizes_high_value_missing_records(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    for name in ("acetone", "hexane", "sodium_borohydride"):
        (input_dir / f"{name}.json").write_text(
            json.dumps({"name": name, "cas_number": "dummy"}),
            encoding="utf-8",
        )
    output_dir = tmp_path / "supplier_sds_acros"

    def fake_pipeline(supplier: str, reagent_name: str, **_: object) -> dict[str, object]:
        return {
            "pipeline_status": "parsed_complete",
            "normalized_record": {
                "name": reagent_name,
                "supplier": "acros-organics",
                "product_code": reagent_name.upper(),
                "product_title": reagent_name,
                "product_url": f"https://example.invalid/{reagent_name}",
            },
            "completeness": {"status": "complete", "score": 1.0, "sections": {}, "missing_sections": []},
            "fetch": {"source": "live"},
            "discovery": {"status": "hit"},
            "registry_entry": {},
        }

    with patch.object(
        sys,
        "argv",
        [
            "enrich_supplier_catalog.py",
            "--supplier",
            "acros",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--auto-batch",
            "1",
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", side_effect=fake_pipeline):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    assert (output_dir / "sodium_borohydride.json").exists()
    assert not (output_dir / "acetone.json").exists()
    assert not (output_dir / "hexane.json").exists()


def test_enrich_supplier_catalog_script_auto_batch_skips_aliases_already_covered(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    for name in ("2-propanol", "sodium_borohydride"):
        (input_dir / f"{name}.json").write_text(
            json.dumps({"name": name, "cas_number": "dummy"}),
            encoding="utf-8",
        )
    output_dir = tmp_path / "supplier_sds_acros"
    output_dir.mkdir()
    (output_dir / "isopropanol.json").write_text(json.dumps({"name": "isopropanol"}), encoding="utf-8")

    def fake_pipeline(supplier: str, reagent_name: str, **_: object) -> dict[str, object]:
        return {
            "pipeline_status": "parsed_complete",
            "normalized_record": {
                "name": reagent_name,
                "supplier": "acros-organics",
                "product_code": reagent_name.upper(),
                "product_title": reagent_name,
                "product_url": f"https://example.invalid/{reagent_name}",
            },
            "completeness": {"status": "complete", "score": 1.0, "sections": {}, "missing_sections": []},
            "fetch": {"source": "live"},
            "discovery": {"status": "hit"},
            "registry_entry": {},
        }

    with patch.object(
        sys,
        "argv",
        [
            "enrich_supplier_catalog.py",
            "--supplier",
            "acros",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--auto-batch",
            "1",
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", side_effect=fake_pipeline):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    assert (output_dir / "sodium_borohydride.json").exists()
    assert not (output_dir / "2-propanol.json").exists()


def test_auto_batch_token_yield_prior_boosts_proven_tokens(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    for name in ("binap", "potassium_trifluoroborate"):
        (input_dir / f"{name}.json").write_text(json.dumps({"name": name, "cas_number": "dummy"}), encoding="utf-8")

    output_dir = tmp_path / "supplier_sds_acros"
    output_dir.mkdir()
    for name in ("potassium_chloride", "potassium_hydroxide", "potassium_cyanide"):
        (output_dir / f"{name}.json").write_text(json.dumps({"name": name}), encoding="utf-8")

    source_files = sorted(input_dir.glob("*.json"))
    priors = _build_token_yield_priors(source_files, supplier="acros", output_dir=output_dir)
    context = {"token_priors": priors, "name_history": {}, "token_history": {}}

    potassium_score = _score_auto_batch_path(
        input_dir / "potassium_trifluoroborate.json",
        supplier="acros",
        output_dir=output_dir,
        context=context,
    )[0]
    binap_score = _score_auto_batch_path(
        input_dir / "binap.json",
        supplier="acros",
        output_dir=output_dir,
        context=context,
    )[0]

    assert priors["potassium"] > 0
    assert potassium_score > binap_score


def test_enrich_supplier_catalog_script_auto_batch_penalizes_repeated_misses(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    for name in ("ferric_chloride", "potassium_chloride"):
        (input_dir / f"{name}.json").write_text(json.dumps({"name": name, "cas_number": "dummy"}), encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_acros"
    history_file = tmp_path / "auto_batch_history.json"
    history_file.write_text(
        json.dumps(
            {
                "suppliers": {
                    "acros-organics": {
                        "names": {
                            "ferric_chloride": {
                                "attempts": 3,
                                "hits": 0,
                                "misses": 3,
                                "consecutive_misses": 3,
                                "last_status": "not_found",
                            }
                        },
                        "tokens": {
                            "ferric": {"attempts": 3, "hits": 0, "misses": 3},
                            "chloride": {"attempts": 6, "hits": 4, "misses": 2},
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    def fake_pipeline(supplier: str, reagent_name: str, **_: object) -> dict[str, object]:
        return {
            "pipeline_status": "parsed_complete",
            "normalized_record": {
                "name": reagent_name,
                "supplier": "acros-organics",
                "product_code": reagent_name.upper(),
                "product_title": reagent_name,
                "product_url": f"https://example.invalid/{reagent_name}",
            },
            "completeness": {"status": "complete", "score": 1.0, "sections": {}, "missing_sections": []},
            "fetch": {"source": "live"},
            "discovery": {"status": "hit"},
            "registry_entry": {},
        }

    with patch.object(
        sys,
        "argv",
        [
            "enrich_supplier_catalog.py",
            "--supplier",
            "acros",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--auto-batch",
            "1",
            "--history-file",
            str(history_file),
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", side_effect=fake_pipeline):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    assert (output_dir / "potassium_chloride.json").exists()
    assert not (output_dir / "ferric_chloride.json").exists()


def test_enrich_supplier_catalog_script_updates_auto_batch_history(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "acetone.json").write_text(json.dumps({"name": "acetone", "cas_number": "67-64-1"}), encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_acros"
    history_file = tmp_path / "auto_batch_history.json"
    names_file = tmp_path / "names.txt"
    names_file.write_text("acetone\n", encoding="utf-8")

    with patch.object(
        sys,
        "argv",
        [
            "enrich_supplier_catalog.py",
            "--supplier",
            "acros",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--names-file",
            str(names_file),
            "--history-file",
            str(history_file),
        ],
    ), patch(
        "chemconsensus.tools.supplier_pipeline.run_supplier_pipeline",
        return_value={"pipeline_status": "discover_miss"},
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    history = json.loads(history_file.read_text(encoding="utf-8"))
    acros_state = history["suppliers"]["acros-organics"]
    assert acros_state["names"]["acetone"]["misses"] == 1
    assert acros_state["names"]["acetone"]["consecutive_misses"] == 1
    assert acros_state["tokens"]["acetone"]["misses"] == 1


def test_enrich_supplier_catalog_script_respects_min_completeness(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "acetone.json").write_text(json.dumps({"name": "acetone", "cas_number": "67-64-1"}), encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_tci"

    pipeline_result = {
        "pipeline_status": "parsed_sparse",
        "normalized_record": {
            "name": "acetone",
            "supplier": "tci",
            "product_code": "A0097",
            "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
        },
        "completeness": {
            "status": "sparse",
            "score": 0.2,
            "sections": {"identity": True},
            "missing_sections": ["commercial", "storage", "safety", "physchem"],
        },
        "fetch": {"source": "snapshot"},
        "discovery": {"status": "registry_hit"},
        "registry_entry": {},
    }

    with (
        patch.object(
            sys,
            "argv",
            [
                "enrich_supplier_catalog.py",
                "--supplier",
                "tci",
                "--input-dir",
                str(input_dir),
                "--output-dir",
                str(output_dir),
                "--min-completeness",
                "partial",
            ],
        ),
        patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", return_value=pipeline_result),
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    assert not (output_dir / "acetone.json").exists()


def test_enrich_supplier_catalog_script_reports_blocked_target_policy(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "diazomethane.json").write_text(json.dumps({"name": "diazomethane", "cas_number": "334-88-3"}), encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_sigma"
    history_file = tmp_path / "auto_batch_history.json"
    report_file = tmp_path / "report.json"

    pipeline_result = {
        "pipeline_status": "target_unavailable",
        "target_policy": {
            "classification": "non_catalog_hazardous_reagent",
            "reason": "Major suppliers expose generators or safer surrogates instead of neat diazomethane as a standard catalog reagent.",
        },
        "discovery": {"status": "target_policy_blocked"},
    }

    with (
        patch.object(
            sys,
            "argv",
            [
                "enrich_supplier_catalog.py",
                "--supplier",
                "sigma",
                "--input-dir",
                str(input_dir),
                "--output-dir",
                str(output_dir),
                "--history-file",
                str(history_file),
                "--report",
                str(report_file),
            ],
        ),
        patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", return_value=pipeline_result),
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["blocked"] == 1
    assert report["not_found"] == 0
    assert report["items"][0]["status"] == "blocked"
    assert report["items"][0]["classification"] == "non_catalog_hazardous_reagent"

    history = json.loads(history_file.read_text(encoding="utf-8"))
    sigma_state = history["suppliers"]["sigma-aldrich"]
    assert sigma_state["names"] == {}
    assert sigma_state["tokens"] == {}


def test_enrich_supplier_catalog_auto_batch_skips_target_policy_blocked_records(tmp_path: Path) -> None:
    input_dir = tmp_path / "supplier_sds"
    input_dir.mkdir()
    (input_dir / "diazomethane.json").write_text(json.dumps({"name": "diazomethane"}), encoding="utf-8")
    (input_dir / "acetone.json").write_text(json.dumps({"name": "acetone"}), encoding="utf-8")
    output_dir = tmp_path / "supplier_sds_sigma"
    history_file = tmp_path / "auto_batch_history.json"
    report_file = tmp_path / "report.json"

    pipeline_result = {
        "pipeline_status": "parsed_complete",
        "normalized_record": {
            "name": "acetone",
            "supplier": "sigma-aldrich",
            "product_code": "270725",
            "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
        },
        "completeness": {
            "status": "complete",
            "score": 1.0,
            "sections": {},
            "missing_sections": [],
        },
        "fetch": {"source": "snapshot"},
        "discovery": {"status": "registry_hit"},
        "registry_entry": {},
    }

    with (
        patch.object(
            sys,
            "argv",
            [
                "enrich_supplier_catalog.py",
                "--supplier",
                "sigma",
                "--input-dir",
                str(input_dir),
                "--output-dir",
                str(output_dir),
                "--auto-batch",
                "2",
                "--history-file",
                str(history_file),
                "--report",
                str(report_file),
            ],
        ),
        patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", return_value=pipeline_result) as mocked_pipeline,
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "enrich_supplier_catalog.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    mocked_pipeline.assert_called_once()
    assert mocked_pipeline.call_args.args[1] == "acetone"
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["processed"] == 1
    assert report["enriched"] == 1
    assert report["blocked"] == 0


@pytest.mark.skipif(
    not (Path(__file__).resolve().parent.parent / "scripts" / "scrape_tci_alfa.py").exists(),
    reason="Legacy script scrape_tci_alfa.py removed — replaced by scrape_supplier_sds.py",
)
def test_legacy_scrape_tci_alfa_script_uses_unified_adapters(tmp_path: Path) -> None:
    sds_dir = tmp_path / "supplier_sds"
    sds_dir.mkdir()
    (sds_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "supplier": "pubchem", "cas_number": "67-64-1", "ghs_hazard_codes": ["H225"]}),
        encoding="utf-8",
    )
    output_dir = tmp_path / "supplier_sds_tci"

    candidate = {
        "supplier": "tci",
        "product_code": "A0097",
        "product_title": "Acetone",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
        "capture_confidence": 0.9,
        "evidence_text": "tci match",
        "evidence_url": "https://www.tcichemicals.com/US/en/p/A0097",
        "search_query": "acetone TCI",
        "search_variant": "acetone",
    }

    with patch.object(
        sys,
        "argv",
        [
            "scrape_tci_alfa.py",
            "--sds-dir",
            str(sds_dir),
            "--out",
            str(output_dir),
            "--supplier",
            "tci",
            "--rate-limit",
            "0",
        ],
    ), patch("chemconsensus.tools.supplier_adapters.discover_supplier_candidate", return_value=candidate):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "scrape_tci_alfa.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["supplier"] == "tci"
    assert payload["product_code"] == "A0097"
