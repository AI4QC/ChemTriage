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


def test_sds_formatter_includes_transport_fields() -> None:
    text = format_sds_entry_text(
        {
            "name": "phosphoric acid",
            "supplier": "fisher-scientific",
            "transport_hazard_class": "8",
            "transport_hazard_name": "Corrosive",
            "transport_packing_group": "III",
            "transport_shipping_name": "PHOSPHORIC ACID SOLUTION",
        }
    )

    assert "Transport Hazard Class: 8 (Corrosive)" in text
    assert "Transport Packing Group: III" in text
    assert "Proper Shipping Name: PHOSPHORIC ACID SOLUTION" in text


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
            "physical_form": "Liquid",
            "unit_price": "42.00",
            "currency": "USD",
            "boiling_point_c": 56.0,
            "density_g_ml": 0.79,
            "product_url": "https://example.invalid/product/270725",
        }
    )

    assert "Catalog Number: 270725" in text
    assert "Package Sizes: 100 mL | 1 L" in text
    assert "Purity: ACS reagent, >=99.5%" in text
    assert "Physical Form: Liquid" in text
    assert "Unit Price: 42.00 USD" in text
    assert "Boiling Point: 56.0°C" in text
    assert "Density: 0.79 g/mL" in text
    assert "Product URL: https://example.invalid/product/270725" in text


def test_sds_formatter_includes_extended_tci_metadata() -> None:
    text = format_sds_entry_text(
        {
            "name": "dmap",
            "supplier": "tci",
            "synonyms": ["4-(Dimethylamino)pyridine"],
            "molecular_formula": "C7H10N2",
            "molecular_weight": 122.17,
            "reaxys_registry_number": "605332",
            "pubchem_substance_id": "87574652",
            "mdl_number": "MFCD00006371",
            "product_documents": {
                "sds": "/US/en/msds/D1450",
                "specifications": "/US/en/specification/D1450",
            },
        }
    )

    assert "Aliases: 4-(Dimethylamino)pyridine" in text
    assert "Molecular Formula: C7H10N2" in text
    assert "Molecular Weight: 122.17" in text
    assert "Reaxys Registry Number: 605332" in text
    assert "PubChem Substance ID: 87574652" in text
    assert "MDL Number: MFCD00006371" in text
    assert "Product Documents: sds: /US/en/msds/D1450 | specifications: /US/en/specification/D1450" in text


def test_sds_formatter_includes_tci_transport_and_category_fields() -> None:
    text = format_sds_entry_text(
        {
            "name": "dmap",
            "supplier": "tci",
            "storage_temp": "Room Temperature (<15°C)",
            "condition_to_avoid": "Light Sensitive",
            "transport_un_number": "UN2811",
            "transport_hazard_class": "6.1",
            "transport_packing_group": "I",
            "hs_number": "2933.39.9200",
            "product_categories": [
                "Synthetic Reagents",
                "Coupling [Synthetic Reagents]",
            ],
            "offers": [
                {
                    "package_size": "25G",
                    "price": "26.00",
                    "currency": "USD",
                    "availability_by_location": {
                        "Philadelphia, PA": "1",
                        "Japan": "≥40",
                    },
                }
            ],
        }
    )

    assert "Storage Temperature: Room Temperature (<15°C)" in text
    assert "Condition To Avoid: Light Sensitive" in text
    assert "UN Number: UN2811" in text
    assert "Transport Hazard Class: 6.1" in text
    assert "Transport Packing Group: I" in text
    assert "HS Number: 2933.39.9200" in text
    assert "Product Categories: Synthetic Reagents | Coupling [Synthetic Reagents]" in text
    assert "Philadelphia, PA: 1" in text


def test_sds_formatter_includes_structured_catalyst_fields() -> None:
    text = format_sds_entry_text(
        {
            "name": "palladium on carbon",
            "supplier": "alfa-aesar",
            "purity": "10%",
            "purity_basis": "supported catalyst loading",
            "active_metal": "palladium",
            "metal_content_percent": "10%",
            "support_material": "carbon",
            "supported_catalyst": True,
        }
    )

    assert "Purity Basis: supported catalyst loading" in text
    assert "Active Metal: palladium" in text
    assert "Metal Content: 10%" in text
    assert "Support Material: carbon" in text
    assert "Supported Catalyst: yes" in text


def test_sds_formatter_includes_capture_status() -> None:
    text = format_sds_entry_text(
        {
            "name": "acetone",
            "supplier": "sigma-aldrich",
            "capture_status": "blocked",
            "needs_review": True,
            "evidence_text": "Homepage reachable but product search flow failed.",
        }
    )

    assert "Capture Status: blocked" in text
    assert "Needs Review: yes" in text


def test_sds_formatter_includes_review_reasons() -> None:
    text = format_sds_entry_text(
        {
            "name": "copper sulfate",
            "supplier": "fisher-scientific",
            "needs_review": True,
            "review_reasons": [
                "product title indicates a prepared solution",
                "listed concentration is dilute (7.5%)",
            ],
        }
    )

    assert "Needs Review: yes" in text
    assert "Review Reasons: product title indicates a prepared solution | listed concentration is dilute (7.5%)" in text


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
    default_supplier_dir_names = {path.name for path in default_supplier_dirs}

    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= known
    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= set(local)
    assert {
        "supplier_sds",
        "supplier_sds_sigma",
        "supplier_sds_tci",
        "supplier_sds_acros",
        "supplier_sds_alfa",
        "supplier_sds_fisher",
    } <= default_supplier_dir_names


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
    for dirname, supplier in [
        ("supplier_sds", "pubchem"),
        ("supplier_sds_sigma", "sigma"),
        ("supplier_sds_tci", "tci"),
        ("supplier_sds_acros", "acros-organics"),
        ("supplier_sds_alfa", "alfa-aesar"),
        ("supplier_sds_fisher", "fisher-scientific"),
    ]:
        record_dir = tmp_path / dirname
        record_dir.mkdir()
        (record_dir / f"{reagent}.json").write_text(
            __import__("json").dumps({"name": reagent, "supplier": supplier})
        )

    with patch.object(rag, "_DATA_DIR", tmp_path), patch("chemconsensus.tools.rag.add_document", return_value=1) as add_document:
        refreshed = rag.refresh_supplier_data([reagent])

    assert refreshed == 6
    assert add_document.call_count == 6


def test_sources_have_no_gbk_mojibake() -> None:
    """Guard against UTF-8 source being rewritten through a GBK console.

    ``consensus/protocol.py`` once shipped 112 such sequences, including the
    ``SAFETY BREACH`` and health-check log lines. The corrupted text still
    compiles, so only an explicit check catches it.
    """
    # Lead bytes produced when UTF-8 punctuation/emoji is decoded as GBK.
    markers = ("鈥", "鈹", "鉁", "鈿", "馃")
    offenders = []
    for path in (ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        hits = [m for m in markers if m in text]
        if hits:
            offenders.append(f"{path.relative_to(ROOT)}: {hits}")

    assert not offenders, "GBK-mangled source text found:\n" + "\n".join(offenders)
