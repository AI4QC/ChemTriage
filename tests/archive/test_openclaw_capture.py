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


def test_blocked_capture_validates_and_marks_review() -> None:
    normalized, errors = validate_capture_records(
        [
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "capture_status": "blocked",
                "product_url": "https://www.sigmaaldrich.com/",
                "evidence_text": "Homepage loaded but product search returned an access-denied page.",
                "evidence_url": "https://www.sigmaaldrich.com/",
                "capture_confidence": 0.2,
            }
        ]
    )

    assert not errors
    assert len(normalized) == 1
    assert normalized[0]["capture_status"] == "blocked"
    assert normalized[0]["needs_review"] is True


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


def test_process_openclaw_capture_script_skips_ingest_for_blocked_rows(tmp_path: Path) -> None:
    input_path = tmp_path / "capture.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "capture_status": "blocked",
                "product_url": "https://www.sigmaaldrich.com/",
                "evidence_text": "Search flow unreachable from current network.",
                "evidence_url": "https://www.sigmaaldrich.com/",
                "capture_confidence": 0.1,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"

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
    add_document.assert_not_called()


def test_process_openclaw_capture_script_merges_with_fallback(tmp_path: Path) -> None:
    input_path = tmp_path / "capture.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "query_name": "acetone",
                "supplier": "sigma-aldrich",
                "product_title": "Acetone, ACS reagent, >=99.5%",
                "product_code": "270725",
                "cas_number": "67-64-1",
                "package_sizes": ["100 mL"],
                "product_url": "https://example.invalid/product/270725",
                "evidence_text": "Visible Sigma product card",
                "evidence_url": "https://example.invalid/product/270725",
                "capture_confidence": 0.95,
            }
        )
        + "\n",
        encoding="utf-8",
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
    output_dir = tmp_path / "out"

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
            "--fallback-dir",
            str(fallback_dir),
        ],
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "process_openclaw_capture.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["name"] == "acetone"
    assert payload["product_code"] == "270725"
    assert payload["ghs_hazard_codes"] == ["H225", "H319"]


def test_process_openclaw_capture_script_merges_non_sigma_supplier_with_fallback(tmp_path: Path) -> None:
    input_path = tmp_path / "capture.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "query_name": "acetone",
                "supplier": "tci",
                "product_title": "Acetone",
                "product_code": "A0097",
                "cas_number": "67-64-1",
                "package_sizes": ["500 mL"],
                "product_url": "https://www.tcichemicals.com/US/en/p/A0097",
                "evidence_text": "Visible TCI product card",
                "evidence_url": "https://www.tcichemicals.com/US/en/p/A0097",
                "capture_confidence": 0.95,
            }
        )
        + "\n",
        encoding="utf-8",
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
    output_dir = tmp_path / "out"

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
            "--fallback-dir",
            str(fallback_dir),
        ],
    ):
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "process_openclaw_capture.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    payload = json.loads((output_dir / "acetone.json").read_text(encoding="utf-8"))
    assert payload["supplier"] == "tci"
    assert payload["product_code"] == "A0097"
    assert payload["ghs_hazard_codes"] == ["H225", "H319"]
