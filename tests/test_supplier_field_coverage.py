import json
from pathlib import Path

from chemconsensus.tools.supplier_field_coverage import summarize_supplier_field_coverage


def test_summarize_supplier_field_coverage_counts_populated_fields(tmp_path: Path) -> None:
    fisher_dir = tmp_path / "supplier_sds_fisher"
    fisher_dir.mkdir()
    (fisher_dir / "acetone.json").write_text(
        json.dumps(
            {
                "name": "acetone",
                "package_sizes": ["1 L"],
                "offers": [{"package_size": "1 L", "price": "12.00"}],
                "storage_class": "ChemAlert White",
                "storage_temp": "Ambient temperatures",
                "transport_hazard_class": "3",
            }
        )
    )
    (fisher_dir / "water.json").write_text(json.dumps({"name": "water"}))

    summary = summarize_supplier_field_coverage(tmp_path)

    supplier = summary["suppliers"]["supplier_sds_fisher"]
    assert supplier["total_records"] == 2
    assert supplier["missing_all_fields"] == 1
    assert supplier["counts"]["package_sizes"] == 1
    assert supplier["counts"]["storage_class"] == 1
    assert supplier["counts"]["transport_hazard_class"] == 1
    assert supplier["rates"]["package_sizes"] == 0.5
