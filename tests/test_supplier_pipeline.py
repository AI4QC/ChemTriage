import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

from chemconsensus.tools.supplier_pipeline import (
    annotate_supplier_record_with_pipeline_metadata,
    build_supplier_tool_contract,
    classify_supplier_pipeline_result,
    merge_existing_supplier_record_with_pipeline,
    meets_min_completeness,
    run_multi_supplier_pipeline,
    run_supplier_pipeline,
    score_supplier_record_completeness,
)


ROOT = Path(__file__).resolve().parents[1]


def test_score_supplier_record_completeness_complete() -> None:
    score = score_supplier_record_completeness(
        {
            "product_url": "https://example.invalid/p/123",
            "product_title": "Acetone",
            "product_code": "A123",
            "package_sizes": ["1L"],
            "storage_temp": "Ambient",
            "signal_word": "Danger",
            "molecular_formula": "C3H6O",
        }
    )

    assert score["status"] == "complete"
    assert score["score"] == 1.0
    assert score["missing_sections"] == []


def test_score_supplier_record_completeness_respects_unavailable_page_sections() -> None:
    score = score_supplier_record_completeness(
        {
            "product_url": "https://example.invalid/p/123",
            "product_title": "Acetone",
            "product_code": "A123",
            "package_sizes": ["1L"],
            "signal_word": "Danger",
            "molecular_formula": "C3H6O",
        },
        page_section_availability={
            "identity": True,
            "commercial": True,
            "storage": False,
            "safety": True,
            "physchem": True,
        },
    )

    assert score["status"] == "complete"
    assert score["score"] == 1.0
    assert score["missing_sections"] == []
    assert score["available_sections"] == ["identity", "commercial", "safety", "physchem"]
    assert score["unavailable_sections"] == ["storage"]


def test_score_supplier_record_completeness_treats_supplier_sku_variants_as_commercial() -> None:
    score = score_supplier_record_completeness(
        {
            "product_url": "https://example.invalid/p/123",
            "product_title": "Acetone",
            "product_code": "A123",
            "supplier_sku_variants": ["A123-500ML", "A123-1L"],
            "storage_temp": "Ambient",
            "signal_word": "Danger",
            "molecular_formula": "C3H6O",
        }
    )

    assert score["status"] == "complete"
    assert score["sections"]["commercial"] is True


def test_run_supplier_pipeline_persists_snapshot_and_scores(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "cas_number": "67-64-1"}) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snapshots"
    registry_path = tmp_path / "supplier_url_registry.json"

    candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "product_title": "Acetone",
        "product_code": "A0001",
        "cas_number": "67-64-1",
    }
    parsed = {
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }
    normalized = {
        "name": "acetone",
        "supplier": "tci",
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate", return_value=candidate),
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html", return_value="<html>Acetone</html>"),
        patch("chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html", return_value=parsed),
        patch("chemconsensus.tools.supplier_pipeline.build_search_supplier_record", return_value=normalized),
    ):
        result = run_supplier_pipeline(
            "tci",
            "acetone",
            fallback_dir=fallback_dir,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
        )

    assert result["pipeline_status"] == "parsed_complete"
    assert result["fetch"]["status"] == "ok"
    assert result["fetch"]["source"] == "live"
    assert Path(result["fetch"]["html_path"]).exists()
    assert Path(result["fetch"]["meta_path"]).exists()
    assert result["normalized_record"]["product_code"] == "A0001"
    assert result["completeness"]["status"] == "complete"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    entry = registry["suppliers"]["tci"]["acetone"]
    assert entry["product_url"] == "https://www.tcichemicals.com/US/en/p/A0001"
    assert entry["html_path"].endswith("a0001.html")


def test_run_supplier_pipeline_reuses_registry_and_snapshot(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "cas_number": "67-64-1"}) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snapshots"
    snapshot_supplier_dir = snapshot_dir / "tci"
    snapshot_supplier_dir.mkdir(parents=True)
    html_path = snapshot_supplier_dir / "A0001.html"
    html_path.write_text("<html>cached snapshot</html>", encoding="utf-8")
    meta_path = snapshot_supplier_dir / "A0001.json"
    meta_path.write_text(json.dumps({"product_url": "https://www.tcichemicals.com/US/en/p/A0001"}) + "\n", encoding="utf-8")
    registry_path = tmp_path / "supplier_url_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "suppliers": {
                    "tci": {
                        "acetone": {
                            "supplier": "tci",
                            "reagent_name": "acetone",
                            "reagent_slug": "acetone",
                            "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
                            "product_code": "A0001",
                            "product_title": "Acetone",
                            "cas_number": "67-64-1",
                            "html_path": str(html_path),
                            "meta_path": str(meta_path),
                        }
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    parsed = {
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }
    normalized = {
        "name": "acetone",
        "supplier": "tci",
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate") as mocked_discover,
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html") as mocked_fetch,
        patch("chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html", return_value=parsed),
        patch("chemconsensus.tools.supplier_pipeline.build_search_supplier_record", return_value=normalized),
    ):
        result = run_supplier_pipeline(
            "tci",
            "acetone",
            fallback_dir=fallback_dir,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
        )

    mocked_discover.assert_not_called()
    mocked_fetch.assert_not_called()
    assert result["discovery"]["status"] == "registry_hit"
    assert result["fetch"]["source"] == "snapshot"
    assert result["pipeline_status"] == "parsed_complete"


def test_run_supplier_pipeline_rejects_invalid_registry_candidate_and_falls_back_to_discovery(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "diazomethane.json").write_text(
        json.dumps({"name": "diazomethane", "cas_number": "334-88-3"}) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snapshots"
    snapshot_supplier_dir = snapshot_dir / "sigma-aldrich"
    snapshot_supplier_dir.mkdir(parents=True)
    html_path = snapshot_supplier_dir / "z411736.html"
    html_path.write_text("<html>generator</html>", encoding="utf-8")
    meta_path = snapshot_supplier_dir / "z411736.json"
    meta_path.write_text(json.dumps({"product_url": "https://www.sigmaaldrich.com/US/en/product/aldrich/z411736"}) + "\n", encoding="utf-8")
    registry_path = tmp_path / "supplier_url_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "suppliers": {
                    "sigma-aldrich": {
                        "diazomethane": {
                            "supplier": "sigma-aldrich",
                            "reagent_name": "diazomethane",
                            "reagent_slug": "diazomethane",
                            "product_url": "https://www.sigmaaldrich.com/US/en/product/aldrich/z411736",
                            "product_code": "z411736",
                            "product_title": "Diazomethane generator",
                            "cas_number": "334-88-3",
                            "html_path": str(html_path),
                            "meta_path": str(meta_path),
                        }
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate", return_value=None) as mocked_discover:
        result = run_supplier_pipeline(
            "sigma",
            "diazomethane",
            fallback_dir=fallback_dir,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
        )

    mocked_discover.assert_not_called()
    assert result["discovery"]["status"] == "target_policy_blocked"
    assert result["pipeline_status"] == "target_unavailable"
    assert result["target_policy"]["classification"] == "non_catalog_hazardous_reagent"

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    assert "diazomethane" not in registry["suppliers"].get("sigma-aldrich", {})


def test_run_supplier_pipeline_persists_discover_miss_in_registry(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "mystery_reagent.json").write_text(
        json.dumps({"name": "mystery reagent"}) + "\n",
        encoding="utf-8",
    )
    registry_path = tmp_path / "supplier_url_registry.json"

    with patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate", return_value=None):
        result = run_supplier_pipeline(
            "sigma",
            "mystery reagent",
            fallback_dir=fallback_dir,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=registry_path,
        )

    assert result["pipeline_status"] == "discover_miss"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    entry = registry["suppliers"]["sigma-aldrich"]["mystery_reagent"]
    assert entry["last_status"] == "discover_miss"
    assert entry["miss_count"] == 1
    assert entry["reagent_slug"] == "mystery_reagent"


def test_run_supplier_pipeline_reuses_recent_registry_miss_without_discovery(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "mystery_reagent.json").write_text(
        json.dumps({"name": "mystery reagent"}) + "\n",
        encoding="utf-8",
    )
    registry_path = tmp_path / "supplier_url_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "suppliers": {
                    "sigma-aldrich": {
                        "mystery_reagent": {
                            "supplier": "sigma-aldrich",
                            "reagent_name": "mystery reagent",
                            "reagent_slug": "mystery_reagent",
                            "last_status": "discover_miss",
                            "miss_count": 2,
                            "updated_at": "2999-01-01T00:00:00Z",
                        }
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate") as mocked_discover:
        result = run_supplier_pipeline(
            "sigma",
            "mystery reagent",
            fallback_dir=fallback_dir,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=registry_path,
        )

    mocked_discover.assert_not_called()
    assert result["discovery"]["status"] == "registry_miss"
    assert result["pipeline_status"] == "discover_miss"
    assert result["registry_entry"]["miss_count"] == 2


def test_run_supplier_pipeline_seed_candidate_overrides_recent_registry_miss(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "hbtu.json").write_text(
        json.dumps({"name": "hbtu", "cas_number": "94790-37-1"}) + "\n",
        encoding="utf-8",
    )
    registry_path = tmp_path / "supplier_url_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "suppliers": {
                    "tci": {
                        "hbtu": {
                            "supplier": "tci",
                            "reagent_name": "hbtu",
                            "reagent_slug": "hbtu",
                            "last_status": "discover_miss",
                            "miss_count": 2,
                            "updated_at": "2999-01-01T00:00:00Z",
                        }
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    seed_candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
        "product_title": "HBTU",
        "product_code": "B1657",
        "cas_number": "94790-37-1",
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html", return_value="<html>ok</html>"),
        patch(
            "chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html",
            return_value={
                "product_title": "HBTU",
                "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
                "product_code": "B1657",
                "signal_word": "Warning",
                "package_sizes": ["1G"],
                "molecular_formula": "C11H16N5O",
            },
        ),
    ):
        result = run_supplier_pipeline(
            "tci",
            "hbtu",
            fallback_dir=fallback_dir,
            seed_candidate=seed_candidate,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=registry_path,
        )

    assert result["pipeline_status"] == "parsed_partial"
    assert result["normalized_record"]["product_code"] == "B1657"


def test_run_supplier_pipeline_uses_seed_snapshot_before_live_fetch(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "hbtu.json").write_text(
        json.dumps({"name": "hbtu", "cas_number": "94790-37-1"}) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snapshots"
    snapshot_supplier_dir = snapshot_dir / "tci"
    snapshot_supplier_dir.mkdir(parents=True)
    html_path = snapshot_supplier_dir / "B1657.html"
    html_path.write_text("<html>cached hbtu</html>", encoding="utf-8")
    meta_path = snapshot_supplier_dir / "B1657.json"
    meta_path.write_text(
        json.dumps({"product_url": "https://www.tcichemicals.com/US/en/p/B1657"}) + "\n",
        encoding="utf-8",
    )
    seed_candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
        "product_title": "HBTU",
        "product_code": "B1657",
        "cas_number": "94790-37-1",
        "html_path": str(html_path),
        "meta_path": str(meta_path),
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html") as mocked_fetch,
        patch(
            "chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html",
            return_value={
                "product_title": "HBTU",
                "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
                "product_code": "B1657",
                "signal_word": "Warning",
                "package_sizes": ["1G"],
                "molecular_formula": "C11H16N5O",
            },
        ),
    ):
        result = run_supplier_pipeline(
            "tci",
            "hbtu",
            fallback_dir=fallback_dir,
            seed_candidate=seed_candidate,
            snapshot_dir=snapshot_dir,
            registry_path=tmp_path / "supplier_url_registry.json",
        )

    mocked_fetch.assert_not_called()
    assert result["fetch"]["source"] == "snapshot"
    assert result["normalized_record"]["product_code"] == "B1657"


def test_run_supplier_pipeline_prefers_seed_snapshot_over_registry_miss_entry(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "hbtu.json").write_text(
        json.dumps({"name": "hbtu", "cas_number": "94790-37-1"}) + "\n",
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snapshots"
    snapshot_supplier_dir = snapshot_dir / "tci"
    snapshot_supplier_dir.mkdir(parents=True)
    html_path = snapshot_supplier_dir / "B1657.html"
    html_path.write_text("<html>cached hbtu</html>", encoding="utf-8")
    meta_path = snapshot_supplier_dir / "B1657.json"
    meta_path.write_text(
        json.dumps({"product_url": "https://www.tcichemicals.com/US/en/p/B1657"}) + "\n",
        encoding="utf-8",
    )
    registry_path = tmp_path / "supplier_url_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "suppliers": {
                    "tci": {
                        "hbtu": {
                            "supplier": "tci",
                            "reagent_name": "hbtu",
                            "reagent_slug": "hbtu",
                            "last_status": "discover_miss",
                            "miss_count": 2,
                            "updated_at": "2999-01-01T00:00:00Z",
                        }
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    seed_candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
        "product_title": "HBTU",
        "product_code": "B1657",
        "cas_number": "94790-37-1",
        "html_path": str(html_path),
        "meta_path": str(meta_path),
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html") as mocked_fetch,
        patch(
            "chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html",
            return_value={
                "product_title": "HBTU",
                "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
                "product_code": "B1657",
                "signal_word": "Warning",
                "package_sizes": ["1G"],
                "molecular_formula": "C11H16N5O",
            },
        ),
    ):
        result = run_supplier_pipeline(
            "tci",
            "hbtu",
            fallback_dir=fallback_dir,
            seed_candidate=seed_candidate,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
        )

    mocked_fetch.assert_not_called()
    assert result["discovery"]["status"] == "seed_hit"
    assert result["fetch"]["source"] == "snapshot"
    assert result["normalized_record"]["product_code"] == "B1657"


def test_run_supplier_pipeline_short_circuits_non_catalog_target_policy(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "diazomethane.json").write_text(
        json.dumps({"name": "diazomethane", "cas_number": "334-88-3"}) + "\n",
        encoding="utf-8",
    )

    with patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate") as mocked_discover:
        result = run_supplier_pipeline(
            "sigma",
            "diazomethane",
            fallback_dir=fallback_dir,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=tmp_path / "supplier_url_registry.json",
        )

    mocked_discover.assert_not_called()
    assert result["discovery"]["status"] == "target_policy_blocked"
    assert result["pipeline_status"] == "target_unavailable"
    assert result["target_policy"]["classification"] == "non_catalog_hazardous_reagent"
    assert "trimethylsilyldiazomethane" in result["target_policy"]["suggested_targets"]


def test_run_supplier_pipeline_short_circuits_overbroad_target_policy(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "potassium_trifluoroborate.json").write_text(
        json.dumps({"name": "potassium trifluoroborate"}) + "\n",
        encoding="utf-8",
    )

    with patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate") as mocked_discover:
        result = run_supplier_pipeline(
            "sigma",
            "potassium trifluoroborate",
            fallback_dir=fallback_dir,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=tmp_path / "supplier_url_registry.json",
        )

    mocked_discover.assert_not_called()
    assert result["discovery"]["status"] == "target_policy_blocked"
    assert result["pipeline_status"] == "target_overbroad"
    assert result["target_policy"]["classification"] == "generic_catalog_family"
    assert "organotrifluoroborates" in result["target_policy"]["reason"]


def test_run_multi_supplier_pipeline_runs_all_suppliers() -> None:
    with patch(
        "chemconsensus.tools.supplier_pipeline.run_supplier_pipeline",
        side_effect=[
            {"supplier": "sigma-aldrich", "pipeline_status": "discover_miss"},
            {"supplier": "tci", "pipeline_status": "parsed_partial"},
        ],
    ) as mocked:
        results = run_multi_supplier_pipeline("acetone", suppliers=["sigma", "tci"])

    assert [item["supplier"] for item in results] == ["sigma-aldrich", "tci"]
    assert mocked.call_count == 2


def test_classify_supplier_pipeline_result_summarizes_hit() -> None:
    classified = classify_supplier_pipeline_result(
        {
            "supplier": "tci",
            "pipeline_status": "parsed_complete",
            "discovery": {"status": "hit"},
            "fetch": {"source": "snapshot", "html_path": "/tmp/acetone.html"},
            "completeness": {"status": "complete"},
            "normalized_record": {
                "product_title": "Acetone",
                "product_code": "A0001",
                "product_url": "https://example.invalid/p/A0001",
                "needs_review": False,
            },
        }
    )

    assert classified["status"] == "hit"
    assert classified["resolution"] == "covered"
    assert classified["completeness"] == "complete"
    assert classified["product_code"] == "A0001"
    assert classified["replayable"] is True


def test_build_supplier_tool_contract_summarizes_hit_blocked_and_miss() -> None:
    contract = build_supplier_tool_contract(
        "acetone",
        requested_suppliers=["sigma", "tci", "fisher"],
        results=[
            {
                "supplier": "sigma-aldrich",
                "pipeline_status": "parsed_complete",
                "discovery": {"status": "hit"},
                "fetch": {"source": "snapshot", "html_path": "/tmp/a.html"},
                "completeness": {"status": "complete"},
                "normalized_record": {"product_url": "https://example.invalid/a"},
            },
            {
                "supplier": "tci",
                "pipeline_status": "target_overbroad",
                "discovery": {"status": "target_policy_blocked"},
                "target_policy": {"classification": "generic_catalog_family", "reason": "too broad"},
            },
            {
                "supplier": "fisher-scientific",
                "pipeline_status": "discover_miss",
                "discovery": {"status": "miss"},
            },
        ],
    )

    assert contract["contract_version"] == "supplier_pipeline_tool_v1"
    assert contract["summary"]["overall_status"] == "mixed"
    assert contract["summary"]["recommended_action"] == "use_best_hit"
    assert contract["summary"]["suggested_exit_code"] == 0
    assert contract["summary"]["hit_suppliers"] == 1
    assert contract["summary"]["blocked_suppliers"] == 1
    assert contract["summary"]["miss_suppliers"] == 1
    assert contract["summary"]["resolved_suppliers"] == 2
    assert contract["best_hit"]["supplier"] == "sigma-aldrich"


def test_build_supplier_tool_contract_prefers_complete_non_review_best_hit() -> None:
    contract = build_supplier_tool_contract(
        "ethanol",
        requested_suppliers=["sigma", "fisher"],
        results=[
            {
                "supplier": "sigma-aldrich",
                "pipeline_status": "parsed_complete",
                "discovery": {"status": "hit"},
                "fetch": {"source": "snapshot", "html_path": "/tmp/sigma.html"},
                "completeness": {"status": "complete"},
                "normalized_record": {
                    "product_title": "Ethanol",
                    "product_code": "SIGMA1",
                    "product_url": "https://example.invalid/sigma",
                    "needs_review": True,
                },
            },
            {
                "supplier": "fisher-scientific",
                "pipeline_status": "parsed_partial",
                "discovery": {"status": "hit"},
                "fetch": {"source": "snapshot", "html_path": "/tmp/fisher.html"},
                "completeness": {"status": "partial"},
                "normalized_record": {
                    "product_title": "Ethanol",
                    "product_code": "FISH1",
                    "product_url": "https://example.invalid/fisher",
                    "needs_review": False,
                },
            },
        ],
    )

    assert contract["best_hit"]["supplier"] == "sigma-aldrich"
    assert contract["best_hit"]["review_required"] is True
    assert contract["summary"]["complete_hits"] == 1


def test_build_supplier_tool_contract_recommends_blocked_suggestions_when_only_blocked() -> None:
    contract = build_supplier_tool_contract(
        "diazomethane",
        requested_suppliers=["sigma"],
        results=[
            {
                "supplier": "sigma-aldrich",
                "pipeline_status": "target_unavailable",
                "discovery": {"status": "target_policy_blocked"},
                "target_policy": {
                    "classification": "non_catalog_hazardous_reagent",
                    "reason": "not sold as neat reagent",
                    "suggested_targets": ["trimethylsilyldiazomethane"],
                },
            }
        ],
    )

    assert contract["summary"]["overall_status"] == "blocked_only"
    assert contract["summary"]["recommended_action"] == "use_blocked_suggestions"
    assert contract["summary"]["suggested_exit_code"] == 0
    assert contract["best_hit"] is None


def test_run_supplier_pipeline_script_prints_tool_contract(capsys) -> None:
    fake_results = [
        {
            "supplier": "sigma-aldrich",
            "pipeline_status": "parsed_complete",
            "discovery": {"status": "hit"},
            "fetch": {"source": "snapshot", "html_path": "/tmp/a.html"},
            "completeness": {"status": "complete"},
            "normalized_record": {
                "product_title": "Acetone",
                "product_code": "A0001",
                "product_url": "https://example.invalid/a",
            },
        }
    ]

    with patch.object(
        sys,
        "argv",
        [
            "run_supplier_pipeline.py",
            "acetone",
            "--supplier",
            "sigma",
            "--format",
            "tool",
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_multi_supplier_pipeline", return_value=fake_results):
        runpy.run_path(str(ROOT / "scripts" / "run_supplier_pipeline.py"), run_name="__main__")

    payload = json.loads(capsys.readouterr().out)
    assert payload["contract_version"] == "supplier_pipeline_tool_v1"
    assert payload["summary"]["overall_status"] == "covered"
    assert payload["summary"]["recommended_action"] == "use_best_hit"
    assert payload["supplier_results"][0]["supplier"] == "sigma-aldrich"


def test_run_supplier_pipeline_script_strict_exit_uses_suggested_exit_code() -> None:
    fake_results = [
        {
            "supplier": "sigma-aldrich",
            "pipeline_status": "discover_miss",
            "discovery": {"status": "miss"},
        }
    ]

    with patch.object(
        sys,
        "argv",
        [
            "run_supplier_pipeline.py",
            "acetone",
            "--supplier",
            "sigma",
            "--format",
            "tool",
            "--strict-exit",
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_multi_supplier_pipeline", return_value=fake_results):
        try:
            runpy.run_path(str(ROOT / "scripts" / "run_supplier_pipeline.py"), run_name="__main__")
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError("expected SystemExit")


def test_run_supplier_pipeline_uses_seed_candidate_without_discovery(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "fallback"
    fallback_dir.mkdir()
    (fallback_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "cas_number": "67-64-1"}) + "\n",
        encoding="utf-8",
    )
    seed_candidate = {
        "supplier": "tci",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "product_title": "Acetone",
        "product_code": "A0001",
        "cas_number": "67-64-1",
    }
    parsed = {
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }
    normalized = {
        "name": "acetone",
        "supplier": "tci",
        "product_title": "Acetone",
        "product_code": "A0001",
        "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
        "package_sizes": ["500mL"],
        "offers": [{"package_size": "500mL", "price": "20.00", "currency": "USD"}],
        "storage_temp": "Room Temperature",
        "signal_word": "Danger",
        "molecular_formula": "C3H6O",
    }

    with (
        patch("chemconsensus.tools.supplier_pipeline.discover_supplier_candidate") as mocked_discover,
        patch("chemconsensus.tools.supplier_pipeline._fetch_raw_supplier_html", return_value="<html>Acetone</html>"),
        patch("chemconsensus.tools.supplier_pipeline._parse_raw_supplier_html", return_value=parsed),
        patch("chemconsensus.tools.supplier_pipeline.build_search_supplier_record", return_value=normalized),
    ):
        result = run_supplier_pipeline(
            "tci",
            "acetone",
            fallback_dir=fallback_dir,
            seed_candidate=seed_candidate,
            snapshot_dir=tmp_path / "snapshots",
            registry_path=tmp_path / "supplier_url_registry.json",
        )

    mocked_discover.assert_not_called()
    assert result["discovery"]["status"] == "seed_hit"
    assert result["pipeline_status"] == "parsed_complete"


def test_annotate_supplier_record_with_pipeline_metadata() -> None:
    annotated = annotate_supplier_record_with_pipeline_metadata(
        {"name": "acetone", "supplier": "tci"},
        {
            "pipeline_status": "parsed_complete",
            "discovery": {"status": "registry_hit"},
            "fetch": {
                "source": "snapshot",
                "html_path": "/tmp/acetone.html",
                "meta_path": "/tmp/acetone.json",
            },
            "completeness": {
                "status": "complete",
                "score": 1.0,
                "sections": {"identity": True},
                "missing_sections": [],
            },
            "registry_entry": {
                "product_url": "https://example.invalid/p/123",
                "html_path": "/tmp/acetone.html",
                "updated_at": "2026-03-30T12:00:00Z",
            },
        },
    )

    assert annotated["crawl_pipeline_status"] == "parsed_complete"
    assert annotated["crawl_discovery_status"] == "registry_hit"
    assert annotated["crawl_fetch_source"] == "snapshot"
    assert annotated["crawl_completeness_status"] == "complete"
    assert annotated["crawl_completeness_score"] == 1.0
    assert annotated["crawl_available_sections"] == []
    assert annotated["crawl_unavailable_sections"] == []
    assert annotated["crawl_registry_replayable"] is True
    assert annotated["raw_html_snapshot_path"] == "/tmp/acetone.html"


def test_merge_existing_supplier_record_with_pipeline_preserves_existing_fields() -> None:
    merged = merge_existing_supplier_record_with_pipeline(
        {
            "name": "acetone",
            "supplier": "tci",
            "legacy_note": "keep me",
            "storage_class": "legacy value",
        },
        {
            "name": "acetone",
            "supplier": "tci",
            "product_code": "A0001",
            "product_url": "https://example.invalid/p/A0001",
            "storage_temp": "Room Temperature",
        },
        {
            "pipeline_status": "parsed_partial",
            "discovery": {"status": "seed_hit"},
            "fetch": {"source": "snapshot"},
            "completeness": {"status": "partial", "score": 0.6, "sections": {}, "missing_sections": ["safety"]},
            "registry_entry": {},
        },
    )

    assert merged["legacy_note"] == "keep me"
    assert merged["storage_class"] == "legacy value"
    assert merged["storage_temp"] == "Room Temperature"
    assert merged["crawl_pipeline_status"] == "parsed_partial"


def test_meets_min_completeness_orders_statuses() -> None:
    assert meets_min_completeness("complete", "partial") is True
    assert meets_min_completeness("partial", "partial") is True
    assert meets_min_completeness("sparse", "partial") is False


def test_backfill_supplier_pipeline_metadata_script_updates_record_in_place(tmp_path: Path) -> None:
    output_dir = tmp_path / "supplier_sds_tci"
    output_dir.mkdir()
    record_path = output_dir / "acetone.json"
    record_path.write_text(
        json.dumps(
            {
                "name": "acetone",
                "supplier": "tci",
                "product_code": "A0001",
                "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
                "legacy_note": "keep me",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    pipeline_result = {
        "pipeline_status": "parsed_complete",
        "normalized_record": {
            "name": "acetone",
            "supplier": "tci",
            "product_code": "A0001",
            "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
            "storage_temp": "Room Temperature",
        },
        "completeness": {
            "status": "complete",
            "score": 1.0,
            "sections": {"identity": True},
            "missing_sections": [],
        },
        "fetch": {
            "source": "snapshot",
            "html_path": str(tmp_path / "snapshots" / "tci" / "A0001.html"),
            "meta_path": str(tmp_path / "snapshots" / "tci" / "A0001.json"),
        },
        "discovery": {"status": "seed_hit"},
        "registry_entry": {
            "product_url": "https://www.tcichemicals.com/US/en/p/A0001",
            "html_path": str(tmp_path / "snapshots" / "tci" / "A0001.html"),
            "updated_at": "2026-03-30T12:00:00Z",
        },
    }

    with patch.object(
        sys,
        "argv",
        [
            "backfill_supplier_pipeline_metadata.py",
            "--supplier",
            "tci",
            "--output-dir",
            str(output_dir),
        ],
    ), patch("chemconsensus.tools.supplier_pipeline.run_supplier_pipeline", return_value=pipeline_result):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "backfill_supplier_pipeline_metadata.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads(record_path.read_text(encoding="utf-8"))
    assert payload["legacy_note"] == "keep me"
    assert payload["storage_temp"] == "Room Temperature"
    assert payload["crawl_pipeline_status"] == "parsed_complete"
    assert payload["crawl_registry_replayable"] is True
