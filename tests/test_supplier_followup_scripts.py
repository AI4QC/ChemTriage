import csv
import json
import runpy
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_export_supplier_followup_queue_writes_capture_and_seed_files(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    enriched_dir = tmp_path / "supplier_sds_tci"
    base_dir.mkdir()
    enriched_dir.mkdir()

    (base_dir / "acetone.json").write_text(json.dumps({"name": "acetone", "cas_number": "67-64-1"}), encoding="utf-8")
    (base_dir / "triethylamine.json").write_text(json.dumps({"name": "triethylamine", "cas_number": "121-44-8"}), encoding="utf-8")
    (enriched_dir / "acetone.json").write_text(json.dumps({"name": "acetone"}), encoding="utf-8")

    capture_output = tmp_path / "tci_followup_queue.jsonl"
    seed_output = tmp_path / "tci_manual_seed_template.csv"

    original_argv = sys.argv
    sys.argv = [
        "export_supplier_followup_queue.py",
        "--supplier",
        "tci",
        "--base-dir",
        str(base_dir),
        "--enriched-dir",
        str(enriched_dir),
        "--capture-output",
        str(capture_output),
        "--seed-output",
        str(seed_output),
    ]
    try:
        runpy.run_path(str(ROOT / "scripts" / "export_supplier_followup_queue.py"), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    finally:
        sys.argv = original_argv

    capture_rows = [json.loads(line) for line in capture_output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(capture_rows) == 1
    assert capture_rows[0]["query_name"] == "triethylamine"
    assert capture_rows[0]["supplier"] == "tci"
    assert capture_rows[0]["search_variants"] == ["triethylamine"]

    with open(seed_output, newline="", encoding="utf-8") as fh:
        seed_rows = list(csv.DictReader(fh))
    assert len(seed_rows) == 1
    assert seed_rows[0]["name"] == "triethylamine"
    assert seed_rows[0]["supplier"] == "tci"


def test_export_supplier_followup_queue_uses_fallback_name_hints(tmp_path: Path) -> None:
    base_dir = tmp_path / "supplier_sds"
    enriched_dir = tmp_path / "supplier_sds_tci"
    base_dir.mkdir()
    enriched_dir.mkdir()

    (base_dir / "ethanol.json").write_text(
        json.dumps(
            {
                "name": "ethanol",
                "cas_number": "64-17-5",
                "synonyms": ["Ethyl alcohol", "absolute alcohol", "64-17-5", "C2H6O"],
                "iupac_name": "ethanol",
            }
        ),
        encoding="utf-8",
    )

    capture_output = tmp_path / "tci_followup_queue.jsonl"
    seed_output = tmp_path / "tci_manual_seed_template.csv"

    original_argv = sys.argv
    sys.argv = [
        "export_supplier_followup_queue.py",
        "--supplier",
        "tci",
        "--base-dir",
        str(base_dir),
        "--enriched-dir",
        str(enriched_dir),
        "--capture-output",
        str(capture_output),
        "--seed-output",
        str(seed_output),
    ]
    try:
        runpy.run_path(str(ROOT / "scripts" / "export_supplier_followup_queue.py"), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    finally:
        sys.argv = original_argv

    capture_rows = [json.loads(line) for line in capture_output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert capture_rows[0]["preferred_query"] == "ethanol"
    assert "Ethyl alcohol" in capture_rows[0]["search_variants"]
    assert "absolute alcohol" in capture_rows[0]["search_variants"]
    assert "64-17-5" not in capture_rows[0]["search_variants"]
    assert "C2H6O" not in capture_rows[0]["search_variants"]


def test_process_supplier_manual_seeds_merges_with_fallback(tmp_path: Path) -> None:
    input_path = tmp_path / "tci_seeds.csv"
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
                "supplier": "tci",
                "product_title": "Acetone",
                "product_code": "A0097",
                "cas_number": "67-64-1",
                "package_sizes": "500 mL;1 L",
                "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
                "evidence_text": "Manual TCI product seed",
                "evidence_url": "https://www.tcichemicals.com/US/en/p/A0097",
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
    output_dir = tmp_path / "supplier_sds_tci"

    original_argv = sys.argv
    sys.argv = [
        "process_supplier_manual_seeds.py",
        "--supplier",
        "tci",
        "--input",
        str(input_path),
        "--output-dir",
        str(output_dir),
        "--fallback-dir",
        str(fallback_dir),
    ]
    try:
        runpy.run_path(str(ROOT / "scripts" / "process_supplier_manual_seeds.py"), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    finally:
        sys.argv = original_argv

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["name"] == "acetone"
    assert payload["supplier"] == "tci"
    assert payload["product_code"] == "A0097"
    assert payload["ghs_hazard_codes"] == ["H225", "H319"]
    assert payload["source_capture_method"] == "manual-seed"
