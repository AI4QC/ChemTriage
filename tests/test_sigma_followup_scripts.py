import csv
import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def test_export_sigma_followup_queue_writes_capture_and_seed_files(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    sigma_dir = tmp_path / "supplier_sds_sigma"
    base_dir.mkdir()
    sigma_dir.mkdir()

    (base_dir / "acetone.json").write_text(json.dumps({"name": "acetone", "cas_number": "67-64-1"}), encoding="utf-8")
    (base_dir / "triethylamine.json").write_text(json.dumps({"name": "triethylamine", "cas_number": "121-44-8"}), encoding="utf-8")
    (sigma_dir / "acetone.json").write_text(json.dumps({"name": "acetone"}), encoding="utf-8")

    capture_output = tmp_path / "sigma_followup_queue.jsonl"
    seed_output = tmp_path / "sigma_manual_seed_template.csv"

    with patch.object(
        sys,
        "argv",
        [
            "export_sigma_followup_queue.py",
            "--base-dir",
            str(base_dir),
            "--sigma-dir",
            str(sigma_dir),
            "--capture-output",
            str(capture_output),
            "--seed-output",
            str(seed_output),
        ],
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "export_sigma_followup_queue.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    capture_rows = [json.loads(line) for line in capture_output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(capture_rows) == 1
    assert capture_rows[0]["query_name"] == "triethylamine"
    assert capture_rows[0]["search_variants"] == ["triethylamine"]

    with open(seed_output, newline="", encoding="utf-8") as fh:
        seed_rows = list(csv.DictReader(fh))
    assert len(seed_rows) == 1
    assert seed_rows[0]["name"] == "triethylamine"
    assert seed_rows[0]["search_variants"] == "triethylamine"


def test_process_sigma_manual_seeds_merges_with_fallback(tmp_path: Path) -> None:
    input_path = tmp_path / "sigma_seeds.csv"
    with open(input_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "query_name",
                "supplier",
                "product_title",
                "product_code",
                "cas_number",
                "package_sizes",
                "product_url",
                "evidence_text",
                "evidence_url",
                "capture_confidence",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "product_title": "Acetone, ACS reagent, >=99.5%",
                "product_code": "270725",
                "cas_number": "67-64-1",
                "package_sizes": "100 mL;1 L",
                "product_url": "https://example.invalid/product/270725",
                "evidence_text": "Manual product seed",
                "evidence_url": "https://example.invalid/product/270725",
                "capture_confidence": "0.94",
            }
        )

    fallback_dir = tmp_path / "supplier_sds"
    fallback_dir.mkdir()
    (fallback_dir / "acetone.json").write_text(
        json.dumps(
            {
                "name": "acetone",
                "supplier": "pubchem",
                "cas_number": "67-64-1",
                "ghs_hazard_codes": ["H225", "H319"],
                "signal_word": "Danger",
            }
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "supplier_sds_sigma"

    with patch.object(
        sys,
        "argv",
        [
            "process_sigma_manual_seeds.py",
            "--input",
            str(input_path),
            "--output-dir",
            str(output_dir),
            "--fallback-dir",
            str(fallback_dir),
        ],
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "process_sigma_manual_seeds.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["name"] == "acetone"
    assert payload["product_code"] == "270725"
    assert payload["ghs_hazard_codes"] == ["H225", "H319"]
