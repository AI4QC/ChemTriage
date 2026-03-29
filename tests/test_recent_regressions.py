import runpy
from pathlib import Path
from unittest.mock import MagicMock, patch

from chemconsensus.tools import rag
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

    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= known
    assert {"OSHA-Lab", "OSHA-HazCom", "NIOSH-Pocket"} <= set(local)
