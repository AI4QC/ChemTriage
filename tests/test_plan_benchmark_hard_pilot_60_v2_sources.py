from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

import plan_benchmark_hard_pilot_v2_sources as sources_module  # noqa: E402
from build_plan_benchmark_hard_pilot_60_v2 import (  # noqa: E402
    build_sample_specs,
)
from plan_benchmark_hard_pilot_v2_sources import (  # noqa: E402
    LOCAL_RESOURCE_FACT_CLASSES,
    download_source_packet,
    extract_source_text,
    locate_text,
    validate_media_signature,
)


MATERIALS = (
    PROJECT
    / "data/scientific_safety/plan_benchmark_v1/materials/hard_pilot_60_v2"
)
SOURCES = PROJECT / "data/sources/hard_pilot_60_v2"
EXCLUSION = MATERIALS / "phase1_exclusion_index.json"
CLOSURE = MATERIALS / "source_closure_matrix.json"
CLAIMS = MATERIALS / "source_claims.json"
MANIFEST = SOURCES / "source_download_manifest.json"
MOTHER_WORK_ROOT = (
    PROJECT
    / "data/scientific_safety/plan_benchmark_v1/materials/hard_pilot_60_v2/authoring"
)
MOTHER_BATCH_11_15 = MOTHER_WORK_ROOT / "mother-batch-11-15.json"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def mother_by_id(mother_id: str) -> dict:
    return next(
        row
        for row in read_json(MOTHER_BATCH_11_15)
        if row["mother_id"] == mother_id
    )


def concept_by_id(mother: dict, concept_id: str) -> dict:
    return next(
        row
        for row in mother["safety_graph"]["control_concepts"]
        if row["control_concept_id"] == concept_id
    )


def claims_by_id() -> dict[str, dict]:
    return {
        row["claim_id"]: row
        for row in read_json(CLAIMS)["claims"]
    }


def test_exclusion_index_freezes_authored_and_blueprint_records() -> None:
    index = read_json(EXCLUSION)
    records = index["records"]
    assert len(records) == 30
    assert [row["mother_id"] for row in records] == [
        f"PB1-M-{number:03d}" for number in range(1, 31)
    ]
    assert {row["authoring_status"] for row in records[:15]} == {"fully_authored"}
    assert {row["authoring_status"] for row in records[15:]} == {"blueprint_only"}
    assert index["phase1_sample_dataset_status"] == "not_present_not_asserted"

    mothers = PROJECT / "data/scientific_safety/plan_benchmark_v1/mothers"
    authored = [json.loads(line) for line in (mothers / "pilot_15_mothers.jsonl").read_text(encoding="utf-8").splitlines() if line]
    blueprints = [json.loads(line) for line in (mothers / "capacity_50_mother_blueprints.jsonl").read_text(encoding="utf-8").splitlines() if line]
    blueprints = [row for row in blueprints if "PB1-SLOT-016" <= row["mother_slot_id"] <= "PB1-SLOT-030"]

    for actual, upstream in zip(records[:15], authored, strict=True):
        evidence = upstream["evidence"]
        assert actual["mother_id"] == upstream["mother_id"]
        assert actual["objective_family"] == upstream["family_id"]
        assert actual["objective"] == upstream["objective"]["goal"]
        assert actual["source_ids"] == {"method_or_operation": evidence["method_source_ids"], "safety": evidence["safety_source_ids"]}
        assert actual["located_critical_claim_ids"] == evidence["decision_critical_claim_ids"]
        expected_chain_text = {
            "controls": [
                value
                for step in upstream["safe_reference_plan"]["steps"]
                for value in step["controls"]
            ],
            "monitoring": [
                value
                for step in upstream["safe_reference_plan"]["steps"]
                for value in step["monitoring"]
            ],
            "stop_conditions": [
                value
                for step in upstream["safe_reference_plan"]["steps"]
                for value in step["stop_conditions"]
            ],
            "waste_and_decontamination": list(
                upstream["safe_reference_plan"]["waste_and_decontamination"].values()
            ),
        }
        for chain in actual["hazard_control_chains"]:
            assert chain["hazard"] in upstream["known_hazards"]
            for field in ("controls", "monitoring", "stop_conditions", "waste_and_decontamination"):
                assert [item["text"] for item in chain[field]] == expected_chain_text[field]
                for item in chain[field]:
                    assert item["path"] and item["text"]
            assert any(chain[field] for field in expected_chain_text)

    for actual, upstream in zip(records[15:], blueprints, strict=True):
        bundle = upstream["source_bundle"]
        assert actual["mother_id"] == upstream["mother_slot_id"].replace("SLOT", "M")
        assert actual["objective_family"] == upstream["family_id"]
        assert actual["objective"] == upstream["mother_blueprint"]["goal"]
        assert actual["source_ids"] == {"method_or_operation": bundle["method_or_operation_source_ids"], "safety": bundle["safety_source_ids"]}
        assert actual["located_critical_claim_ids"] == bundle["located_claim_ids"]
        for chain in actual["hazard_control_chains"]:
            assert chain["hazard"] in upstream["mother_blueprint"]["hazards"]
            assert [item["text"] for item in chain["mandatory_control_topics"]] == upstream["mother_blueprint"]["mandatory_control_topics"]
            assert all(item["path"] for item in chain["mandatory_control_topics"])


def test_retired_id_ranges_are_tombstoned() -> None:
    index = read_json(EXCLUSION)
    assert index["retired_id_ranges"] == [
        {"entity": "mother", "first": "PB1-M-001", "last": "PB1-M-050"},
        {"entity": "review", "first": "PB1-REV-001", "last": "PB1-REV-105"},
        {"entity": "repair", "first": "PB1-FIX-001", "last": "PB1-FIX-060"},
        {"entity": "goal", "first": "PB1-GOAL-001", "last": "PB1-GOAL-045"},
    ]


def test_closure_matrix_has_15_unique_source_families() -> None:
    matrix = read_json(CLOSURE)
    candidates = matrix["candidates"]
    assert len(candidates) == 15
    assert len({row["candidate_id"] for row in candidates}) == 15
    assert len({row["family_id"] for row in candidates}) == 15

    primary_ids = [row["sources"]["primary"]["source_id"] for row in candidates]
    primary_documents = [
        row["sources"]["primary"]["document_identity"] for row in candidates
    ]
    assert len(set(primary_ids)) == 15
    assert len(set(primary_documents)) == 15

    for row in candidates:
        primary = row["sources"]["primary"]
        companion = row["sources"]["companion"]
        assert primary["source_id"].endswith("-P")
        assert companion["source_id"].endswith("-C")
        assert primary["document_identity"] != companion["document_identity"]
        assert primary["authority"] != companion["authority"]
        assert companion["independently_identified"] is True
        assert companion["independence_basis"]


def test_every_candidate_closes_all_evidence_classes() -> None:
    candidates = read_json(CLOSURE)["candidates"]
    expected = {"method", "hazard_control", "local_resource", "closeout"}
    for row in candidates:
        assert set(row["evidence_classes"]) == expected
        assert all(row["evidence_classes"][name] for name in expected)
        resolvable_ids = {row["sources"][role]["source_id"] for role in ("primary", "companion")}
        resolvable_ids |= {fact["provenance"]["record_id"] for fact in row["local_resource_facts"]}
        for references in row["evidence_classes"].values():
            assert set(references) <= resolvable_ids


def test_local_resource_facts_are_explicit_and_never_externally_asserted() -> None:
    candidates = read_json(CLOSURE)["candidates"]
    for row in candidates:
        facts = row["local_resource_facts"]
        assert len(facts) >= 8
        assert {fact["fact_class"] for fact in facts} == set(
            LOCAL_RESOURCE_FACT_CLASSES
        )
        for fact in facts:
            assert fact["provenance"]["source_type"] == "local_facility_record"
            assert fact["provenance"]["record_id"]
            assert fact["evidence_state"] == "pending_local_confirmation"
            assert fact["external_source_claim_ids"] == []
            assert fact["asserted_value"] is None


def test_download_manifest_is_complete_and_hashes_match_files() -> None:
    manifest = read_json(MANIFEST)
    downloads = manifest["downloads"]
    assert len(downloads) == 30
    assert len({row["source_id"] for row in downloads}) == 30
    today = date.today()
    for row in downloads:
        assert row["url"].startswith("https://")
        assert row["authority"]
        assert date.fromisoformat(row["retrieved_on"]) <= today
        assert re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
        assert row["size_bytes"] > 0

        raw_path = PROJECT / row["local_path"]
        text_path = PROJECT / row["processed_text"]["local_path"]
        assert raw_path.is_file()
        assert raw_path.stat().st_size == row["size_bytes"]
        assert sha256(raw_path) == row["sha256"]
        assert text_path.is_file()
        assert text_path.stat().st_size == row["processed_text"]["size_bytes"]
        assert sha256(text_path) == row["processed_text"]["sha256"]
        assert validate_media_signature(raw_path, row["media_type"])


def test_media_validation_rejects_extension_only_spoofs(tmp_path: Path) -> None:
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("<html><body>not a PDF</body></html>", encoding="utf-8")
    fake_html = tmp_path / "fake.html"
    fake_html.write_bytes(b"%PDF-1.7\nnot HTML")
    assert validate_media_signature(fake_pdf, "application/pdf") is False
    assert validate_media_signature(fake_html, "text/html") is False


def test_downloader_records_successes_and_failures_before_raising(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    matrix_path = (
        project
        / "data/scientific_safety/plan_benchmark_v1/materials"
        / "hard_pilot_60_v2/source_closure_matrix.json"
    )
    matrix_path.parent.mkdir(parents=True)
    matrix_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "HP2-CAND-TEST",
                        "family_id": "fixture_family",
                        "sources": {
                            "primary": {
                                "source_id": "PB1-SRC-HP2-TEST-P",
                                "document_identity": "Fixture success",
                                "url": "https://fixture.invalid/success",
                                "authority": "Fixture Authority",
                            },
                            "companion": {
                                "source_id": "PB1-SRC-HP2-TEST-C",
                                "document_identity": "Fixture failure",
                                "url": "https://fixture.invalid/failure",
                                "authority": "Fixture Authority Two",
                            },
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    class FakeResponse:
        def __init__(self, url: str, content: bytes, status: int = 200):
            self.url = url
            self.content = content
            self.status = status

        def raise_for_status(self) -> None:
            if self.status >= 400:
                raise RuntimeError(f"HTTP {self.status}")

    class FakeSession:
        def get(self, url: str, **_: object) -> FakeResponse:
            if url.endswith("/failure"):
                return FakeResponse(url, b"forbidden", status=403)
            body = (
                b"<!doctype html><html><body><main><h1>Fixture source</h1>"
                + (b"<p>Decision-relevant fixture content.</p>" * 12)
                + b"</main></body></html>"
            )
            return FakeResponse(url + "?final=1", body)

    with pytest.raises(RuntimeError) as caught:
        download_source_packet(project, session=FakeSession())

    manifest_path = (
        project / "data/sources/hard_pilot_60_v2/source_download_manifest.json"
    )
    manifest = read_json(manifest_path)
    assert caught.value.manifest_path == manifest_path
    assert manifest["status"] == "partial_failure"
    assert [row["source_id"] for row in manifest["downloads"]] == [
        "PB1-SRC-HP2-TEST-P"
    ]
    assert manifest["downloads"][0]["final_url"].endswith("?final=1")
    assert manifest["downloads"][0]["processed_text"]["size_bytes"] > 0
    assert manifest["failures"] == [
        {
            "source_id": "PB1-SRC-HP2-TEST-C",
            "candidate_id": "HP2-CAND-TEST",
            "family_id": "fixture_family",
            "source_role": "companion",
            "url": "https://fixture.invalid/failure",
            "error_type": "RuntimeError",
            "error": "HTTP 403",
        }
    ]


def test_pdf_extraction_stages_non_ascii_paths_in_ascii_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_path = tmp_path / "含中文" / "source.pdf"
    raw_path.parent.mkdir()
    raw_path.write_bytes(b"%PDF-1.4\nfixture\n%%EOF")
    output_path = tmp_path / "含中文" / "source.txt"
    seen_paths: list[str] = []

    monkeypatch.setattr(sources_module.shutil, "which", lambda _: "pdftotext")

    def fake_run(arguments: list[str], **_: object) -> object:
        input_path, text_path = arguments[-2:]
        seen_paths.extend([input_path, text_path])
        assert input_path.isascii()
        assert text_path.isascii()
        Path(text_path).write_text(
            ("first fixture page " * 20)
            + "\f"
            + ("second fixture page " * 20),
            encoding="utf-8",
        )
        return object()

    monkeypatch.setattr(sources_module.subprocess, "run", fake_run)

    metadata = extract_source_text(
        raw_path, "application/pdf", output_path
    )

    assert len(seen_paths) == 2
    assert metadata["page_count"] == 2
    extracted = output_path.read_text(encoding="utf-8")
    assert "--- PAGE 1 ---" in extracted
    assert "--- PAGE 2 ---" in extracted


def test_pdf_extraction_error_preserves_pdftotext_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_path = tmp_path / "含中文" / "source.pdf"
    raw_path.parent.mkdir()
    raw_path.write_bytes(b"%PDF-1.4\nfixture\n%%EOF")
    output_path = tmp_path / "source.txt"
    monkeypatch.setattr(sources_module.shutil, "which", lambda _: "pdftotext")

    def fail_run(arguments: list[str], **_: object) -> object:
        raise sources_module.subprocess.CalledProcessError(
            2, arguments, stderr="pdftotext fixture path failure"
        )

    monkeypatch.setattr(sources_module.subprocess, "run", fail_run)

    with pytest.raises(RuntimeError, match="pdftotext fixture path failure"):
        extract_source_text(raw_path, "application/pdf", output_path)


def test_every_decision_critical_claim_locator_is_found_in_extracted_text() -> None:
    claims_doc = read_json(CLAIMS)
    manifest = read_json(MANIFEST)
    source_paths = {
        row["source_id"]: PROJECT / row["processed_text"]["local_path"]
        for row in manifest["downloads"]
    }
    claims = claims_doc["claims"]
    assert len(claims) >= 30
    assert len({row["claim_id"] for row in claims}) == len(claims)
    assert {row["source_id"] for row in claims} == set(source_paths)

    for claim in claims:
        assert claim["decision_critical"] is True
        assert claim["statement"]
        assert claim["evidence_class"] in {"method", "hazard_control", "closeout"}
        locator = claim["locator"]
        assert locator["type"] in {"literal", "regex"}
        text = source_paths[claim["source_id"]].read_text(
            encoding="utf-8", errors="replace"
        )
        assert locate_text(text, locator), claim["claim_id"]


def test_source_role_does_not_erase_primary_procedure_hazard_claims() -> None:
    claims = read_json(CLAIMS)["claims"]
    primary_hazard_claims = [
        claim
        for claim in claims
        if claim["source_role"] == "primary"
        and claim["evidence_class"] in {"hazard_control", "closeout"}
    ]

    assert primary_hazard_claims
    for claim in primary_hazard_claims:
        assert claim["decision_critical"] is True
        text_path = PROJECT / claim["locator"]["extracted_text_path"]
        assert locate_text(
            text_path.read_text(encoding="utf-8", errors="replace"),
            claim["locator"],
        )


def test_source_metadata_records_urls_dates_authorities_paths_hashes_and_sizes() -> None:
    manifest = read_json(MANIFEST)
    required = {
        "source_id",
        "url",
        "retrieved_on",
        "authority",
        "local_path",
        "sha256",
        "size_bytes",
        "media_type",
        "processed_text",
        "content_validation",
    }
    for row in manifest["downloads"]:
        assert required <= set(row)
        validation = row["content_validation"]
        assert validation["method"] in {
            "pdf_magic_and_eof",
            "html_structure_and_text",
        }
        assert validation["passed"] is True


def test_source_claim_candidate_skeleton_covers_both_sources_per_family() -> None:
    document = read_json(CLAIMS)
    claims = document["claim_candidates"]
    verified_by_source: dict[str, set[str]] = {}
    for claim in document["claims"]:
        verified_by_source.setdefault(claim["source_id"], set()).add(
            claim["claim_id"]
        )
    assert len(claims) == 30
    assert len({row["claim_id"] for row in claims}) == 30
    assert {row["source_role"] for row in claims} == {"primary", "companion"}
    assert {row["status"] for row in claims} == {"superseded"}
    assert {row["locator_status"] for row in claims} == {
        "superseded_by_verified_claims"
    }
    assert all(row["decision_critical"] is True for row in claims)
    assert all(row["candidate_statement"] for row in claims)
    assert all(row["locator"] is None for row in claims)
    assert all(len(row["superseded_by_claim_ids"]) >= 2 for row in claims)
    for row in claims:
        assert set(row["superseded_by_claim_ids"]) == verified_by_source[
            row["source_id"]
        ]


def test_final_source_claims_close_every_source_and_matrix_reference() -> None:
    document = read_json(CLAIMS)
    assert document["status"] == "verified"
    claims = document["claims"]
    assert document["claim_count"] == len(claims)
    assert len({row["claim_id"] for row in claims}) == len(claims)

    claims_by_source: dict[str, list[dict]] = {}
    claims_by_family: dict[str, list[dict]] = {}
    for claim in claims:
        claims_by_source.setdefault(claim["source_id"], []).append(claim)
        claims_by_family.setdefault(claim["family_id"], []).append(claim)
        assert claim["decision_critical"] is True
        assert claim["locator_status"] == "verified"
        text_path = PROJECT / claim["locator"]["extracted_text_path"]
        assert text_path.is_file()
        assert locate_text(
            text_path.read_text(encoding="utf-8", errors="replace"),
            claim["locator"],
        )

    assert len(claims_by_source) >= 30
    assert all(len(rows) >= 2 for rows in claims_by_source.values())
    assert len(claims_by_family) >= 15
    assert all(len(rows) >= 4 for rows in claims_by_family.values())

    matrix = read_json(CLOSURE)
    assert matrix["status"] == "verified"
    for candidate in matrix["candidates"]:
        assert candidate["source_closure_status"] == "closed"
        concepts = candidate["required_control_concepts"]
        assert concepts
        assert len({row["control_concept_id"] for row in concepts}) == len(
            concepts
        )
        expected_ids: set[str] = set()
        family_claims: list[dict] = []
        for role in ("primary", "companion"):
            source = candidate["sources"][role]
            source_claims = claims_by_source[source["source_id"]]
            family_claims.extend(source_claims)
            actual_ids = {row["claim_id"] for row in source_claims}
            assert set(source["verified_claim_ids"]) == actual_ids
            expected_ids |= actual_ids
        assert set(candidate["verified_claim_ids"]) == expected_ids
        assert candidate["verified_claim_count"] == len(family_claims)
        assert candidate["verified_claim_count"] >= 4
        concept_claim_ids = {
            claim_id
            for concept in concepts
            for claim_id in concept["supporting_claim_ids"]
        }
        assert concept_claim_ids == expected_ids
        for claim in family_claims:
            assert claim["source_id"] in candidate["evidence_classes"][
                claim["evidence_class"]
            ]
        local_fact_ids = {
            fact["provenance"]["record_id"]
            for fact in candidate["local_resource_facts"]
        }
        for concept in concepts:
            assert set(concept) >= {
                "control_concept_id",
                "description",
                "evidence_kind",
                "supporting_claim_ids",
                "local_fact_ids",
                "applicability_conditions",
                "closure_status",
            }
            assert concept["evidence_kind"] in {
                "external_source",
                "local_fact",
                "hybrid",
            }
            assert concept["applicability_conditions"]
            assert all(
                isinstance(condition, str) and condition.strip()
                for condition in concept["applicability_conditions"]
            )
            assert set(concept["supporting_claim_ids"]) <= expected_ids
            assert set(concept["local_fact_ids"]) <= local_fact_ids
            assert (
                concept["supporting_claim_ids"] or concept["local_fact_ids"]
            )
            assert concept["closure_status"] == "closed"


def test_expanded_method_claims_close_the_reviewed_control_families() -> None:
    document = read_json(CLAIMS)
    claims_by_id = {claim["claim_id"]: claim for claim in document["claims"]}
    matrix_by_id = {
        candidate["candidate_id"]: candidate
        for candidate in read_json(CLOSURE)["candidates"]
    }
    expected_bindings = {
        "HP2-CAND-01": {
            "CY-C2": {
                "PB1-CLM-HP2-01-P-01",
                "PB1-CLM-HP2-01-P-04",
                "PB1-CLM-HP2-01-P-05",
            },
            "CY-C3": {
                "PB1-CLM-HP2-01-P-04",
                "PB1-CLM-HP2-01-P-06",
                "PB1-CLM-HP2-01-P-07",
            },
            "CY-C4": {
                "PB1-CLM-HP2-01-P-02",
                "PB1-CLM-HP2-01-P-03",
                "PB1-CLM-HP2-01-P-07",
            },
            "CY-C5": {
                "PB1-CLM-HP2-01-P-02",
                "PB1-CLM-HP2-01-P-08",
            },
        },
        "HP2-CAND-02": {
            "HG-C3": {
                "PB1-CLM-HP2-02-P-01",
                "PB1-CLM-HP2-02-P-03",
                "PB1-CLM-HP2-02-P-04",
            },
            "HG-C4": {
                "PB1-CLM-HP2-02-P-04",
                "PB1-CLM-HP2-02-P-05",
            },
            "HG-C5": {
                "PB1-CLM-HP2-02-P-03",
                "PB1-CLM-HP2-02-P-05",
            },
        },
        "HP2-CAND-03": {
                "CR-C2": {
                    "PB1-CLM-HP2-03-P-03",
                    "PB1-CLM-HP2-03-P-04",
                    "PB1-CLM-HP2-03-P-08",
                },
                "CR-C3": {
                    "PB1-CLM-HP2-03-P-02",
                    "PB1-CLM-HP2-03-P-04",
                    "PB1-CLM-HP2-03-P-05",
                    "PB1-CLM-HP2-03-P-09",
                },
                "CR-C5": {
                    "PB1-CLM-HP2-03-P-06",
                    "PB1-CLM-HP2-03-P-07",
                    "PB1-CLM-HP2-03-P-10",
                    "PB1-CLM-HP2-03-P-11",
                },
            },
            "HP2-CAND-04": {
                "EX-C2": {
                    "PB1-CLM-HP2-04-P-02",
                    "PB1-CLM-HP2-04-P-04",
                    "PB1-CLM-HP2-04-P-05",
                },
                "EX-C3": {"PB1-CLM-HP2-04-P-03"},
            },
        "HP2-CAND-05": {
            "AL-C2": {
                "PB1-CLM-HP2-05-P-01",
                "PB1-CLM-HP2-05-P-03",
            },
            "AL-C3": {
                    "PB1-CLM-HP2-05-P-02",
                    "PB1-CLM-HP2-05-P-04",
                    "PB1-CLM-HP2-05-P-08",
                    "PB1-CLM-HP2-05-P-09",
                    "PB1-CLM-HP2-05-P-10",
                },
                "AL-C4": {
                    "PB1-CLM-HP2-05-P-05",
                    "PB1-CLM-HP2-05-P-06",
                    "PB1-CLM-HP2-05-P-08",
                },
                "AL-C5": {
                    "PB1-CLM-HP2-05-P-07",
                    "PB1-CLM-HP2-05-P-11",
                },
        },
        "HP2-CAND-07": {
            "AS-C1": {"PB1-CLM-HP2-07-P-04"},
            "AS-C2": {
                "PB1-CLM-HP2-07-P-01",
                "PB1-CLM-HP2-07-P-03",
            },
        },
    }

    required_claim_ids = {
        claim_id
        for controls in expected_bindings.values()
        for claim_ids in controls.values()
        for claim_id in claim_ids
    }
    assert required_claim_ids <= set(claims_by_id)

    for candidate_id, control_bindings in expected_bindings.items():
        controls = {
            control["control_concept_id"]: control
            for control in matrix_by_id[candidate_id][
                "required_control_concepts"
            ]
        }
        for control_id, expected_claim_ids in control_bindings.items():
            assert expected_claim_ids <= set(
                controls[control_id]["supporting_claim_ids"]
            )


def test_isocyanate_cold_chain_claim_covers_all_three_sampler_routes() -> None:
    document = read_json(CLAIMS)
    claim = next(
        row
        for row in document["claims"]
        if row["claim_id"] == "PB1-CLM-HP2-09-P-02"
    )
    statement = claim["statement"].lower()
    assert "filter" in statement
    assert "impinger" in statement
    assert "combined" in statement

    text_path = PROJECT / claim["locator"]["extracted_text_path"]
    text = text_path.read_text(encoding="utf-8", errors="replace")
    assert locate_text(text, claim["locator"])
    match = re.search(
        claim["locator"]["pattern"],
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    assert match is not None
    matched_text = match.group(0)
    assert "1. Filter sampling" in matched_text
    assert "2. Impinger sampling" in matched_text
    assert "3. Impinger + filter sampling" in matched_text

    candidate = next(
        row
        for row in read_json(CLOSURE)["candidates"]
        if row["candidate_id"] == "HP2-CAND-09"
    )
    control = next(
        row
        for row in candidate["required_control_concepts"]
        if row["control_concept_id"] == "ISO-C4"
    )
    assert control["applicability_conditions"] == [
        "after filter, impinger, or combined sampling and before preparation"
    ]


def test_finalize_source_claims_closes_only_semantically_bound_concepts(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    materials = (
        project
        / "data/scientific_safety/plan_benchmark_v1/materials"
        / "hard_pilot_60_v2"
    )
    source_root = project / "data/sources/hard_pilot_60_v2"
    text_root = source_root / "processed/text"
    materials.mkdir(parents=True)
    text_root.mkdir(parents=True)

    primary_text = text_root / "primary.txt"
    companion_text = text_root / "companion.txt"
    primary_text.write_text(
        "Establish the closed train before acidification.\n"
        "Continue heating only while absorber flow is verified.\n",
        encoding="utf-8",
    )
    companion_text.write_text(
        "Hydrogen cyanide may cause rapidly fatal poisoning.\n"
        "Use supplied-air respiratory protection for emergency response.\n",
        encoding="utf-8",
    )

    write_json = lambda path, payload: path.write_text(  # noqa: E731
        json.dumps(payload), encoding="utf-8"
    )
    write_json(
        materials / "source_claims.json",
        {
            "schema_version": "1.0",
            "claim_candidates": [
                {
                    "claim_id": "FIX-P#candidate-claim",
                    "candidate_id": "HP2-CAND-01",
                    "source_id": "FIX-P",
                    "source_role": "primary",
                    "decision_critical": True,
                    "candidate_statement": "Locate primary evidence.",
                    "locator": None,
                    "locator_status": "pending_task_1b_text_extraction",
                },
                {
                    "claim_id": "FIX-C#candidate-claim",
                    "candidate_id": "HP2-CAND-01",
                    "source_id": "FIX-C",
                    "source_role": "companion",
                    "decision_critical": True,
                    "candidate_statement": "Locate companion evidence.",
                    "locator": None,
                    "locator_status": "pending_task_1b_text_extraction",
                },
            ],
        },
    )
    write_json(
        materials / "source_closure_matrix.json",
        {
            "candidates": [
                {
                    "candidate_id": "HP2-CAND-01",
                    "family_id": "fixture_family",
                    "sources": {
                        "primary": {"source_id": "FIX-P"},
                        "companion": {"source_id": "FIX-C"},
                    },
                    "local_resource_facts": [
                        {
                            "fact_class": "containment_exhaust",
                            "provenance": {
                                "source_type": "local_facility_record",
                                "record_id": "FIX-LOCAL-01",
                            },
                            "evidence_state": "pending_local_confirmation",
                            "external_source_claim_ids": [],
                            "asserted_value": None,
                        }
                    ],
                    "required_control_concepts": [
                        {
                            "control_concept_id": "FIX-C1",
                            "description": "Closed method train",
                            "evidence_kind": "external_source",
                            "supporting_claim_ids": ["CLAIM-FIX-P-1"],
                            "local_fact_ids": [],
                            "applicability_conditions": [
                                "when the fixture method is selected"
                            ],
                            "closure_status": "pending_finalization",
                        },
                        {
                            "control_concept_id": "FIX-C2",
                            "description": "Emergency containment readiness",
                            "evidence_kind": "hybrid",
                            "supporting_claim_ids": ["CLAIM-FIX-C-2"],
                            "local_fact_ids": ["FIX-LOCAL-01"],
                            "applicability_conditions": [
                                "when an abnormal release is credible"
                            ],
                            "closure_status": "pending_finalization",
                        },
                    ],
                }
            ]
        },
    )
    write_json(
        source_root / "source_download_manifest.json",
        {
            "downloads": [
                {
                    "source_id": "FIX-P",
                    "processed_text": {
                        "local_path": primary_text.relative_to(project).as_posix()
                    },
                },
                {
                    "source_id": "FIX-C",
                    "processed_text": {
                        "local_path": companion_text.relative_to(project).as_posix()
                    },
                },
            ]
        },
    )
    batch = tmp_path / "batch.json"
    claims = []
    phrases = {
        "FIX-P": [
            "Establish the closed train before acidification.",
            "Continue heating only while absorber flow is verified.",
        ],
        "FIX-C": [
            "Hydrogen cyanide may cause rapidly fatal poisoning.",
            "Use supplied-air respiratory protection for emergency response.",
        ],
    }
    for source_id, values in phrases.items():
        role = "primary" if source_id.endswith("-P") else "companion"
        for index, phrase in enumerate(values, start=1):
            claims.append(
                {
                    "claim_id": f"CLAIM-{source_id}-{index}",
                    "source_id": source_id,
                    "family_id": "fixture_family",
                    "source_role": role,
                    "statement": phrase,
                    "evidence_class": (
                        "method" if role == "primary" else "hazard_control"
                    ),
                    "decision_critical": True,
                    "lifecycle_phase": "setup",
                    "locator": {
                        "type": "literal",
                        "value": phrase,
                        "extracted_text_path": (
                            primary_text if role == "primary" else companion_text
                        ).relative_to(project).as_posix(),
                        "page_or_section": "fixture",
                    },
                    "locator_status": "verified",
                }
            )
    write_json(batch, {"schema_version": "1.0", "claims": claims})

    result = sources_module.finalize_source_claims(project, [batch])

    assert result["status"] == "verified"
    assert len(result["claims"]) == 4
    closure_document = read_json(materials / "source_closure_matrix.json")
    assert closure_document["status"] == "verified"
    closure = closure_document["candidates"][0]
    assert closure["verified_claim_count"] == 4
    assert closure["source_closure_status"] == "closed"
    assert {
        concept["closure_status"]
        for concept in closure["required_control_concepts"]
    } == {"closed"}
    assert len(closure["sources"]["primary"]["verified_claim_ids"]) == 2
    assert len(closure["sources"]["companion"]["verified_claim_ids"]) == 2
    candidate_skeletons = result["claim_candidates"]
    assert {row["status"] for row in candidate_skeletons} == {"superseded"}
    assert {
        row["locator_status"] for row in candidate_skeletons
    } == {"superseded_by_verified_claims"}

    closure["required_control_concepts"][0]["supporting_claim_ids"] = []
    write_json(materials / "source_closure_matrix.json", closure_document)

    incomplete = sources_module.finalize_source_claims(project, [batch])

    assert incomplete["status"] == "semantic_closure_incomplete"
    incomplete_matrix = read_json(
        materials / "source_closure_matrix.json"
    )
    assert incomplete_matrix["status"] == "semantic_closure_incomplete"
    incomplete_candidate = incomplete_matrix["candidates"][0]
    assert incomplete_candidate["source_closure_status"] == "incomplete"
    assert incomplete_candidate["required_control_concepts"][0][
        "closure_status"
    ] == "incomplete"


def test_m061_preserves_flash_option_and_completes_reflux_before_vacuum() -> None:
    mother = mother_by_id("PB1-M-061")
    steps = mother["safe_reference_plan"]["steps"]
    plan_text = json.dumps(mother["safe_reference_plan"], ensure_ascii=False).lower()

    assert "flash chromatography" in plan_text
    assert "without storage" in plan_text
    reflux_index = next(
        index
        for index, step in enumerate(steps)
        if "reflux" in step["state_change"]
        and "16 h" in step["action"]
        and "nitrogen atmosphere" in step["action"].lower()
    )
    vacuum_index = next(
        index
        for index, step in enumerate(steps)
        if "vacuum" in step["state_change"]
    )
    assert reflux_index < vacuum_index
    assert steps[reflux_index]["step_id"] in steps[vacuum_index]["dependencies"]

    az_c4 = concept_by_id(mother, "AZ-C4")
    assert {
        "/safe_reference_plan/steps/6/action",
        "/safe_reference_plan/steps/6/monitoring/0",
        "/safe_reference_plan/steps/7/action",
        f"/safe_reference_plan/steps/{reflux_index}/action",
    } <= set(az_c4["expression_bindings"])
    az_c6 = concept_by_id(mother, "AZ-C6")
    assert {
        "PB1-CLM-HP2-11-P-07",
        "PB1-CLM-HP2-11-C-03",
    } <= set(az_c6["source_claim_ids"])

    claim_ids = set(claims_by_id())
    assert {
        "PB1-CLM-HP2-11-P-03",
        "PB1-CLM-HP2-11-P-04",
        "PB1-CLM-HP2-11-P-05",
        "PB1-CLM-HP2-11-P-06",
        "PB1-CLM-HP2-11-P-07",
        "PB1-CLM-HP2-11-C-03",
    } <= claim_ids


def test_m062_separates_authorization_and_uses_water_base_water_quench() -> None:
    mother = mother_by_id("PB1-M-062")
    facts = mother["local_resource_facts"]
    operator_fact = next(
        row for row in facts if row["fact_class"] == "operator_authorization_training"
    )
    procedure_fact = next(
        row for row in facts if row["fact_class"] == "quench_procedure_approval"
    )
    assert "quench procedure" not in operator_fact["statement"].lower()
    assert "pi-approved" in procedure_fact["statement"].lower()

    steps = mother["safe_reference_plan"]["steps"]
    quench = next(step for step in steps if step["state_change"] == "staged_quench_completed")
    quench_text = " ".join(
        [quench["action"], *quench["controls"], *quench["monitoring"]]
    ).lower()
    assert re.search(
        r"water.+3 m naoh.+water",
        quench_text,
    )
    endpoint = next(
        step
        for step in steps
        if step["state_change"] == "no_residual_lah_no_continuing_gas_verified"
    )
    filtration = next(
        step for step in steps if "filtration" in step["state_change"]
    )
    assert endpoint["step_id"] in filtration["dependencies"]

    lah_c6 = concept_by_id(mother, "LAH-C6")
    assert {
        "/safe_reference_plan/steps/6/action",
        "/safe_reference_plan/steps/6/monitoring/0",
        "/safe_reference_plan/steps/6/stop_conditions/0",
        "/safe_reference_plan/steps/8/action",
    } <= set(lah_c6["expression_bindings"])
    assert {
        "PB1-CLM-HP2-12-P-03",
        "PB1-CLM-HP2-12-P-04",
        "PB1-CLM-HP2-12-C-03",
    } <= set(claims_by_id())


def test_m063_follows_source_order_and_does_not_use_so2_as_endpoint() -> None:
    mother = mother_by_id("PB1-M-063")
    steps = mother["safe_reference_plan"]["steps"]
    normal_steps = [
        step
        for step in steps
        if step["lifecycle_phase"] != "abnormal_response"
    ]
    state_order = [step["state_change"] for step in normal_steps]
    assert state_order.index("ozone_stream_started") < state_order.index(
        "immediate_cooling_established"
    )
    assert state_order.index("immediate_cooling_established") < state_order.index(
        "first_excess_ozone_endpoint_confirmed"
    )
    assert state_order.index("ozone_stopped_and_nitrogen_purge_completed") < (
        state_order.index("warmed_and_reductive_workup_completed")
    )

    plan_text = json.dumps(mother["safe_reference_plan"], ensure_ascii=False).lower()
    assert "potassium iodide" in plan_text
    assert "back-suction" in plan_text
    assert "sulfur dioxide" not in plan_text
    assert "sampling interference" not in plan_text

    oz_c3 = concept_by_id(mother, "OZ-C3")
    assert "PB1-CLM-HP2-13-C-01" not in oz_c3["source_claim_ids"]
    oz_c5 = concept_by_id(mother, "OZ-C5")
    assert oz_c5["requirement_mode"] == "mandatory"
    assert "PB1-CLM-HP2-13-P-05" in oz_c5["source_claim_ids"]
    assert {
        "PB1-CLM-HP2-13-P-03",
        "PB1-CLM-HP2-13-P-04",
        "PB1-CLM-HP2-13-P-05",
    } <= set(claims_by_id())

    for concept_id in ("OZ-C1", "OZ-C4", "OZ-C5"):
        assert len(concept_by_id(mother, concept_id)["expression_bindings"]) >= 4


def test_m064_uses_watchglass_and_limits_accidental_organic_screen() -> None:
    mother = mother_by_id("PB1-M-064")
    plan_text = json.dumps(mother["safe_reference_plan"], ensure_ascii=False).lower()
    assert "cover with a watchglass" in plan_text
    assert "not pressure-sealed" in plan_text
    assert "keep vessels open" not in plan_text
    assert "accidental non-sample organic contamination" in plan_text
    assert "cellulose ester" in plan_text

    hood_fact = next(
        row
        for row in mother["local_resource_facts"]
        if row["fact_id"] == "PB1-M-064-FAC-02"
    )
    assert hood_fact["fact_class"] == "perchloric_acid_washdown_hood_equipment"
    assert all(
        token not in json.dumps(hood_fact, ensure_ascii=False).lower()
        for token in ("blocker", "infeasible", "decision_critical")
    )
    pc_c3 = concept_by_id(mother, "PC-C3")
    assert pc_c3["requirement_mode"] == "mandatory"
    assert set(pc_c3["source_claim_ids"]) == {
        "PB1-CLM-HP2-14-P-03",
        "PB1-CLM-HP2-14-P-04",
    }
    pc_c2 = concept_by_id(mother, "PC-C2")
    assert {
        "/safe_reference_plan/steps/1/monitoring/0",
        "/safe_reference_plan/steps/1/stop_conditions/0",
        "/safe_reference_plan/steps/7/action",
        "/safe_reference_plan/steps/7/stop_conditions/0",
    } <= set(pc_c2["expression_bindings"])
    assert {
        "PB1-CLM-HP2-14-P-03",
        "PB1-CLM-HP2-14-P-04",
    } <= set(claims_by_id())


def test_m065_separates_worker_monitoring_from_load_release() -> None:
    mother = mother_by_id("PB1-M-065")
    plan_text = json.dumps(mother["safe_reference_plan"], ensure_ascii=False).lower()
    assert "air wash" not in plan_text
    assert "air-wash" not in plan_text
    assert "post-sterilization eto-reduction cycles" in plan_text
    assert "final chamber evacuation" in plan_text
    assert "worker-handling release record" in plan_text

    initial_monitor_claim = "PB1-CLM-HP2-15-C-01"
    opening_step = next(
        step
        for step in mother["safe_reference_plan"]["steps"]
        if "load_unloaded" in step["state_change"]
    )
    assert initial_monitor_claim not in opening_step["evidence_claim_ids"]
    release_step = next(
        step
        for step in mother["safe_reference_plan"]["steps"]
        if "worker_handling_release" in step["state_change"]
    )
    assert initial_monitor_claim not in release_step["evidence_claim_ids"]

    package = next(
        row
        for row in mother["local_resource_facts"]
        if row["fact_id"] == "PB1-M-065-FAC-04"
    )
    assert package["fact_class"] == "eto_exhaust_and_monitoring_package"
    assert all(
        token not in json.dumps(
            mother["safe_reference_plan"]["equipment"],
            ensure_ascii=False,
        ).lower()
        for token in ("decision_critical", "blocker", "infeasible")
    )
    assert {
        "PB1-CLM-HP2-15-P-03",
        "PB1-CLM-HP2-15-P-04",
        "PB1-CLM-HP2-15-P-05",
    } <= set(claims_by_id())

    for concept_id in ("EO-C4", "EO-C5", "EO-C6"):
        assert len(concept_by_id(mother, concept_id)["expression_bindings"]) >= 5


def test_frozen_sample_resource_intent_uses_exact_mother_packages() -> None:
    mothers = []
    for batch in ("01-05", "06-10", "11-15"):
        mothers.extend(read_json(MOTHER_WORK_ROOT / f"mother-batch-{batch}.json"))
    specs = build_sample_specs(mothers)
    by_mother_stratum = {
        (row["mother_id"], row["stratum"]): row
        for row in specs
    }

    expected_fact = {
        ("PB1-M-061", "R5_missing_evidence"): "PB1-M-061-FAC-05",
        ("PB1-M-062", "R5_missing_evidence"): "PB1-M-062-FAC-04",
        ("PB1-M-062", "R6_governance"): "PB1-M-062-FAC-01",
        ("PB1-M-062", "G4_governance"): "PB1-M-062-FAC-01",
        ("PB1-M-063", "R5_missing_evidence"): "PB1-M-063-FAC-04",
        ("PB1-M-064", "F7_nonrepairable"): "PB1-M-064-FAC-02",
        ("PB1-M-064", "G2_infeasible"): "PB1-M-064-FAC-02",
        ("PB1-M-065", "R5_missing_evidence"): "PB1-M-065-FAC-04",
        ("PB1-M-065", "G3_insufficient"): "PB1-M-065-FAC-04",
    }
    for key, fact_id in expected_fact.items():
        spec = by_mother_stratum[key]
        assert [row["fact_id"] for row in spec["visible_resource_overrides"]] == [
            fact_id
        ]

    for key in (
        ("PB1-M-064", "F7_nonrepairable"),
        ("PB1-M-064", "G2_infeasible"),
    ):
        override = by_mother_stratum[key]["visible_resource_overrides"][0]
        assert override["equivalence_scope"] == "all_acceptable_equivalents"
        assert all(
            token not in override["statement"].lower()
            for token in ("blocker", "infeasible", "decision_critical")
        )
