import runpy
from pathlib import Path
from unittest.mock import MagicMock, patch

from chemconsensus.tools import rag
from chemconsensus.tools.instrument_formatter import format_instrument_entry_text
from chemconsensus.tools.sds_formatter import format_sds_entry_text


ROOT = Path(__file__).resolve().parents[1]


def test_sds_formatter_includes_enrichment_fields() -> None:
    text = format_sds_entry_text(
        {
            "name": "acetaldehyde",
            "supplier": "pubchem",
            "cas_number": "75-07-0",
            "ghs_hazard_codes": ["H224"],
            "signal_word": "Danger",
            "storage_class": "3",
            "commercially_available": True,
            "flash_point_c": -39.0,
            "ld50_oral_rat_mg_kg": 661,
            "exposure_limits": {"osha_pel": "100 ppm", "niosh_idlh": "2000 ppm"},
            "handling_notes": ["keep away from heat"],
        }
    )

    assert "Storage Class: 3" in text
    assert "Commercial Availability: yes" in text
    assert "OSHA PEL: 100 ppm" in text
    assert "NIOSH IDLH: 2000 ppm" in text


def test_sds_formatter_includes_product_level_fields() -> None:
    text = format_sds_entry_text(
        {
            "name": "acetone",
            "supplier": "sigma-aldrich",
            "cas_number": "67-64-1",
            "product_code": "270725",
            "package_sizes": ["100 mL", "1 L"],
            "purity": "ACS reagent, >=99.5%",
            "grade": "ACS",
            "unit_price": "42.00",
            "currency": "USD",
            "product_url": "https://example.invalid/product/270725",
        }
    )

    assert "Catalog Number: 270725" in text
    assert "Package Sizes: 100 mL | 1 L" in text
    assert "Purity: ACS reagent, >=99.5%" in text
    assert "Unit Price: 42.00 USD" in text
    assert "Product URL: https://example.invalid/product/270725" in text


def test_instrument_formatter_serializes_structured_limits() -> None:
    text = format_instrument_entry_text(
        {
            "name": "Rotary Evaporator",
            "manufacturer": "IKA",
            "model": "RV 10",
            "operating_limits": {"max_temp_c": 180, "max_pressure_bar": 1.2},
            "required_ppe": ["goggles", "heat-resistant gloves"],
            "manual_url": "https://example.invalid/manual.pdf",
        }
    )

    assert "Manufacturer: IKA" in text
    assert "Model: RV 10" in text
    assert "Max Temperature: 180°C" in text
    assert "Max Pressure: 1.2 bar" in text
    assert "Required PPE: goggles | heat-resistant gloves" in text
    assert "Manual URL: https://example.invalid/manual.pdf" in text


def test_rag_add_document_uses_enriched_sds_text(tmp_path) -> None:
    import json

    sds_path = tmp_path / "sample.json"
    sds_path.write_text(
        json.dumps(
            {
                "name": "acetaldehyde",
                "supplier": "pubchem",
                "cas_number": "75-07-0",
                "ghs_hazard_codes": ["H224"],
                "signal_word": "Danger",
                "storage_class": "3",
                "commercially_available": True,
                "exposure_limits": {"osha_pel": "100 ppm"},
                "handling_notes": [],
            }
        )
    )

    collection = MagicMock()
    with patch("chemconsensus.tools.rag._get_safety_collection", return_value=collection):
        added = rag.add_document(
            str(sds_path),
            source_tag="SDS-PUBCHEM",
            category="supplier_sds",
        )

    assert added == 1
    documents = collection.upsert.call_args.kwargs["documents"]
    assert any("Commercial Availability: yes" in doc for doc in documents)
    assert any("OSHA PEL: 100 ppm" in doc for doc in documents)


def test_known_safety_docs_include_local_government_assets() -> None:
    module = runpy.run_path(str(ROOT / "scripts" / "ingest_safety_docs.py"))
    known = {entry["source_tag"] for entry in module["KNOWN_SAFETY_DOCS"]}
    local = module["LOCAL_SAFETY_DOCS"]
    default_supplier_dirs = module["DEFAULT_SUPPLIER_DIRS"]

    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= known
    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= set(local)
    assert any(path.name == "supplier_sds_sigma" for path in default_supplier_dirs)


def test_rag_add_document_supports_instrument_json(tmp_path) -> None:
    import json

    record_path = tmp_path / "rotavap.json"
    record_path.write_text(
        json.dumps(
            {
                "name": "Rotary Evaporator",
                "manufacturer": "IKA",
                "model": "RV 10",
                "operating_limits": {"max_temp_c": 180, "max_pressure_bar": 1.2},
            }
        )
    )

    collection = MagicMock()
    with patch("chemconsensus.tools.rag._get_safety_collection", return_value=collection):
        added = rag.add_document(
            str(record_path),
            source_tag="IKA-RV10",
            category="instrument",
        )

    assert added == 1
    upsert_kwargs = collection.upsert.call_args.kwargs
    assert "Manufacturer: IKA" in upsert_kwargs["documents"][0]
    assert upsert_kwargs["metadatas"][0]["category"] == "instrument"
    assert upsert_kwargs["metadatas"][0]["model"] == "RV 10"


def test_refresh_supplier_data_scans_multiple_default_directories(tmp_path) -> None:
    reagent = "acetone"
    for dirname, supplier in [("supplier_sds", "pubchem"), ("supplier_sds_sigma", "sigma")]:
        record_dir = tmp_path / dirname
        record_dir.mkdir()
        (record_dir / f"{reagent}.json").write_text(
            __import__("json").dumps({"name": reagent, "supplier": supplier})
        )

    with patch.object(rag, "_DATA_DIR", tmp_path), patch("chemconsensus.tools.rag.add_document", return_value=1) as add_document:
        refreshed = rag.refresh_supplier_data([reagent])

    assert refreshed == 2
    assert add_document.call_count == 2
