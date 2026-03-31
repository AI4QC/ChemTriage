import json
from pathlib import Path

from chemconsensus.tools.supplier_target_coverage import (
    render_supplier_target_coverage_markdown,
    summarize_supplier_target_coverage,
)


def test_summarize_supplier_target_coverage_distinguishes_covered_blocked_and_missing(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    base_dir.mkdir()
    (base_dir / "acetone.json").write_text(json.dumps({"name": "acetone"}), encoding="utf-8")
    (base_dir / "diazomethane.json").write_text(json.dumps({"name": "diazomethane"}), encoding="utf-8")
    (base_dir / "mystery_reagent.json").write_text(json.dumps({"name": "mystery reagent"}), encoding="utf-8")

    fisher_dir = tmp_path / "supplier_sds_fisher"
    fisher_dir.mkdir()
    (fisher_dir / "acetone.json").write_text(json.dumps({"name": "acetone"}), encoding="utf-8")

    summary = summarize_supplier_target_coverage(tmp_path)

    assert summary["total_targets"] == 3
    assert summary["covered_targets"] == 1
    assert summary["blocked_targets"] == 1
    assert summary["missing_targets"] == 1
    assert summary["resolved_targets"] == 2
    assert summary["rates"]["resolved"] == 0.667
    assert summary["policy_counts"]["non_catalog_hazardous_reagent"] == 1
    assert summary["blocked_target_details"][0]["slug"] == "diazomethane"
    assert summary["missing_target_details"][0]["slug"] == "mystery_reagent"
    assert summary["action_items"][0]["kind"] == "blocked_target_review"
    assert summary["action_items"][1]["kind"] == "missing_target_discovery"

    targets = {item["slug"]: item for item in summary["targets"]}
    assert targets["acetone"]["status"] == "covered"
    assert targets["acetone"]["covered_by"] == ["supplier_sds_fisher"]
    assert targets["diazomethane"]["status"] == "blocked"
    assert targets["diazomethane"]["target_policy"]["classification"] == "non_catalog_hazardous_reagent"
    assert targets["mystery_reagent"]["status"] == "missing"


def test_render_supplier_target_coverage_markdown_includes_blocked_reasons_and_actions(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    base_dir.mkdir()
    (base_dir / "diazomethane.json").write_text(json.dumps({"name": "diazomethane"}), encoding="utf-8")
    (base_dir / "mystery_reagent.json").write_text(json.dumps({"name": "mystery reagent"}), encoding="utf-8")

    summary = summarize_supplier_target_coverage(tmp_path)
    markdown = render_supplier_target_coverage_markdown(summary)

    assert "# Supplier Target Coverage" in markdown
    assert "Blocked Targets" in markdown
    assert "diazomethane" in markdown
    assert "Major suppliers expose generators or safer surrogates" in markdown
    assert "trimethylsilyldiazomethane" in markdown
    assert "Missing Targets" in markdown
    assert "mystery reagent" in markdown
    assert "Next Actions" in markdown
