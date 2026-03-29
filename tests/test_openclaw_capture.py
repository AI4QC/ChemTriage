import json
from pathlib import Path
from unittest.mock import patch

from chemconsensus.tools.openclaw_capture import OpenClawSupplierCapture, validate_capture_records


ROOT = Path(__file__).resolve().parents[1]


def test_openclaw_capture_normalizes_offers_and_review_flag() -> None:
    capture = OpenClawSupplierCapture.model_validate(
        {
            "query_name": "acetone",
            "supplier": "sigma-aldrich",
            "product_title": "Acetone, ACS reagent, >=99.5%",
            "product_code": "270725",
            "cas_number": "67-64-1",
            "offers": [
                {"package_size": "100 mL", "price": "27.40", "currency": "USD"},
                {"package_size": "1 L", "price": "66.50", "currency": "USD"},
            ],
            "product_url": "https://example.invalid/product/270725",
            "ghs_hazard_codes": "H225 H319 H336",
            "evidence_text": "Visible catalog number and hazard labels on page.",
            "evidence_url": "https://example.invalid/product/270725",
            "capture_confidence": 0.7,
        }
    )

    normalized = capture.to_import_record(min_confidence=0.8)
    assert normalized["package_sizes"] == ["100 mL", "1 L"]
    assert normalized["unit_price"] == "27.40"
    assert normalized["currency"] == "USD"
    assert normalized["needs_review"] is True


def test_validate_capture_records_reports_invalid_rows() -> None:
    normalized, errors = validate_capture_records(
        [
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "product_title": "Acetone",
                "product_url": "https://example.invalid/product/270725",
                "evidence_text": "ok",
                "evidence_url": "https://example.invalid/product/270725",
            },
            {
                "query_name": "ethanol",
                "supplier": "sigma-aldrich",
                "product_url": "https://example.invalid/product/ethanol",
                "evidence_text": "missing identity fields",
                "evidence_url": "https://example.invalid/product/ethanol",
            },
        ]
    )

    assert len(normalized) == 1
    assert len(errors) == 1


def test_process_openclaw_capture_script_writes_and_ingests(tmp_path: Path) -> None:
    input_path = tmp_path / "capture.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "product_title": "Acetone",
                "product_code": "270725",
                "cas_number": "67-64-1",
                "product_url": "https://example.invalid/product/270725",
                "evidence_text": "ok",
                "evidence_url": "https://example.invalid/product/270725",
                "capture_confidence": 0.95,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    error_report = tmp_path / "errors.json"

    import runpy
    import sys

    with patch.object(
        sys,
        "argv",
        [
            "process_openclaw_capture.py",
            "--input",
            str(input_path),
            "--output-dir",
            str(output_dir),
            "--error-report",
            str(error_report),
            "--ingest",
        ],
    ), patch("chemconsensus.tools.rag.add_document", return_value=1) as add_document:
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "process_openclaw_capture.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    written_files = list(output_dir.glob("*.json"))
    assert len(written_files) == 1
    assert error_report.exists()
    add_document.assert_called_once()
