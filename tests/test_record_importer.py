import csv
import json
from pathlib import Path
from unittest.mock import patch

from chemconsensus.tools.record_importer import (
    load_structured_records,
    normalize_instrument_record,
    normalize_supplier_record,
    write_normalized_records,
)


ROOT = Path(__file__).resolve().parents[1]


def test_normalize_supplier_record_maps_product_fields() -> None:
    normalized = normalize_supplier_record(
        {
            "name": "Acetone",
            "vendor": "Sigma-Aldrich",
            "cas": "67-64-1",
            "catalog_number": "270725",
            "pack_sizes": "100 mL; 1 L",
            "assay": ">=99.5%",
            "price_usd": "42.00",
            "available": "yes",
            "ghs_codes": "H225|H319",
            "form": "Liquid",
            "notes": "keep away from heat; use fume hood",
            "osha_pel": "1000 ppm",
        }
    )

    assert normalized["supplier"] == "Sigma-Aldrich"
    assert normalized["product_code"] == "270725"
    assert normalized["package_sizes"] == ["100 mL", "1 L"]
    assert normalized["commercially_available"] is True
    assert normalized["ghs_hazard_codes"] == ["H225", "H319"]
    assert normalized["physical_form"] == "Liquid"
    assert normalized["exposure_limits"]["osha_pel"] == "1000 ppm"


def test_normalize_supplier_record_preserves_transport_fields() -> None:
    normalized = normalize_supplier_record(
        {
            "name": "Phosphoric Acid",
            "vendor": "Fisher Scientific",
            "transport_hazard_class": "8",
            "transport_hazard_name": "Corrosive",
            "transport_packing_group": "III",
            "transport_shipping_name": "PHOSPHORIC ACID SOLUTION",
        }
    )

    assert normalized["transport_hazard_class"] == "8"
    assert normalized["transport_hazard_name"] == "Corrosive"
    assert normalized["transport_packing_group"] == "III"
    assert normalized["transport_shipping_name"] == "PHOSPHORIC ACID SOLUTION"


def test_normalize_supplier_record_preserves_extended_tci_metadata() -> None:
    normalized = normalize_supplier_record(
        {
            "name": "DMAP",
            "vendor": "TCI",
            "synonyms": ["4-(Dimethylamino)pyridine"],
            "molecular_formula": "C7H10N2",
            "molecular_weight": "122.17",
            "reaxys_registry_number": "605332",
            "pubchem_substance_id": "87574652",
            "mdl_number": "MFCD00006371",
            "product_documents": {"sds": "/US/en/msds/D1450"},
        }
    )

    assert normalized["synonyms"] == ["4-(Dimethylamino)pyridine"]
    assert normalized["molecular_formula"] == "C7H10N2"
    assert normalized["molecular_weight"] == 122.17
    assert normalized["reaxys_registry_number"] == "605332"
    assert normalized["pubchem_substance_id"] == "87574652"
    assert normalized["mdl_number"] == "MFCD00006371"
    assert normalized["product_documents"]["sds"] == "/US/en/msds/D1450"


def test_normalize_supplier_record_preserves_structured_catalyst_fields() -> None:
    normalized = normalize_supplier_record(
        {
            "name": "Palladium on Carbon",
            "vendor": "Alfa Aesar",
            "catalog_number": "AAA1201209",
            "purity": "10%",
            "purity_basis": "supported catalyst loading",
            "active_metal": "palladium",
            "metal_content_percent": "10%",
            "support_material": "carbon",
            "supported_catalyst": "yes",
        }
    )

    assert normalized["purity_basis"] == "supported catalyst loading"
    assert normalized["active_metal"] == "palladium"
    assert normalized["metal_content_percent"] == "10%"
    assert normalized["support_material"] == "carbon"
    assert normalized["supported_catalyst"] is True


def test_normalize_instrument_record_maps_limits() -> None:
    normalized = normalize_instrument_record(
        {
            "instrument": "Rotary Evaporator",
            "manufacturer": "IKA",
            "model_number": "RV 10",
            "max_temp_c": "180",
            "max_pressure_bar": "1.2",
            "required_ppe": "goggles; heat-resistant gloves",
            "available": "true",
        }
    )

    assert normalized["name"] == "Rotary Evaporator"
    assert normalized["available"] is True
    assert normalized["required_ppe"] == ["goggles", "heat-resistant gloves"]
    assert normalized["operating_limits"]["max_temp_c"] == 180.0
    assert normalized["operating_limits"]["max_pressure_bar"] == 1.2


def test_load_structured_records_supports_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "supplier.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["name", "vendor"])
        writer.writeheader()
        writer.writerow({"name": "Acetone", "vendor": "Sigma-Aldrich"})

    loaded = load_structured_records(csv_path)
    assert loaded == [{"name": "Acetone", "vendor": "Sigma-Aldrich"}]


def test_write_normalized_records_writes_json_files(tmp_path: Path) -> None:
    written = write_normalized_records(
        [{"name": "Rotary Evaporator", "manufacturer": "IKA"}],
        kind="instrument",
        output_dir=tmp_path,
    )

    assert len(written) == 1
    payload = json.loads(written[0].read_text())
    assert payload["name"] == "Rotary Evaporator"
    assert payload["manufacturer"] == "IKA"


def test_import_script_can_ingest_written_records(tmp_path: Path) -> None:
    input_path = tmp_path / "supplier.json"
    input_path.write_text(json.dumps([{"name": "Acetone", "vendor": "Sigma-Aldrich"}]))
    output_dir = tmp_path / "out"

    import runpy
    import sys

    with patch.object(
        sys,
        "argv",
        [
            "import_structured_records.py",
            "--kind",
            "supplier",
            "--input",
            str(input_path),
            "--output-dir",
            str(output_dir),
            "--ingest",
        ],
    ), patch("chemconsensus.tools.rag.add_document", return_value=1) as add_document:
        try:
            runpy.run_path(
                str(ROOT / "scripts" / "import_structured_records.py"),
                run_name="__main__",
            )
        except SystemExit as exc:
            assert exc.code == 0

    written_files = list(output_dir.glob("*.json"))
    assert len(written_files) == 1
    add_document.assert_called_once()
