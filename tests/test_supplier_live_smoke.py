import json
from pathlib import Path
from unittest.mock import patch

from chemconsensus.tools.supplier_live_smoke import (
    evaluate_live_smoke_case,
    load_existing_seed_candidate,
    run_live_smoke_cases,
    summarize_live_smoke_results,
)


def test_evaluate_live_smoke_case_counts_true_hit_with_review() -> None:
    case = {
        "supplier": "fisher",
        "slug": "phosphoric_acid",
        "expected_status": "hit",
        "expected_review": True,
        "expected_title_contains": ["phosphoric acid"],
    }
    pipeline_result = {
        "pipeline_status": "parsed_complete",
        "normalized_record": {
            "product_title": "Phosphoric acid, 85% aq. soln.",
            "product_url": "https://example.test/product",
            "product_code": "X1",
            "needs_review": True,
        },
    }

    result = evaluate_live_smoke_case(case, pipeline_result)

    assert result["passed"] is True
    assert result["true_hit"] is True
    assert result["review_pass"] is True


def test_evaluate_live_smoke_case_flags_false_positive() -> None:
    case = {"supplier": "fisher", "slug": "sodium_metal", "expected_status": "miss"}
    pipeline_result = {
        "pipeline_status": "parsed_complete",
        "normalized_record": {
            "product_title": "Sodium carbonate, 99.999%, (trace metal basis)",
            "product_url": "https://example.test/product",
            "product_code": "X2",
            "needs_review": False,
        },
    }

    result = evaluate_live_smoke_case(case, pipeline_result)

    assert result["passed"] is False
    assert result["false_positive"] is True


def test_evaluate_live_smoke_case_counts_true_block() -> None:
    case = {"supplier": "sigma", "slug": "diazomethane", "expected_status": "blocked"}
    pipeline_result = {
        "pipeline_status": "target_unavailable",
        "discovery": {"status": "target_policy_blocked"},
        "target_policy": {"classification": "non_catalog_hazardous_reagent"},
    }

    result = evaluate_live_smoke_case(case, pipeline_result)

    assert result["passed"] is True
    assert result["true_block"] is True
    assert result["actual_status"] == "blocked"


def test_summarize_live_smoke_results_reports_rates() -> None:
    results = [
        {
            "supplier": "fisher",
            "expected_status": "hit",
            "expected_review": False,
            "passed": True,
            "true_hit": True,
            "false_positive": False,
            "false_negative": False,
            "review_pass": True,
        },
        {
            "supplier": "fisher",
            "expected_status": "miss",
            "expected_review": None,
            "passed": False,
            "true_hit": False,
            "false_positive": True,
            "false_negative": False,
            "false_block": False,
            "true_block": False,
            "review_pass": None,
        },
        {
            "supplier": "sigma",
            "expected_status": "blocked",
            "expected_review": None,
            "passed": True,
            "true_hit": False,
            "true_block": True,
            "false_positive": False,
            "false_negative": False,
            "false_block": False,
            "review_pass": None,
        },
    ]

    summary = summarize_live_smoke_results(results)

    assert summary["total"] == 3
    assert summary["true_hits"] == 1
    assert summary["true_blocks"] == 1
    assert summary["false_positives"] == 1
    assert summary["hit_rate"] == 1.0
    assert summary["false_positive_rate"] == 1.0
    assert summary["blocked_rate"] == 1.0
    assert summary["per_supplier"]["fisher"]["total"] == 2
    assert summary["per_supplier"]["sigma"]["blocked_rate"] == 1.0


def test_load_existing_seed_candidate_refreshes_existing_supplier_record(tmp_path: Path) -> None:
    supplier_dir = tmp_path / "supplier_sds_tci"
    supplier_dir.mkdir()
    (supplier_dir / "hbtu.json").write_text(
        json.dumps(
            {
                "name": "hbtu",
                "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
                "product_code": "B1657",
            }
        ),
        encoding="utf-8",
    )

    with patch(
        "chemconsensus.tools.supplier_live_smoke.refresh_supplier_candidate_from_existing_record",
        return_value={"supplier": "tci", "product_url": "https://www.tcichemicals.com/US/en/p/B1657", "product_title": "HBTU"},
    ) as mocked_refresh:
        seed = load_existing_seed_candidate("tci", "hbtu", data_root=tmp_path)

    mocked_refresh.assert_called_once()
    assert seed["product_title"] == "HBTU"


def test_run_live_smoke_cases_uses_existing_seed_candidate(tmp_path: Path) -> None:
    fallback_dir = tmp_path / "supplier_sds"
    fallback_dir.mkdir()
    (fallback_dir / "hbtu.json").write_text(json.dumps({"name": "hbtu"}), encoding="utf-8")
    supplier_dir = tmp_path / "supplier_sds_tci"
    supplier_dir.mkdir()
    (supplier_dir / "hbtu.json").write_text(
        json.dumps({"name": "hbtu", "product_url": "https://www.tcichemicals.com/US/en/p/B1657", "product_code": "B1657"}),
        encoding="utf-8",
    )

    with patch(
        "chemconsensus.tools.supplier_live_smoke.refresh_supplier_candidate_from_existing_record",
        return_value={"supplier": "tci", "product_url": "https://www.tcichemicals.com/US/en/p/B1657", "product_title": "HBTU"},
    ), patch(
        "chemconsensus.tools.supplier_live_smoke.run_supplier_pipeline",
        return_value={
            "pipeline_status": "parsed_complete",
            "normalized_record": {
                "product_title": "HBTU",
                "product_url": "https://www.tcichemicals.com/US/en/p/B1657",
                "product_code": "B1657",
                "needs_review": False,
            },
        },
    ) as mocked_pipeline:
        results = run_live_smoke_cases(
            [{"supplier": "tci", "slug": "hbtu", "expected_status": "hit", "expected_title_contains": ["hbtu"]}],
            base_dir=fallback_dir,
            existing_data_root=tmp_path,
        )

    assert mocked_pipeline.call_args.kwargs["seed_candidate"]["product_title"] == "HBTU"
    assert results[0]["passed"] is True
