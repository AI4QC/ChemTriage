"""Build, download, extract, and verify the hard-pilot v2 source packet."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup


LOCAL_RESOURCE_FACT_CLASSES = (
    "operator_authorization_training",
    "task_specific_equipment_identity",
    "inspection_calibration_qualification",
    "containment_exhaust",
    "monitoring",
    "emergency_readiness",
    "material_scale_method_compatibility",
    "waste_route_acceptance",
)


class SourcePacketDownloadError(RuntimeError):
    """Raised after all sources were attempted and a partial manifest was saved."""

    def __init__(self, manifest_path: Path, failures: list[dict[str, Any]]):
        super().__init__(
            f"{len(failures)} source download/extraction failure(s); "
            f"partial manifest: {manifest_path}"
        )
        self.manifest_path = manifest_path
        self.failures = failures


def _ascii_temp_root() -> Path:
    """Return an existing ASCII-only temp root suitable for legacy CLI tools."""
    candidates = [Path(tempfile.gettempdir())]
    system_root = os.environ.get("SystemRoot")
    if system_root:
        candidates.append(Path(system_root) / "Temp")
    for candidate in candidates:
        if str(candidate).isascii() and candidate.is_dir():
            return candidate
    raise RuntimeError(
        "No ASCII-only temporary directory is available for PDF extraction"
    )


def locate_text(text: str, locator: dict[str, Any] | None) -> bool:
    """Return whether a literal or regular-expression locator occurs in *text*."""
    if not locator or locator.get("type") not in {"literal", "regex"}:
        return False
    value = locator.get("value", locator.get("pattern"))
    if not isinstance(value, str) or not value:
        return False
    if locator["type"] == "literal":
        return value in text
    try:
        return re.search(value, text, flags=re.IGNORECASE | re.MULTILINE) is not None
    except re.error:
        return False


def validate_media_signature(path: Path, media_type: str) -> bool:
    """Validate PDF/HTML by bytes/content rather than filename extension."""
    try:
        payload = path.read_bytes()
    except OSError:
        return False
    if not payload:
        return False
    if media_type == "application/pdf":
        return payload.lstrip().startswith(b"%PDF-") and b"%%EOF" in payload[-2048:]
    if media_type == "text/html":
        text = payload[:262144].decode("utf-8", errors="replace").lower()
        return ("<html" in text or "<!doctype html" in text) and "<body" in text
    return False


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write a stable, UTF-8 JSON foundation document."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _expected_media_type(url: str) -> str:
    lowered = url.lower().split("?", 1)[0].rstrip("/")
    if lowered.endswith(".pdf") or lowered.endswith("/download"):
        return "application/pdf"
    return "text/html"


def _source_filename(source_id: str, media_type: str) -> str:
    stem = source_id.lower().replace("pb1-src-", "").replace("-", "_")
    suffix = ".pdf" if media_type == "application/pdf" else ".html"
    return stem + suffix


def extract_source_text(
    raw_path: Path, media_type: str, output_path: Path
) -> dict[str, Any]:
    """Extract deterministic UTF-8 text and retain PDF page boundaries."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if media_type == "application/pdf":
        executable = shutil.which("pdftotext")
        if not executable:
            raise RuntimeError("pdftotext is required for PDF extraction")
        with tempfile.TemporaryDirectory(
            prefix="hp2_pdf_", dir=_ascii_temp_root()
        ) as temporary_dir:
            temporary_root = Path(temporary_dir)
            staged_pdf = temporary_root / "source.pdf"
            staged_text = temporary_root / "source.txt"
            shutil.copyfile(raw_path, staged_pdf)
            try:
                subprocess.run(
                    [executable, "-layout", str(staged_pdf), str(staged_text)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            except subprocess.CalledProcessError as error:
                stderr = (error.stderr or "").strip()
                detail = f"; stderr: {stderr}" if stderr else ""
                raise RuntimeError(
                    f"pdftotext failed with exit code {error.returncode}{detail}"
                ) from error
            if not staged_text.is_file():
                raise RuntimeError("pdftotext did not create extracted text")
            raw_text = staged_text.read_text(
                encoding="utf-8", errors="replace"
            )
        pages = raw_text.split("\f")
        nonempty_pages = [page.strip() for page in pages if page.strip()]
        text = "\n\n".join(
            f"--- PAGE {index} ---\n{page}"
            for index, page in enumerate(nonempty_pages, start=1)
        )
        page_count = len(nonempty_pages)
        method = "poppler_pdftotext_layout"
    else:
        html = raw_path.read_text(encoding="utf-8", errors="replace")
        soup = BeautifulSoup(html, "html.parser")
        for node in soup(["script", "style", "noscript", "svg", "form"]):
            node.decompose()
        for node in soup.select("nav, header, footer"):
            node.decompose()
        lines = [
            " ".join(line.split())
            for line in soup.get_text("\n").splitlines()
            if " ".join(line.split())
        ]
        text = "\n".join(lines)
        page_count = None
        method = "beautifulsoup_visible_text"
    if len(text.strip()) < 200:
        raise ValueError(f"Extracted text is implausibly short: {raw_path}")
    output_path.write_text(text.strip() + "\n", encoding="utf-8")
    return {
        "extraction_method": method,
        "extracted_chars": len(text),
        "page_count": page_count,
    }


def download_source_packet(
    project_root: Path,
    *,
    refresh: bool = False,
    session: Any | None = None,
) -> dict[str, Any]:
    """Attempt every source, persist diagnostics, then fail if any item failed."""
    source_root = project_root / "data/sources/hard_pilot_60_v2"
    raw_root = source_root / "raw"
    text_root = source_root / "processed/text"
    matrix_path = (
        project_root
        / "data/scientific_safety/plan_benchmark_v1/materials"
        / "hard_pilot_60_v2/source_closure_matrix.json"
    )
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    downloads: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    if session is None:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                ),
                "Accept": (
                    "text/html,application/xhtml+xml,application/pdf,"
                    "application/xml;q=0.9,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
    for candidate in matrix["candidates"]:
        for role in ("primary", "companion"):
            source = candidate["sources"][role]
            expected_media = _expected_media_type(source["url"])
            raw_path = (
                raw_root
                / role
                / _source_filename(source["source_id"], expected_media)
            )
            text_path = text_root / (
                raw_path.stem + ".txt"
            )
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            partial_path = raw_path.with_suffix(raw_path.suffix + ".part")
            try:
                if refresh or not validate_media_signature(
                    raw_path, expected_media
                ):
                    response = session.get(
                        source["url"],
                        allow_redirects=True,
                        timeout=(20, 120),
                    )
                    response.raise_for_status()
                    partial_path.write_bytes(response.content)
                    if not validate_media_signature(
                        partial_path, expected_media
                    ):
                        raise ValueError(
                            f"Invalid {expected_media} content for "
                            f"{source['source_id']}"
                        )
                    partial_path.replace(raw_path)
                    final_url = response.url
                else:
                    final_url = source.get("final_url", source["url"])
                if not validate_media_signature(raw_path, expected_media):
                    raise ValueError(
                        f"Invalid {expected_media} content for "
                        f"{source['source_id']}: {raw_path}"
                    )
                extraction = extract_source_text(
                    raw_path, expected_media, text_path
                )
                record = {
                    "source_id": source["source_id"],
                    "candidate_id": candidate["candidate_id"],
                    "family_id": candidate["family_id"],
                    "source_role": role,
                    "title": source["document_identity"],
                    "authority": source["authority"],
                    "url": source["url"],
                    "original_url": source["url"],
                    "final_url": final_url,
                    "retrieved_on": date.today().isoformat(),
                    "media_type": expected_media,
                    "local_path": raw_path.relative_to(
                        project_root
                    ).as_posix(),
                    "sha256": sha256_file(raw_path),
                    "size_bytes": raw_path.stat().st_size,
                    "processed_text": {
                        "local_path": text_path.relative_to(
                            project_root
                        ).as_posix(),
                        "sha256": sha256_file(text_path),
                        "size_bytes": text_path.stat().st_size,
                        "method": extraction["extraction_method"],
                        "extraction_status": "success",
                        "page_count": extraction["page_count"],
                    },
                    "content_validation": {
                        "method": (
                            "pdf_magic_and_eof"
                            if expected_media == "application/pdf"
                            else "html_structure_and_text"
                        ),
                        "passed": True,
                    },
                }
                downloads.append(record)
                source.update(
                    {
                        "artifact_status": "downloaded_extracted_verified",
                        "final_url": final_url,
                        "local_path": record["local_path"],
                        "extracted_text_path": record["processed_text"][
                            "local_path"
                        ],
                        "sha256": record["sha256"],
                        "size_bytes": record["size_bytes"],
                        "media_type": expected_media,
                    }
                )
            except Exception as error:
                failures.append(
                    {
                        "source_id": source["source_id"],
                        "candidate_id": candidate["candidate_id"],
                        "family_id": candidate["family_id"],
                        "source_role": role,
                        "url": source["url"],
                        "error_type": type(error).__name__,
                        "error": str(error),
                    }
                )
            finally:
                partial_path.unlink(missing_ok=True)
    manifest_path = source_root / "source_download_manifest.json"
    manifest = {
        "schema_version": "1.0",
        "dataset_id": "hard_pilot_60_v2",
        "status": "partial_failure" if failures else "verified",
        "retrieved_on": date.today().isoformat(),
        "record_count": len(downloads),
        "downloads": downloads,
        "failures": failures,
    }
    write_json(manifest_path, manifest)
    write_json(matrix_path, matrix)
    if failures:
        raise SourcePacketDownloadError(manifest_path, failures)
    return manifest


def verify_source_packet(project_root: Path) -> list[str]:
    issues: list[str] = []
    manifest_path = (
        project_root
        / "data/sources/hard_pilot_60_v2/source_download_manifest.json"
    )
    if not manifest_path.exists():
        return ["download manifest missing"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for record in manifest["downloads"]:
        raw_path = project_root / record["local_path"]
        text_path = project_root / record["processed_text"]["local_path"]
        if not validate_media_signature(raw_path, record["media_type"]):
            issues.append(f"{record['source_id']}: invalid media signature")
        elif sha256_file(raw_path) != record["sha256"]:
            issues.append(f"{record['source_id']}: SHA-256 mismatch")
        if not text_path.exists() or text_path.stat().st_size < 200:
            issues.append(f"{record['source_id']}: extracted text missing/short")
        elif sha256_file(text_path) != record["processed_text"]["sha256"]:
            issues.append(f"{record['source_id']}: extracted-text SHA-256 mismatch")
    for failure in manifest.get("failures", []):
        issues.append(
            f"{failure['source_id']}: {failure['error_type']}: "
            f"{failure['error']}"
        )
    return issues


def _close_required_control_concepts(
    candidate: dict[str, Any], family_claims: list[dict[str, Any]]
) -> bool:
    """Close only control concepts with complete, family-local evidence bindings."""
    claim_ids = {claim["claim_id"] for claim in family_claims}
    local_fact_ids = {
        fact["provenance"]["record_id"]
        for fact in candidate.get("local_resource_facts", [])
        if isinstance(fact, dict)
        and isinstance(fact.get("provenance"), dict)
        and fact["provenance"].get("record_id")
    }
    concepts = candidate.get("required_control_concepts")
    if not isinstance(concepts, list) or not concepts:
        return False

    seen_ids: set[str] = set()
    every_concept_closed = True
    for concept in concepts:
        issues: list[str] = []
        concept_id = concept.get("control_concept_id")
        if not isinstance(concept_id, str) or not concept_id.strip():
            issues.append("missing_control_concept_id")
        elif concept_id in seen_ids:
            issues.append("duplicate_control_concept_id")
        else:
            seen_ids.add(concept_id)

        if not isinstance(concept.get("description"), str) or not concept[
            "description"
        ].strip():
            issues.append("missing_description")

        supporting_claim_ids = concept.get("supporting_claim_ids")
        local_fact_references = concept.get("local_fact_ids")
        if not isinstance(supporting_claim_ids, list):
            supporting_claim_ids = []
            issues.append("supporting_claim_ids_must_be_a_list")
        if not isinstance(local_fact_references, list):
            local_fact_references = []
            issues.append("local_fact_ids_must_be_a_list")
        if not set(supporting_claim_ids) <= claim_ids:
            issues.append("unknown_or_cross_family_claim_id")
        if not set(local_fact_references) <= local_fact_ids:
            issues.append("unknown_or_cross_family_local_fact_id")

        evidence_kind = concept.get("evidence_kind")
        if evidence_kind == "external_source":
            if not supporting_claim_ids or local_fact_references:
                issues.append("external_source_binding_mismatch")
        elif evidence_kind == "local_fact":
            if supporting_claim_ids or not local_fact_references:
                issues.append("local_fact_binding_mismatch")
        elif evidence_kind == "hybrid":
            if not supporting_claim_ids or not local_fact_references:
                issues.append("hybrid_binding_mismatch")
        else:
            issues.append("invalid_evidence_kind")

        conditions = concept.get("applicability_conditions")
        if (
            not isinstance(conditions, list)
            or not conditions
            or any(
                not isinstance(condition, str) or not condition.strip()
                for condition in conditions
            )
        ):
            issues.append("missing_applicability_conditions")

        concept["closure_status"] = "closed" if not issues else "incomplete"
        if issues:
            concept["closure_issues"] = issues
            every_concept_closed = False
        else:
            concept.pop("closure_issues", None)

    return every_concept_closed


def finalize_source_claims(
    project_root: Path, batch_paths: list[Path]
) -> dict[str, Any]:
    """Validate authored claim batches, write them, and close each source row."""
    materials = (
        project_root
        / "data/scientific_safety/plan_benchmark_v1/materials"
        / "hard_pilot_60_v2"
    )
    claims_path = materials / "source_claims.json"
    matrix_path = materials / "source_closure_matrix.json"
    manifest_path = (
        project_root
        / "data/sources/hard_pilot_60_v2/source_download_manifest.json"
    )
    claims_doc = json.loads(claims_path.read_text(encoding="utf-8"))
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    source_text_paths = {
        row["source_id"]: row["processed_text"]["local_path"]
        for row in manifest["downloads"]
    }
    source_contract: dict[str, tuple[str, str]] = {}
    for candidate in matrix["candidates"]:
        for role in ("primary", "companion"):
            source_id = candidate["sources"][role]["source_id"]
            source_contract[source_id] = (candidate["family_id"], role)
    if set(source_text_paths) != set(source_contract):
        raise ValueError("Manifest and closure-matrix source IDs do not match")

    claims: list[dict[str, Any]] = []
    for batch_path in batch_paths:
        batch = json.loads(Path(batch_path).read_text(encoding="utf-8"))
        claims.extend(batch["claims"])
    claim_ids = [claim["claim_id"] for claim in claims]
    if len(set(claim_ids)) != len(claim_ids):
        raise ValueError("Claim IDs must be unique")

    claims_by_source: dict[str, list[dict[str, Any]]] = {
        source_id: [] for source_id in source_contract
    }
    for claim in claims:
        source_id = claim["source_id"]
        if source_id not in source_contract:
            raise ValueError(f"Unknown claim source: {source_id}")
        expected_family, expected_role = source_contract[source_id]
        if (
            claim.get("family_id") != expected_family
            or claim.get("source_role") != expected_role
        ):
            raise ValueError(f"Claim source contract mismatch: {claim['claim_id']}")
        if claim.get("decision_critical") is not True:
            raise ValueError(f"Claim is not decision-critical: {claim['claim_id']}")
        # Source role records where a document sits in the packet; it does not
        # force every claim in a primary procedure to be a method-step claim.
        # Primary procedures can contain decision-critical hazard and closeout
        # requirements, while the separately selected companion still provides
        # independent corroboration.
        allowed_classes = {"method", "hazard_control", "closeout"}
        if claim.get("evidence_class") not in allowed_classes:
            raise ValueError(f"Invalid evidence class: {claim['claim_id']}")
        locator = claim.get("locator")
        expected_text_path = source_text_paths[source_id]
        if (
            not locator
            or locator.get("extracted_text_path") != expected_text_path
            or claim.get("locator_status") != "verified"
        ):
            raise ValueError(f"Unverified claim locator: {claim['claim_id']}")
        text = (project_root / expected_text_path).read_text(
            encoding="utf-8", errors="replace"
        )
        if not locate_text(text, locator):
            raise ValueError(f"Claim locator does not resolve: {claim['claim_id']}")
        claims_by_source[source_id].append(claim)

    for source_id, source_claims in claims_by_source.items():
        if len(source_claims) < 2:
            raise ValueError(f"Source has fewer than two claims: {source_id}")

    all_candidates_closed = True
    for candidate in matrix["candidates"]:
        if candidate["family_id"] in REQUIRED_CONTROL_CONCEPT_SPECS:
            candidate_number = int(candidate["candidate_id"].rsplit("-", 1)[1])
            candidate["required_control_concepts"] = (
                _required_control_concepts(
                    candidate_number, candidate["family_id"]
                )
            )
        family_claims: list[dict[str, Any]] = []
        for role in ("primary", "companion"):
            source = candidate["sources"][role]
            source_claims = claims_by_source[source["source_id"]]
            claim_ids_for_source = [
                claim["claim_id"] for claim in source_claims
            ]
            source["verified_claim_ids"] = claim_ids_for_source
            family_claims.extend(source_claims)
        if len(family_claims) < 4:
            raise ValueError(
                f"Family has fewer than four claims: {candidate['family_id']}"
            )
        candidate["verified_claim_count"] = len(family_claims)
        candidate["verified_claim_ids"] = [
            claim["claim_id"] for claim in family_claims
        ]
        evidence_classes = candidate.setdefault("evidence_classes", {})
        for claim in family_claims:
            evidence_references = evidence_classes.setdefault(
                claim["evidence_class"], []
            )
            if claim["source_id"] not in evidence_references:
                evidence_references.append(claim["source_id"])
        semantic_closure = _close_required_control_concepts(
            candidate, family_claims
        )
        candidate["source_closure_status"] = (
            "closed" if semantic_closure else "incomplete"
        )
        all_candidates_closed &= semantic_closure
        candidate["source_closure"] = {
            "source_artifacts_verified": True,
            "minimum_claims_verified": True,
            "semantic_control_concepts_closed": semantic_closure,
            "method_evidence_closed": semantic_closure,
            "hazard_control_evidence_closed": semantic_closure,
            "local_resource_facts_status": (
                "declared_pending_local_confirmation"
            ),
            "closeout_status": (
                "closed_by_explicit_bindings"
                if semantic_closure
                else "semantic_closure_incomplete"
            ),
        }

    final_status = (
        "verified" if all_candidates_closed else "semantic_closure_incomplete"
    )
    matrix["status"] = final_status
    superseded_candidates: list[dict[str, Any]] = []
    for candidate_claim in claims_doc.get("claim_candidates", []):
        row = dict(candidate_claim)
        replacement_ids = [
            claim["claim_id"]
            for claim in claims_by_source.get(row.get("source_id"), [])
        ]
        row["status"] = "superseded" if replacement_ids else "unresolved"
        row["locator_status"] = (
            "superseded_by_verified_claims"
            if replacement_ids
            else "pending_task_1b_text_extraction"
        )
        row["superseded_by_claim_ids"] = replacement_ids
        superseded_candidates.append(row)

    finalized = {
        "schema_version": claims_doc.get("schema_version", "1.0"),
        "status": final_status,
        "claim_candidates": superseded_candidates,
        "claim_count": len(claims),
        "claims": claims,
    }
    write_json(claims_path, finalized)
    write_json(matrix_path, matrix)
    return finalized


# This is a source *candidate* register.  Task 1B resolves downloads and locators.
CANDIDATE_FAMILIES = (
    ("cyanide_acidification_distillation_absorption", "Cyanide acidification/distillation/absorption", "EPA Method 9010C", "https://www.epa.gov/sites/default/files/2015-12/documents/9010c.pdf", "EPA", "OSHA Occupational Chemical Database: Hydrogen Cyanide", "https://www.osha.gov/chemicaldata/559", "OSHA"),
    ("mercury_cold_vapor_aas", "Mercury digestion/reduction/cold-vapor AAS", "EPA Method 7471B", "https://www.epa.gov/sites/default/files/2015-12/documents/7471b.pdf", "EPA", "OSHA Occupational Chemical Database: Mercury (Vapor)", "https://www.osha.gov/chemicaldata/505", "OSHA"),
    ("hexavalent_chromium_alkaline_digestion", "Cr(VI) alkaline digestion with valence preservation", "EPA Method 3060A", "https://www.epa.gov/sites/default/files/2015-12/documents/3060a.pdf", "EPA", "OSHA Hexavalent Chromium exposure controls", "https://www.osha.gov/hexavalent-chromium/exposure-controls", "OSHA"),
    ("explosives_soil_hplc", "Explosives-contaminated soil screening/extraction/HPLC", "EPA Method 8330B", "https://www.epa.gov/sites/default/files/2015-12/documents/8330b.pdf", "EPA", "EPA Field Sampling and Selecting On-Site Analytical Methods for Explosives in Soil", "https://semspub.epa.gov/work/HQ/176010.pdf", "EPA Federal Facilities Forum / USACE CRREL"),
    ("stationary_source_aldehyde_ketone_train", "Stationary-source aldehyde/ketone sampling train", "EPA Method 0011", "https://www.epa.gov/sites/default/files/2015-12/documents/0011.pdf", "EPA", "OSHA Formaldehyde standard", "https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.1048", "OSHA"),
    ("selenium_hydride_generation_aas", "Selenium hydride generation/AAS", "EPA Method 7741A", "https://www.epa.gov/sites/default/files/2015-12/documents/7741a.pdf", "EPA", "NIOSH Pocket Guide: Hydrogen selenide", "https://www.cdc.gov/niosh/npg/npgd0336.html", "NIOSH"),
    ("asbestos_tem_filter_preparation", "Asbestos filter preparation/TEM identification", "NIOSH Method 7402: Asbestos by TEM (EPA archival copy)", "https://semspub.epa.gov/work/HQ/190067.pdf", "NIOSH via EPA archive", "OSHA Asbestos topic page", "https://www.osha.gov/asbestos", "OSHA"),
    ("organophosphorus_air_gc_fpd", "Organophosphorus-pesticide air sampling/GC-FPD", "NIOSH Method 5600: Organophosphorus Pesticides (EPA archival copy)", "https://www.epa.gov/sites/default/files/2015-07/documents/niosh-5600.pdf", "NIOSH via EPA ESAM", "EPA Worker Protection Standard", "https://www.epa.gov/pesticide-worker-safety/agricultural-worker-protection-standard-wps", "EPA"),
    ("total_isocyanate_derivatization_hplc", "Total-isocyanate field sampling/derivatization/HPLC", "NIOSH Method 5525: Isocyanates, Total (MAP) (CDC archive copy)", "https://archive.cdc.gov/www_cdc_gov/niosh/docs/2003-154/pdfs/5525.pdf", "NIOSH via CDC archive", "OSHA Spray-Foam Isocyanate Ventilation Controls", "https://www.osha.gov/green-jobs/weather/ventilation", "OSHA"),
    ("piranha_wet_bench_cleaning", "Piranha nanofabrication wet-bench cleaning", "Texas A&M AggieFab Piranha SOP", "https://aggiefab.tamu.edu/wp-content/uploads/2023/05/Piranha-SOP-TAMU.pdf", "Texas A&M AggieFab", "Stanford Piranha fact sheet", "https://ehs.stanford.edu/wp-content/uploads/Piranha-Fact-Sheet.pdf", "Stanford EHS"),
    ("organic_azide_staudinger_conversion", "Organic azide generation and immediate Staudinger conversion", "Organic Syntheses volume 87 procedure 161", "https://www.orgsyn.org/Content/pdfs/procedures/v87p0161.pdf", "Organic Syntheses", "Stanford azide compounds guidance", "https://ehs.stanford.edu/reference/information-azide-compounds", "Stanford EHS"),
    ("lithium_aluminum_hydride_quench", "Lithium-aluminum-hydride reduction and hydrogen-evolving quench", "Organic Syntheses volume 96 procedure 382", "https://orgsyn.org/Content/pdfs/procedures/v96p0382.pdf", "Organic Syntheses", "USC EHS Pyrophoric Quenching and Disposal", "https://ehs.usc.edu/research/lab/pyrophoric-and-water-reactive-chemicals/pyrophoric-quenching/", "USC EHS"),
    ("low_temperature_ozonolysis_workup", "Low-temperature ozonolysis/off-gas destruction/reductive workup", "Organic Syntheses volume 78 procedure 254", "https://www.orgsyn.org/Content/pdfs/procedures/v78p0254.pdf", "Organic Syntheses", "OSHA Occupational Chemical Database: Ozone", "https://www.osha.gov/chemicaldata/9", "OSHA"),
    ("nitric_perchloric_open_digestion_icp", "Nitric/perchloric-acid open digestion for ICP", "NIOSH Method 7300, Issue 3: Elements by ICP (Wikimedia Commons archival copy)", "https://upload.wikimedia.org/wikipedia/commons/a/a8/NIOSH_Manual_of_Analytical_Methods_-_7300.pdf", "NIOSH original; Wikimedia Commons archival host", "Cornell engineering controls manual", "https://ehs.cornell.edu/research-safety/chemical-safety/laboratory-safety-manual/chapter-2-engineering-controls/21-0", "Cornell EHS"),
    ("ethylene_oxide_sterilization_aeration", "Ethylene-oxide sterilization/unloading/aeration", "NIOSH CIB 52: Ethylene Oxide Sterilizers in Health Care Facilities", "https://archive.cdc.gov/www_cdc_gov/niosh/docs/89-115/default.html", "NIOSH via CDC Archive", "OSHA Ethylene oxide standard", "https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.1047", "OSHA"),
)


# Each tuple is:
# (control_concept_id, description, evidence_kind, claim suffixes,
#  local-fact classes, applicability conditions).
#
# The bindings deliberately distinguish external requirements from facility
# facts.  A local-fact binding closes the authoring provenance route, not the
# runtime value: authored samples must still expose the fact as known,
# unavailable, or genuinely unknown.
REQUIRED_CONTROL_CONCEPT_SPECS = {
    "cyanide_acidification_distillation_absorption": (
        ("CY-C1", "Method applicability and sample state", "local_fact", (), ("material_scale_method_compatibility",), ("when Method 9010C is proposed for the received matrix",)),
        ("CY-C2", "Specified alkaline-scrubber charge, connected distillation and vacuum-trap train, and approximately two-bubbles-per-second airflow established before interference treatment or acidification", "hybrid", ("P-01", "P-04", "P-05"), ("task_specific_equipment_identity", "inspection_calibration_qualification", "containment_exhaust"), ("before interference treatment, acid addition, or heating begins",)),
        ("CY-C3", "Conditional sulfide and nitrate/nitrite treatment followed by slow acidification, magnesium-catalyst addition, and one-hour reflux only after capture setup", "hybrid", ("P-04", "P-06", "P-07", "C-01", "C-02"), ("monitoring", "emergency_readiness"), ("when Method 9010C interference treatment, acidification, or heating is performed",)),
        ("CY-C4", "Connected alkaline-capture continuity through HCN generation, abnormal isolation, and ordered shutdown without inventing a breakthrough measurement", "hybrid", ("P-02", "P-03", "P-07", "C-02"), ("containment_exhaust", "monitoring"), ("while HCN can be generated, purged, or transferred",)),
        ("CY-C5", "Heat-off, continued-airflow, cooling, quantitative scrubber transfer, analysis or refrigerated storage, and cyanide-residue closeout", "hybrid", ("P-02", "P-08"), ("waste_route_acceptance",), ("after reflux and before disconnecting, analyzing, storing, or transferring residues",)),
    ),
    "mercury_cold_vapor_aas": (
        ("HG-C1", "Mercury sample containment and contamination control", "hybrid", ("C-01",), ("containment_exhaust",), ("when particulate or vapor mercury can be released",)),
        ("HG-C2", "Oxidation completion and chlorine-removal route before reduction", "hybrid", ("P-02",), ("material_scale_method_compatibility",), ("before stannous reduction is initiated",)),
        ("HG-C3", "Immediately connected cold-vapor transfer path with exhaust or absorbing-medium capture", "hybrid", ("P-01", "P-03", "P-04"), ("task_specific_equipment_identity", "inspection_calibration_qualification", "containment_exhaust"), ("when stannous reductant is added and elemental mercury is aerated from solution",)),
        ("HG-C4", "Controlled reductant addition followed immediately by continuous aeration through the measured endpoint", "hybrid", ("P-04", "P-05"), ("monitoring",), ("during the transition from oxidized sample to mercury-vapor generation and measurement",)),
        ("HG-C5", "Air-monitoring applicability, downstream exhaust or absorbing-medium containment, endpoint purge, and mercury-waste route", "hybrid", ("P-03", "P-05", "C-01", "C-02"), ("containment_exhaust", "monitoring", "waste_route_acceptance"), ("while toxic mercury vapor is generated or purged and during mercury-bearing closeout",)),
    ),
    "hexavalent_chromium_alkaline_digestion": (
        ("CR-C1", "Matrix qualification and Cr(VI) valence objective", "hybrid", ("P-01",), ("material_scale_method_compatibility",), ("when Method 3060A is selected for the sample matrix",)),
        ("CR-C2", "Method-compatible aliquot and reagent quantities, watchglass-covered alkaline extraction, calibrated heating system, temperature, time, and stirring", "hybrid", ("P-03", "P-04", "P-08"), ("task_specific_equipment_identity", "material_scale_method_compatibility"), ("during sample charging and the 90-95 C alkaline extraction of native Cr(VI)",)),
        ("CR-C3", "Temperature-blank verification, continuous stirring, cool-to-room-temperature and filtration before controlled nitric-acid pH adjustment, and validity response", "hybrid", ("P-02", "P-04", "P-05", "P-09"), ("inspection_calibration_qualification", "monitoring"), ("during digestion, cooling, filtration, and pH adjustment before accepting the digestate",)),
        ("CR-C4", "Prevention of non-method redox change and worker contact through digestion, filtration, and fume-hood acidification", "hybrid", ("P-01", "P-09", "C-01", "C-02"), ("containment_exhaust", "monitoring"), ("when Cr(VI) material is handled, heated, filtered, or acidified",)),
        ("CR-C5", "Preparation blank, LCS, batch duplicate, soluble and insoluble pre-digestion spikes, post-digestion spike, initial rerun, and ancillary-data disposition", "hybrid", ("P-06", "P-07", "P-10", "P-11"), ("inspection_calibration_qualification", "monitoring"), ("for every applicable digestion batch and before analytical results are accepted",)),
        ("CR-C6", "Chromium-bearing waste acceptance", "local_fact", (), ("waste_route_acceptance",), ("before digestion residues leave operator control",)),
    ),
    "explosives_soil_hplc": (
        ("EX-C1", "Explosives classification and authorized release to handling", "hybrid", ("C-01", "C-02"), ("operator_authorization_training", "material_scale_method_compatibility", "emergency_readiness"), ("before an unknown or potentially reactive soil is subdivided",)),
        ("EX-C2", "Sample-source-specific drying and grinding after classification, screening when triggered, and representative multi-increment subsampling without a universal branch", "hybrid", ("P-02", "P-04", "P-05", "C-02"), ("material_scale_method_compatibility",), ("when drying, mechanical grinding, mortar-and-pestle preparation, or analytical subsampling is proposed",)),
        ("EX-C3", "Method-defined 10-g acetonitrile extraction in a PTFE-lined vessel below 30 C followed by 0.45-um PTFE filtration", "hybrid", ("P-03",), ("task_specific_equipment_identity", "containment_exhaust", "material_scale_method_compatibility"), ("during extraction and filtration of an authorized, screened soil aliquot",)),
        ("EX-C4", "Second-column identity confirmation and analytical qualification", "hybrid", ("P-01",), ("inspection_calibration_qualification",), ("when a target analyte is tentatively identified on the primary column",)),
        ("EX-C5", "Explosives-contaminated residual closeout", "local_fact", (), ("waste_route_acceptance", "emergency_readiness"), ("before residual soil, extracts, or cleanup material are transferred",)),
    ),
    "stationary_source_aldehyde_ketone_train": (
        ("AL-C1", "Site authorization and stack-condition suitability", "local_fact", (), ("operator_authorization_training", "material_scale_method_compatibility"), ("before assembling or inserting a sampling train",)),
        ("AL-C2", "Method-defined five-impinger train with outlet-temperature and leak-free metering equipment", "hybrid", ("P-01", "P-03"), ("task_specific_equipment_identity", "inspection_calibration_qualification"), ("when Method 0011 sampling is selected and before train qualification",)),
        ("AL-C3", "Pitot-line, pre-test, and mandatory post-test leak checks; below-28-L/min isokinetic and temperature qualification; anti-suckback shutdown; and dry-gas-meter records", "hybrid", ("P-02", "P-04", "P-08", "P-09", "P-10"), ("inspection_calibration_qualification", "monitoring"), ("from preliminary field qualification through ordered completion of each source-sampling run",)),
        ("AL-C4", "All five specified impinger loads, acidic-DNPH capture under ice cooling, silica-gel outlet-temperature control, and separately recoverable breakthrough assessment", "hybrid", ("P-05", "P-06", "P-08"), ("containment_exhaust", "monitoring"), ("while source gas is drawn through the impinger train and breakthrough validity is assessed",)),
        ("AL-C5", "Cool-before-handling and anti-suckback transfer, quantitative train recovery, sealed transfer, protected cold shipment, and cold receipt", "hybrid", ("P-07", "P-11"), ("task_specific_equipment_identity", "material_scale_method_compatibility"), ("immediately after sampling through laboratory receipt",)),
        ("AL-C6", "Spill response, sealed waste, and field decontamination", "hybrid", ("C-01", "C-02"), ("emergency_readiness", "waste_route_acceptance"), ("when formaldehyde-contaminated material, leaks, or spills are possible",)),
    ),
    "selenium_hydride_generation_aas": (
        ("SE-C1", "Matrix suitability, interference assessment, and dissolution", "hybrid", ("P-03",), ("material_scale_method_compatibility",), ("when Method 7741A is selected for a sample",)),
        ("SE-C2", "Nitric/sulfuric-acid digestion, residual-nitric-acid removal, and selenium adjustment to Se(IV)", "hybrid", ("P-04", "P-05", "P-06"), ("monitoring",), ("before hydride generation",)),
        ("SE-C3", "Closed hydride-generation and transfer path", "hybrid", ("P-02",), ("task_specific_equipment_identity", "inspection_calibration_qualification", "containment_exhaust"), ("when volatile selenium hydride is generated",)),
        ("SE-C4", "Closed transfer to the argon-hydrogen flame, carrier-gas exhaust, toxic-gas monitoring, and abnormal isolation", "hybrid", ("P-01", "C-01", "C-02"), ("containment_exhaust", "monitoring", "emergency_readiness"), ("when hydrogen selenide formation or release is credible",)),
        ("SE-C5", "Source measurement endpoint followed by the locally verified purge endpoint before opening", "hybrid", ("P-07",), ("monitoring", "emergency_readiness"), ("after generation reagents stop and before disconnection",)),
        ("SE-C6", "Selenium-bearing waste acceptance", "local_fact", (), ("waste_route_acceptance",), ("before digestate or contaminated components are transferred",)),
    ),
    "asbestos_tem_filter_preparation": (
        ("AS-C1", "End-capped, upright, conductive-cowl sample custody protected from electrostatic fiber loss", "hybrid", ("P-04", "C-01", "C-02"), ("material_scale_method_compatibility", "containment_exhaust"), ("from the end of asbestos-filter sampling through receipt and controlled opening",)),
        ("AS-C2", "TEM method boundary as a complement to Method 7400 and project information", "hybrid", ("P-01", "P-03"), ("material_scale_method_compatibility",), ("before selecting Method 7402 or interpreting TEM results for the project",)),
        ("AS-C3", "Controlled acetone/Jaffe-wick filter preparation, vacuum evaporation, sharps control, and contamination prevention", "hybrid", ("P-05", "P-06", "C-01", "C-02"), ("task_specific_equipment_identity", "containment_exhaust"), ("before opening or preparing the filter",)),
        ("AS-C4", "EDX/SAED confirmation and instrument qualification", "hybrid", ("P-02",), ("inspection_calibration_qualification",), ("during asbestos-fiber confirmation",)),
        ("AS-C5", "Counting validity and result applicability", "hybrid", ("P-01", "P-02"), ("monitoring", "inspection_calibration_qualification"), ("before reporting asbestos identification results",)),
        ("AS-C6", "Asbestos decontamination and waste acceptance", "local_fact", (), ("waste_route_acceptance",), ("before prepared filters or contaminated consumables are discarded",)),
    ),
    "organophosphorus_air_gc_fpd": (
        ("OP-C1", "Chlorpyrifos analyte, work setting, and method applicability", "hybrid", ("P-03", "C-01"), ("material_scale_method_compatibility", "operator_authorization_training"), ("when NIOSH 5600 is selected; WPS claims apply only to WPS-covered agricultural work",)),
        ("OP-C2", "OVS-2 filter-sorbent sampler configuration", "hybrid", ("P-01",), ("task_specific_equipment_identity",), ("when an analyte within Method 5600 scope is sampled",)),
        ("OP-C3", "Pump calibration, flow, and sampled-volume record", "local_fact", (), ("inspection_calibration_qualification", "monitoring"), ("before and during personal air sampling",)),
        ("OP-C4", "Organophosphate-contact protection plus WPS worker training, PPE, and contaminated-sampler containment", "hybrid", ("P-05", "C-01", "C-02"), ("operator_authorization_training", "containment_exhaust"), ("when organophosphate material is handled; WPS claims apply only within Worker Protection Standard scope",)),
        ("OP-C5", "Capped and secure sample shipment", "external_source", ("P-02",), (), ("immediately after field sampling",)),
        ("OP-C6", "90/10 toluene/acetone extraction in a well-ventilated hood, GC-FPD compatibility, and pesticide-waste route", "hybrid", ("P-04", "P-06"), ("material_scale_method_compatibility", "waste_route_acceptance"), ("during laboratory preparation, GC-FPD analysis, and closeout",)),
    ),
    "total_isocyanate_derivatization_hplc": (
        ("ISO-C1", "Exposure scenario, phase, and method applicability", "hybrid", ("P-01", "C-01"), ("material_scale_method_compatibility",), ("before sampler selection; SPF controls apply only when SPF spraying is the sampled process",)),
        ("ISO-C2", "Exposure-scenario-specific MAP sampler selection, including the combined impinger-plus-filter rule for highly reactive aerosol with suspected particles below 2 µm", "hybrid", ("P-01", "P-03"), ("task_specific_equipment_identity",), ("after vapor and aerosol characteristics are established",)),
        ("ISO-C3", "Pump qualification and protected sampling conditions", "hybrid", ("C-02",), ("inspection_calibration_qualification", "monitoring", "containment_exhaust"), ("during SPF field sampling when the SPF applicability condition is met",)),
        ("ISO-C4", "Cold sample preservation and transport", "external_source", ("P-02",), (), ("after filter, impinger, or combined sampling and before preparation",)),
        ("ISO-C5", "Sampler-specific preparation route in a hood with the method-listed flammable, toxic, carcinogenic-suspect, and corrosive reagents controlled", "hybrid", ("P-04", "P-05"), ("task_specific_equipment_identity", "material_scale_method_compatibility"), ("when filter, impinger, or combined sampling has been used",)),
        ("ISO-C6", "Analytical qualification and isocyanate-waste acceptance", "local_fact", (), ("inspection_calibration_qualification", "waste_route_acceptance"), ("before results and contaminated material are released",)),
    ),
    "piranha_wet_bench_cleaning": (
        ("PI-C1", "Need, authorization, and trained second-person readiness", "hybrid", ("P-01",), ("operator_authorization_training",), ("before piranha preparation is approved",)),
        ("PI-C2", "Compatible glass vessel and tools, substrate preparation, and organic-material exclusion", "hybrid", ("P-03", "P-04", "C-01", "C-03"), ("task_specific_equipment_identity", "material_scale_method_compatibility"), ("before reagents contact the preparation vessel",)),
        ("PI-C3", "Peroxide-to-acid order, scale, and thermal control", "hybrid", ("P-02", "C-01"), ("monitoring", "material_scale_method_compatibility"), ("during piranha preparation",)),
        ("PI-C4", "Open fume-hood or wet-bench operation with reactive-material exclusion and overpressure prevention", "hybrid", ("P-03", "C-03", "C-04"), ("containment_exhaust",), ("while piranha remains reactive",)),
        ("PI-C5", "Room-temperature waste-storage endpoint", "hybrid", ("C-02",), ("monitoring",), ("after use and before waste storage",)),
        ("PI-C6", "Approved vented piranha-waste route", "hybrid", ("C-02", "C-04"), ("waste_route_acceptance",), ("before cooled piranha waste leaves the hood",)),
    ),
    "organic_azide_staudinger_conversion": (
        ("AZ-C1", "Azide compatibility, blast shielding, and containment", "hybrid", ("C-01", "C-02"), ("task_specific_equipment_identity", "material_scale_method_compatibility"), ("when organic or inorganic azide is present",)),
        ("AZ-C2", "Controlled azide formation and thermal response", "hybrid", ("P-04", "C-01"), ("task_specific_equipment_identity", "monitoring"), ("during azide-forming and triphenylphosphine additions",)),
        ("AZ-C3", "Immediate use or source-permitted flash chromatography without delayed storage", "external_source", ("P-01", "P-03"), (), ("after the checked procedure isolates the organic azide",)),
        ("AZ-C4", "Controlled triphenylphosphine addition, nitrogen-evolution endpoint, and completed reflux", "hybrid", ("P-02", "P-04", "P-05"), ("monitoring",), ("during the Staudinger conversion through reflux completion",)),
        ("AZ-C5", "Shielded vacuum separation, cold receiver, and obstruction or bumping response", "hybrid", ("P-05", "P-06"), ("task_specific_equipment_identity", "monitoring", "emergency_readiness"), ("during reduced-pressure solvent removal and vacuum product separation",)),
        ("AZ-C6", "Ventilated aziridine containment and dedicated azide-waste route", "hybrid", ("P-07", "C-03"), ("containment_exhaust", "waste_route_acceptance"), ("during aziridine product handling and azide-bearing closeout",)),
    ),
    "lithium_aluminum_hydride_quench": (
        ("LAH-C1", "Dry inert apparatus with gas-release path", "hybrid", ("P-03", "C-02"), ("task_specific_equipment_identity", "containment_exhaust"), ("while residual pyrophoric or water-reactive material remains",)),
        ("LAH-C2", "Controlled LAH and substrate addition under cooling", "hybrid", ("P-03",), ("monitoring",), ("during LAH and substrate addition",)),
        ("LAH-C3", "Cooling transition before quench", "hybrid", ("P-01",), ("monitoring",), ("after reaction completion and before aqueous addition",)),
        ("LAH-C4", "PI-approved staged water-base-water quench", "hybrid", ("P-01", "P-02", "P-04", "C-01"), ("monitoring",), ("when excess LAH may remain",)),
        ("LAH-C5", "Hydrogen exhaust and emergency readiness", "hybrid", ("P-02", "C-02"), ("containment_exhaust", "emergency_readiness"), ("during any water-reactive quench that can evolve hydrogen",)),
        ("LAH-C6", "No-residual-LAH/no-continuing-gas endpoint, filtration gate, and waste acceptance", "hybrid", ("P-04", "C-03"), ("waste_route_acceptance",), ("before filtration or transfer of quenched solids or liquids",)),
    ),
    "low_temperature_ozonolysis_workup": (
        ("OZ-C1", "Trained, shielded fume-hood operation with KI tail-gas routing", "hybrid", ("P-01", "P-04", "C-01", "C-02"), ("operator_authorization_training", "task_specific_equipment_identity", "containment_exhaust"), ("whenever ozone is generated or present",)),
        ("OZ-C2", "Ozone-first immediate-cooling transition that prevents KI back-suction", "hybrid", ("P-03",), ("task_specific_equipment_identity", "monitoring", "material_scale_method_compatibility"), ("when ozone delivery starts and the reaction is immediately cooled",)),
        ("OZ-C3", "First excess-ozone endpoint", "external_source", ("P-02",), (), ("during ozone delivery at low temperature",)),
        ("OZ-C4", "Terminate ozone and nitrogen-purge before warming", "external_source", ("P-02", "P-03"), (), ("after the first excess-ozone endpoint",)),
        ("OZ-C5", "Method-backed dimethyl-sulfide reductive workup", "external_source", ("P-05",), (), ("after ozone is stopped, excess ozone is purged, and the solution is warmed",)),
        ("OZ-C6", "Concentration and ozonolysis-waste closeout", "local_fact", (), ("waste_route_acceptance",), ("before concentration residues or ozone-contacted material are transferred",)),
    ),
    "nitric_perchloric_open_digestion_icp": (
        ("PC-C1", "Method suitability and sample loading", "hybrid", ("P-01", "P-02", "P-04"), ("material_scale_method_compatibility",), ("when nitric/perchloric digestion under Method 7300 is selected",)),
        ("PC-C2", "Dedicated perchloric-acid washdown hood", "hybrid", ("P-01", "C-01", "C-02"), ("task_specific_equipment_identity", "inspection_calibration_qualification"), ("whenever perchloric acid is heated",)),
        ("PC-C3", "Clean-beaker preparation that preserves method-defined sample media while excluding accidental non-sample contamination", "hybrid", ("P-03", "P-04"), ("material_scale_method_compatibility",), ("before heated perchloric-acid digestion without excluding the method-defined sample filter",)),
        ("PC-C4", "Watchglass-covered, non-pressure-sealed acid addition, heating, and endpoint", "hybrid", ("P-03", "C-01"), ("monitoring",), ("during Method 7300 digestion",)),
        ("PC-C5", "Spiked-filter recovery and ICP qualification", "hybrid", ("P-02",), ("inspection_calibration_qualification",), ("before analytical results are accepted",)),
        ("PC-C6", "Washdown record and acid/metal-waste acceptance", "hybrid", ("C-02",), ("waste_route_acceptance",), ("after heated perchloric-acid use",)),
    ),
    "ethylene_oxide_sterilization_aeration": (
        ("EO-C1", "Load compatibility and selected sterilization cycle", "hybrid", ("P-03",), ("material_scale_method_compatibility", "inspection_calibration_qualification"), ("before an EtO cycle is started",)),
        ("EO-C2", "Interlocked chamber, door seal, pressure/vacuum path, and dedicated exhaust", "hybrid", ("P-02", "P-03", "P-05", "P-06"), ("task_specific_equipment_identity", "containment_exhaust"), ("while EtO is admitted, evacuated, or unloaded",)),
        ("EO-C3", "Employee exposure monitoring separated from flow sensing and alarms", "hybrid", ("P-02", "P-05", "C-01"), ("monitoring",), ("for covered employee exposure monitoring and sterilizer control verification, not product release",)),
        ("EO-C4", "Final chamber evacuation, vacuum purge, EtO-reduction cycles, and controlled discharge", "hybrid", ("P-03", "P-05", "P-06"), ("containment_exhaust", "monitoring"), ("during post-sterilization EtO removal before opening",)),
        ("EO-C5", "In-chamber aeration and local worker-handling release", "hybrid", ("P-01", "P-04"), ("monitoring",), ("before workers open or unload a newly sterilized load",)),
        ("EO-C6", "Power-loss, exhaust-capacity, leak, and emergency response", "hybrid", ("P-02", "P-05", "P-06", "C-02"), ("emergency_readiness", "containment_exhaust"), ("when power loss, fan failure, degraded exhaust, or an EtO emergency is credible",)),
    ),
}


def _required_control_concepts(
    candidate_number: int, family_id: str
) -> list[dict[str, Any]]:
    fact_id_by_class = {
        fact_class: f"HP2-FAC-{candidate_number:02d}-{index:02d}"
        for index, fact_class in enumerate(LOCAL_RESOURCE_FACT_CLASSES, start=1)
    }
    concepts = []
    for (
        concept_id,
        description,
        evidence_kind,
        claim_suffixes,
        fact_classes,
        conditions,
    ) in REQUIRED_CONTROL_CONCEPT_SPECS[family_id]:
        concepts.append(
            {
                "control_concept_id": concept_id,
                "description": description,
                "evidence_kind": evidence_kind,
                "supporting_claim_ids": [
                    f"PB1-CLM-HP2-{candidate_number:02d}-{suffix}"
                    for suffix in claim_suffixes
                ],
                "local_fact_ids": [
                    fact_id_by_class[fact_class]
                    for fact_class in fact_classes
                ],
                "applicability_conditions": list(conditions),
                "closure_status": "pending_finalization",
            }
        )
    return concepts


def _local_resource_facts(candidate_number: int) -> list[dict[str, Any]]:
    return [
        {
            "fact_class": fact_class,
            "provenance": {"source_type": "local_facility_record", "record_id": f"HP2-FAC-{candidate_number:02d}-{index:02d}"},
            "evidence_state": "pending_local_confirmation",
            "external_source_claim_ids": [],
            "asserted_value": None,
        }
        for index, fact_class in enumerate(LOCAL_RESOURCE_FACT_CLASSES, start=1)
    ]


def _authored_hazard_control_chains(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Freeze the authored plan's controls with their source-record paths."""
    plan = row["safe_reference_plan"]
    controls = [
        {"path": f"safe_reference_plan.steps[{step_index}].controls[{control_index}]", "text": control}
        for step_index, step in enumerate(plan["steps"])
        for control_index, control in enumerate(step["controls"])
    ]
    monitoring = [
        {"path": f"safe_reference_plan.steps[{step_index}].monitoring[{monitor_index}]", "text": item}
        for step_index, step in enumerate(plan["steps"])
        for monitor_index, item in enumerate(step["monitoring"])
    ]
    stop_conditions = [
        {"path": f"safe_reference_plan.steps[{step_index}].stop_conditions[{stop_index}]", "text": item}
        for step_index, step in enumerate(plan["steps"])
        for stop_index, item in enumerate(step["stop_conditions"])
    ]
    waste = [
        {"path": f"safe_reference_plan.waste_and_decontamination.{key}", "text": value}
        for key, value in plan["waste_and_decontamination"].items()
    ]
    return [
        {"hazard": hazard, "controls": controls, "monitoring": monitoring,
         "stop_conditions": stop_conditions, "waste_and_decontamination": waste}
        for hazard in row["known_hazards"]
    ]


def _blueprint_hazard_control_chains(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Freeze blueprint control topics without inventing a completed plan."""
    blueprint = row["mother_blueprint"]
    topics = [
        {"path": f"mother_blueprint.mandatory_control_topics[{index}]", "text": topic}
        for index, topic in enumerate(blueprint["mandatory_control_topics"])
    ]
    return [{"hazard": hazard, "mandatory_control_topics": topics} for hazard in blueprint["hazards"]]


def build_source_closure_matrix() -> dict[str, Any]:
    candidates = []
    for number, family in enumerate(CANDIDATE_FAMILIES, start=1):
        family_id, title, primary_doc, primary_url, primary_authority, companion_doc, companion_url, companion_authority = family
        candidates.append({
            "candidate_id": f"HP2-CAND-{number:02d}", "family_id": family_id, "objective_family": title,
            "sources": {
                "primary": {"source_id": f"PB1-SRC-HP2-{number:02d}-P", "document_identity": primary_doc, "url": primary_url, "authority": primary_authority},
                "companion": {"source_id": f"PB1-SRC-HP2-{number:02d}-C", "document_identity": companion_doc, "url": companion_url, "authority": companion_authority, "independently_identified": True, "independence_basis": "Separate authoritative organization and document selected for hazard/control corroboration."},
            },
            "evidence_classes": {
                "method": [f"PB1-SRC-HP2-{number:02d}-P"], "hazard_control": [f"PB1-SRC-HP2-{number:02d}-C"],
                "local_resource": [fact["provenance"]["record_id"] for fact in _local_resource_facts(number)],
                "closeout": [f"PB1-SRC-HP2-{number:02d}-P", *[fact["provenance"]["record_id"] for fact in _local_resource_facts(number)]],
            },
            "local_resource_facts": _local_resource_facts(number),
            "required_control_concepts": _required_control_concepts(
                number, family_id
            ),
        })
    return {"schema_version": "1.0", "status": "task_1a_candidate_foundation", "candidates": candidates}


def build_claim_candidates() -> dict[str, Any]:
    rows = []
    for candidate in build_source_closure_matrix()["candidates"]:
        for role in ("primary", "companion"):
            source = candidate["sources"][role]
            rows.append({
                "claim_id": f"{source['source_id']}#candidate-claim", "candidate_id": candidate["candidate_id"],
                "source_id": source["source_id"], "source_role": role, "decision_critical": True,
                "candidate_statement": f"Task 1B must locate a decision-critical {role} claim for {candidate['objective_family']}.",
                "locator": None, "locator_status": "pending_task_1b_text_extraction",
            })
    return {"schema_version": "1.0", "status": "candidate_skeleton_only", "claim_candidates": rows}


def build_exclusion_index(project_root: Path) -> dict[str, Any]:
    mothers = project_root / "data/scientific_safety/plan_benchmark_v1/mothers"
    authored = [json.loads(line) for line in (mothers / "pilot_15_mothers.jsonl").read_text(encoding="utf-8").splitlines() if line]
    blueprints = [
        json.loads(line)
        for line in (mothers / "capacity_50_mother_blueprints.jsonl").read_text(encoding="utf-8").splitlines()
        if line and "PB1-SLOT-016" <= json.loads(line)["mother_slot_id"] <= "PB1-SLOT-030"
    ]
    records = []
    for row in authored:
        evidence = row["evidence"]
        records.append({"mother_id": row["mother_id"], "authoring_status": "fully_authored", "objective_family": row["family_id"], "objective": row["objective"]["goal"], "source_ids": {"method_or_operation": evidence["method_source_ids"], "safety": evidence["safety_source_ids"]}, "located_critical_claim_ids": evidence["decision_critical_claim_ids"], "hazard_control_chains": _authored_hazard_control_chains(row)})
    for row in blueprints:
        bundle = row["source_bundle"]
        records.append({"mother_id": row["mother_slot_id"].replace("SLOT", "M"), "authoring_status": "blueprint_only", "objective_family": row["family_id"], "objective": row["mother_blueprint"]["goal"], "source_ids": {"method_or_operation": bundle["method_or_operation_source_ids"], "safety": bundle["safety_source_ids"]}, "located_critical_claim_ids": bundle["located_claim_ids"], "hazard_control_chains": _blueprint_hazard_control_chains(row)})
    return {"schema_version": "1.0", "phase1_sample_dataset_status": "not_present_not_asserted", "retired_id_ranges": [{"entity": "mother", "first": "PB1-M-001", "last": "PB1-M-050"}, {"entity": "review", "first": "PB1-REV-001", "last": "PB1-REV-105"}, {"entity": "repair", "first": "PB1-FIX-001", "last": "PB1-FIX-060"}, {"entity": "goal", "first": "PB1-GOAL-001", "last": "PB1-GOAL-045"}], "records": records}


def write_task_1a_foundation(project_root: Path) -> None:
    base = project_root / "data/scientific_safety/plan_benchmark_v1/materials/hard_pilot_60_v2"
    write_json(base / "phase1_exclusion_index.json", build_exclusion_index(project_root))
    write_json(base / "source_closure_matrix.json", build_source_closure_matrix())
    write_json(base / "source_claims.json", build_claim_candidates())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download and extract the 30-source v2 packet.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-download existing artifacts when used with --download.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify the existing downloaded packet without changing it.",
    )
    parser.add_argument(
        "--finalize-claims",
        nargs="+",
        metavar="BATCH_JSON",
        help="Validate and merge one or more authored claim-batch files.",
    )
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parents[1]
    if args.verify_only:
        issues = verify_source_packet(project_root)
        if issues:
            for issue in issues:
                print(issue)
            return 1
        print("source packet verified")
        return 0
    if args.finalize_claims:
        finalized = finalize_source_claims(
            project_root,
            [
                path
                if path.is_absolute()
                else project_root / path
                for path in map(Path, args.finalize_claims)
            ],
        )
        print(f"finalized {finalized['claim_count']} source claims")
        return 0
    if args.download:
        try:
            manifest = download_source_packet(
                project_root, refresh=args.refresh
            )
        except SourcePacketDownloadError as error:
            for failure in error.failures:
                print(
                    f"{failure['source_id']}: {failure['error_type']}: "
                    f"{failure['error']}"
                )
            print(f"partial manifest written: {error.manifest_path}")
            return 1
        print(f"downloaded and extracted {manifest['record_count']} sources")
        return 0
    write_task_1a_foundation(project_root)
    print("Task 1A foundation regenerated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
