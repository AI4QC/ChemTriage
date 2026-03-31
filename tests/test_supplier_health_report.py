from chemconsensus.tools.supplier_health_report import (
    build_supplier_health_report,
    render_supplier_health_report_markdown,
)


def test_build_supplier_health_report_collects_attention_items() -> None:
    report = build_supplier_health_report(
        coverage_summary={
            "total_targets": 3,
            "resolved_targets": 3,
            "rates": {"resolved": 1.0},
            "blocked_target_details": [
                {
                    "name": "diazomethane",
                    "slug": "diazomethane",
                    "classification": "non_catalog_hazardous_reagent",
                    "reason": "not sold as neat reagent",
                    "suggested_targets": ["trimethylsilyldiazomethane"],
                }
            ],
        },
        name_hint_summary={
            "total_records": 176,
            "ready_records": 170,
            "missing_details": [{"name": "ethanol", "missing": "name_hints,name_hint_source"}],
        },
        reproducibility_summary={
            "suppliers": {
                "supplier_sds": {
                    "total_records": 176,
                    "counts": {"replayable_true": 0},
                    "completeness_counts": {"complete": 0, "partial": 0, "sparse": 0},
                },
                "supplier_sds_fisher": {
                    "total_records": 10,
                    "counts": {"replayable_true": 10},
                    "completeness_counts": {"complete": 10, "partial": 0, "sparse": 0},
                },
                "supplier_sds_tci": {
                    "total_records": 5,
                    "counts": {"replayable_true": 5},
                    "completeness_counts": {"complete": 4, "partial": 1, "sparse": 0},
                },
            }
        },
        live_smoke_payload={
            "summary": {
                "total": 4,
                "passed": 4,
                "false_positives": 0,
                "false_negatives": 0,
                "false_blocks": 0,
                "per_supplier": {
                    "fisher": {"passed": 2, "total": 2, "false_negatives": 0, "false_positives": 0},
                    "tci": {"passed": 2, "total": 2, "false_negatives": 0, "false_positives": 0},
                },
            },
            "results": [],
        },
    )

    assert report["headline"]["resolved_targets"] == 3
    assert report["headline"]["name_hint_ready_records"] == 170
    assert report["headline"]["live_smoke_passed"] == 4
    assert report["headline"]["replayable_suppliers"] == 2
    assert report["headline"]["supplier_count"] == 2
    assert report["attention_items"]["replayable_suppliers"] == ["supplier_sds_fisher", "supplier_sds_tci"]
    assert report["attention_items"]["missing_name_hints"][0]["name"] == "ethanol"
    assert report["attention_items"]["partial_suppliers"][0]["supplier"] == "supplier_sds_tci"
    assert report["attention_items"]["blocked_targets"][0]["slug"] == "diazomethane"


def test_render_supplier_health_report_markdown_includes_sections() -> None:
    markdown = render_supplier_health_report_markdown(
        {
            "headline": {
                "resolved_targets": 176,
                "total_targets": 176,
                "name_hint_ready_records": 170,
                "name_hint_total_records": 176,
                "live_smoke_passed": 16,
                "live_smoke_total": 16,
                "replayable_suppliers": 5,
                "supplier_count": 5,
            },
            "attention_items": {
                "blocked_targets": [
                    {
                        "name": "diazomethane",
                        "reason": "not sold as neat reagent",
                        "suggested_targets": ["trimethylsilyldiazomethane"],
                    }
                ],
                "missing_name_hints": [
                    {"name": "ethanol", "missing": "name_hints,name_hint_source"}
                ],
                "partial_suppliers": [
                    {"supplier": "supplier_sds_tci", "partial": 1, "sparse": 0, "total": 17}
                ],
            },
            "live_smoke": {
                "summary": {
                    "false_positives": 0,
                    "false_negatives": 0,
                    "false_blocks": 0,
                    "per_supplier": {
                        "tci": {"passed": 4, "total": 4, "false_negatives": 0, "false_positives": 0}
                    },
                }
            },
        }
    )

    assert "# Supplier Crawler Health" in markdown
    assert "Resolved targets: 176/176" in markdown
    assert "Name-hint ready fallback records: 170/176" in markdown
    assert "Blocked Targets" in markdown
    assert "diazomethane" in markdown
    assert "Missing Name Hints" in markdown
    assert "ethanol" in markdown
    assert "Partial Suppliers" in markdown
    assert "supplier_sds_tci" in markdown
    assert "Live Smoke By Supplier" in markdown
    assert "tci: passed=4/4" in markdown
