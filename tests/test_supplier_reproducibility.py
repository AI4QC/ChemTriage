import json
from pathlib import Path

from chemconsensus.tools.supplier_reproducibility import summarize_supplier_reproducibility


def test_summarize_supplier_reproducibility_counts_pipeline_metadata(tmp_path: Path) -> None:
    fisher_dir = tmp_path / "supplier_sds_fisher"
    fisher_dir.mkdir()
    (fisher_dir / "acetone.json").write_text(
        json.dumps(
            {
                "name": "acetone",
                "product_url": "https://example.invalid/p/A1",
                "product_code": "A1",
                "crawl_pipeline_status": "parsed_complete",
                "crawl_registry_replayable": True,
                "raw_html_snapshot_path": "/tmp/a1.html",
                "supplier_search_query": "acetone fisher",
                "capture_confidence": 0.91,
                "crawl_completeness_status": "complete",
                "crawl_available_sections": ["identity", "commercial", "safety", "physchem"],
                "crawl_unavailable_sections": ["storage"],
                "crawl_missing_sections": [],
                "source_capture_method": "fisher-scientific-page-extraction + pubchem-fallback",
            }
        ),
        encoding="utf-8",
    )
    (fisher_dir / "water.json").write_text(json.dumps({"name": "water"}), encoding="utf-8")

    summary = summarize_supplier_reproducibility(tmp_path)
    supplier = summary["suppliers"]["supplier_sds_fisher"]

    assert supplier["total_records"] == 2
    assert supplier["counts"]["with_product_url"] == 1
    assert supplier["counts"]["with_pipeline_status"] == 1
    assert supplier["counts"]["with_snapshot"] == 1
    assert supplier["counts"]["replayable_true"] == 1
    assert supplier["counts"]["with_available_sections"] == 1
    assert supplier["counts"]["with_unavailable_sections"] == 1
    assert supplier["completeness_counts"]["complete"] == 1
    assert supplier["missing_section_counts"] == {}
    assert supplier["unavailable_section_counts"] == {"storage": 1}
    assert supplier["source_capture_methods"]["fisher-scientific-page-extraction + pubchem-fallback"] == 1
