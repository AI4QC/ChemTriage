import json
from pathlib import Path

from chemconsensus.tools.supplier_name_hint_coverage import (
    render_supplier_name_hint_coverage_markdown,
    summarize_supplier_name_hint_coverage,
)


def test_summarize_supplier_name_hint_coverage_counts_ready_records(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    base_dir.mkdir()
    (base_dir / "ethanol.json").write_text(
        json.dumps(
            {
                "name": "ethanol",
                "synonyms": ["Ethyl alcohol"],
                "iupac_name": "ethanol",
                "name_hints": ["Ethyl alcohol"],
                "name_hint_source": "pubchem",
                "name_hint_updated_at": "2026-03-31T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    (base_dir / "acetone.json").write_text(
        json.dumps({"name": "acetone", "iupac_name": "propan-2-one"}),
        encoding="utf-8",
    )

    summary = summarize_supplier_name_hint_coverage(tmp_path)

    assert summary["total_records"] == 2
    assert summary["ready_records"] == 1
    assert summary["variant_ready_records"] == 1
    assert summary["canonical_only_records"] == 0
    assert summary["with_synonyms"] == 1
    assert summary["with_iupac_name"] == 2
    assert summary["with_name_hint_field"] == 1
    assert summary["missing_records"] == 1
    assert summary["missing_details"][0]["slug"] == "acetone"


def test_render_supplier_name_hint_coverage_markdown_lists_missing_records() -> None:
    markdown = render_supplier_name_hint_coverage_markdown(
        {
            "total_records": 2,
            "ready_records": 1,
            "variant_ready_records": 1,
            "canonical_only_records": 0,
            "with_synonyms": 1,
            "with_iupac_name": 2,
            "with_name_hint_field": 1,
            "missing_details": [{"name": "acetone", "missing": "synonyms,name_hints"}],
            "action_items": [{"message": "Run PubChem name-hint backfill."}],
        }
    )

    assert "# Supplier Name Hint Coverage" in markdown
    assert "Ready records: 1" in markdown
    assert "Variant-ready records: 1" in markdown
    assert "Missing Name Hint Metadata" in markdown
    assert "acetone" in markdown
    assert "Run PubChem name-hint backfill." in markdown
