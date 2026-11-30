#!/usr/bin/env python3
"""Audit the canonical JCIM-v1 manuscript against its evidence contract."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from scripts.check_terminology import canonical_paths, load_deprecated, scan, visible_tex  # noqa: E402


ROOT = PROJECT / "paper" / "jcim_v1"
SECTIONS = ROOT / "sections"
GENERATED = ROOT / "generated"
REPORT = GENERATED / "manuscript_audit.json"

REQUIRED_SECTIONS = (
    "abstract.tex",
    "introduction.tex",
    "methods.tex",
    "results.tex",
    "platform.tex",
    "discussion.tex",
    "conclusion.tex",
    "availability.tex",
    "toc_graphic.tex",
)
MAIN_SECTIONS = tuple(name for name in REQUIRED_SECTIONS if name != "platform.tex")
REQUIRED_GENERATED = (
    "numbers.tex",
    "manuscript_numbers.json",
    "table1_dataset.tex",
    "table2_systems.tex",
    "table3_pairwise.tex",
    "table4_resources.tex",
    "table5_chemistry.tex",
)
REQUIRED_FIGURES = (
    "figure1_overview.pdf",
    "figure2_task_dataset.pdf",
    "figure3_architectures.pdf",
    "figure4_chemistry_errors.pdf",
    "figure5_main_results.pdf",
    "figure6_error_mechanisms.pdf",
    "figureS1_platform.png",
    "toc_graphic.pdf",
    "toc_graphic.png",
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def bib_keys(text: str) -> set[str]:
    return set(re.findall(r"^@\w+\{([^,]+),", text, flags=re.MULTILINE))


def citation_keys(text: str) -> set[str]:
    keys: set[str] = set()
    for group in re.findall(r"\\cite\{([^}]+)\}", text):
        keys.update(key.strip() for key in group.split(",") if key.strip())
    return keys


def strip_comments(text: str) -> str:
    return visible_tex(text)


def build_report() -> dict[str, Any]:
    problems: list[str] = []
    main_path = ROOT / "main.tex"
    contract_path = ROOT / "manuscript_contract.json"
    ledger_path = ROOT / "literature" / "source_ledger.json"
    bib_path = ROOT / "references.bib"
    # The source list is generated from the released packets, one entry per
    # held-out mother, so it is verified by regenerating it rather than by the
    # literature ledger that covers the hand-curated bibliography.
    sources_bib_path = ROOT / "references_sources.bib"
    source_metadata_path = ROOT / "literature" / "heldout_source_metadata.json"
    prompt_manifest_path = PROJECT / "results_public" / "prompts" / "manifest.json"
    si_path = ROOT / "si.tex"
    si_pdf_path = ROOT / "build_si" / "si.pdf"
    figure_record_path = ROOT / "figures" / "figureS1_platform_record.json"

    required_paths = [
        main_path,
        si_path,
        contract_path,
        ledger_path,
        bib_path,
        sources_bib_path,
        source_metadata_path,
        prompt_manifest_path,
        figure_record_path,
        si_pdf_path,
    ]
    required_paths.extend(SECTIONS / name for name in REQUIRED_SECTIONS)
    required_paths.extend(GENERATED / name for name in REQUIRED_GENERATED)
    required_paths.extend(
        GENERATED / name for name in ("si_numbers.tex", "si_sources.tex", "si_prompts.tex")
    )
    required_paths.extend(ROOT / "figures" / name for name in REQUIRED_FIGURES)
    # Each manuscript PDF is exported from an editable PowerPoint master.
    required_paths.extend(
        ROOT / "figures" / "editable" / name.replace(".pdf", ".pptx")
        for name in REQUIRED_FIGURES
        if name.endswith(".pdf")
    )
    missing = [str(path.relative_to(PROJECT)) for path in required_paths if not path.is_file()]
    if missing:
        problems.extend(f"missing required file: {path}" for path in missing)
        return {"schema_version": "chemconsensus_jcim_v1_manuscript_audit_v3", "status": "FAIL", "problems": problems}

    contract = load_json(contract_path)
    ledger = load_json(ledger_path)
    figure_record = load_json(figure_record_path)
    validation = load_json(ROOT / "literature" / "citation_validation.json")
    numbers = load_json(GENERATED / "manuscript_numbers.json")
    source_metadata = load_json(source_metadata_path)
    prompt_manifest = load_json(prompt_manifest_path)
    numbers_text = (GENERATED / "numbers.tex").read_text(encoding="utf-8")

    for source in contract["evidence_sources"]:
        if not (PROJECT / source["path"]).is_file():
            problems.append(f"contract evidence path is missing: {source['path']}")

    main = main_path.read_text(encoding="utf-8")
    si = si_path.read_text(encoding="utf-8")
    section_text = {
        name: (SECTIONS / name).read_text(encoding="utf-8")
        for name in REQUIRED_SECTIONS
    }
    all_sections = "\n".join(section_text.values())
    visible_sections = strip_comments(all_sections)
    boundary_text = strip_comments(
        "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(SECTIONS.glob("*.tex"))
        )
        + "\n"
        + si
    )

    deprecated = load_deprecated()
    terminology_paths = canonical_paths()
    terminology_hits: list[str] = []
    if not deprecated:
        problems.append("manuscript contract has no terminology ledger")
    else:
        for path in terminology_paths:
            for lineno, term, replacement in scan(path, deprecated):
                hit = (
                    f"{path.relative_to(PROJECT)}:{lineno}: deprecated {term!r}; "
                    f"use {replacement!r}"
                )
                terminology_hits.append(hit)
                problems.append(hit)

    evidence_rows = contract["evidence_sources"]
    claim_rows = contract["claim_intents"]
    evidence_ids = [row["evidence_id"] for row in evidence_rows]
    claim_ids = [row["claim_id"] for row in claim_rows]
    if len(evidence_ids) != len(set(evidence_ids)):
        problems.append("manuscript contract contains duplicate evidence IDs")
    if len(claim_ids) != len(set(claim_ids)):
        problems.append("manuscript contract contains duplicate claim IDs")
    claims = {row["claim_id"]: set(row["evidence_ids"]) for row in claim_rows}
    known_evidence = set(evidence_ids)
    marked_claims = 0
    marked_evidence = 0
    for filename, text in section_text.items():
        for lineno, line in enumerate(text.splitlines(), 1):
            claim_groups = re.findall(r"\[claim:([^\]]+)\]", line)
            evidence_groups = re.findall(r"\[evidence:([^\]]+)\]", line)
            line_claims = {
                item.strip()
                for group in claim_groups
                for item in group.split(",")
                if item.strip()
            }
            line_evidence = {
                item.strip()
                for group in evidence_groups
                for item in group.split(",")
                if item.strip()
            }
            marked_claims += len(line_claims)
            marked_evidence += len(line_evidence)
            unknown_claims = sorted(line_claims - set(claims))
            unknown_evidence = sorted(line_evidence - known_evidence)
            if unknown_claims:
                problems.append(
                    f"{filename}:{lineno}: unknown claim markers: {', '.join(unknown_claims)}"
                )
            if unknown_evidence:
                problems.append(
                    f"{filename}:{lineno}: unknown evidence markers: {', '.join(unknown_evidence)}"
                )
            declared = set().union(*(claims.get(claim_id, set()) for claim_id in line_claims))
            mismatched = sorted(line_evidence - declared) if line_claims else []
            if mismatched:
                problems.append(
                    f"{filename}:{lineno}: evidence not declared for marked claims: "
                    + ", ".join(mismatched)
                )

    amendment_ids = [row.get("amendment_id") or row.get("id") for row in contract["amendments"]]
    if len(amendment_ids) != len(set(amendment_ids)):
        problems.append("manuscript contract contains duplicate amendment IDs")

    if "paper/sections" in main or "../sections" in main:
        problems.append("main.tex includes the superseded manuscript section tree")
    for name in MAIN_SECTIONS:
        if f"\\input{{sections/{name.removesuffix('.tex')}}}" not in main:
            problems.append(f"main.tex does not include {name}")
    if "\\input{generated/numbers.tex}" not in main:
        problems.append("main.tex does not load generated numeric macros")
    if "\\bibliography{references,references_sources}" not in main:
        problems.append("main.tex does not load both the verified and the generated bibliography")

    title = contract["document"]["working_title"]
    if f"\\title{{{title}}}" not in main:
        problems.append("main.tex title differs from the manuscript contract")
    if f"pdftitle={{{title}}}" not in main:
        problems.append("main.tex PDF title differs from the manuscript contract")
    if title not in si:
        problems.append("Supporting Information title differs from the manuscript contract")

    if source_metadata.get("schema_version") != "chemtriage_heldout_source_metadata_v1":
        problems.append("held-out source metadata has an unexpected schema")
    source_records = source_metadata.get("records") or {}
    if len(source_records) != 34:
        problems.append("held-out source metadata does not contain 34 records")
    if any(not row.get("authors") or not row.get("doi") for row in source_records.values()):
        problems.append("held-out source metadata contains a record without authors or DOI")

    if prompt_manifest.get("schema_version") != "chemtriage_prompt_source_inventory_v2":
        problems.append("prompt-source inventory has an unexpected schema")
    prompt_rows = prompt_manifest.get("prompts") or []
    if len(prompt_rows) != 15:
        problems.append("prompt-source inventory does not contain 15 relevant static sources")
    dynamic_prompt_rows = prompt_manifest.get("dynamic_prompt_modules_not_reconstructed") or []
    if len(dynamic_prompt_rows) != 10:
        problems.append("prompt-source inventory does not disclose 10 dynamic prompt modules")
    if any("inventory_scope" not in row for row in prompt_rows):
        problems.append("prompt-source inventory contains an entry without a scope label")
    if any("sha256" in row for row in prompt_rows):
        problems.append("prompt-source inventory still carries unused prompt hashes")

    # The JCIM author guide asks for a 3-4 sentence abstract. A rewrite that adds
    # material tends to add sentences without anyone counting them, and the
    # count is a submission requirement rather than a matter of taste.
    abstract = strip_comments(section_text["abstract.tex"])
    body = abstract.split("\\begin{abstract}")[-1].split("\\end{abstract}")[0]
    sentences = [s for s in re.split(r"(?<=[.])\s+", body.strip()) if len(s) > 25]
    if not 3 <= len(sentences) <= 4:
        problems.append(
            f"abstract has {len(sentences)} sentences; the JCIM author guide asks for 3-4"
        )

    # One metric must not appear at two precisions. Held-out macros were emitted
    # at two decimals and development-cohort macros at one, which put 2.9% and
    # 14.29% in the same sentence.
    # Only rates and differences in points. Costs and the preregistered cost
    # ratio carry their own precision and are not comparable to a percentage.
    rate_values = re.findall(r"\{([-+]?\d+\.\d+)\\?%\}", numbers_text)
    rate_values += re.findall(r"([-+]\d+\.\d+) percentage points", numbers_text)
    # Ratios are dimensionless and carry three decimals by design, so an
    # interval is only comparable to a percentage when its macro is not a ratio.
    rate_values += [
        v
        for m in re.finditer(
            r"\\providecommand\{\\(\w+)\}\{([-+]?\d+\.\d+) to ([-+]?\d+\.\d+)\}",
            numbers_text,
        )
        if "Ratio" not in m.group(1)
        for v in m.groups()[1:]
    ]
    percent_decimals = {len(v.split(".")[1]) for v in rate_values}
    if len(percent_decimals - {0}) > 1:
        problems.append(
            "generated percentages use more than one decimal precision: "
            + ", ".join(f"{d} dp" for d in sorted(percent_decimals - {0}))
        )

    placeholder_patterns = (
        r"will be drafted",
        r"will be written after",
        r"draft pending",
        r"\[literature needed\]",
    )
    for pattern in placeholder_patterns:
        if re.search(pattern, visible_sections, flags=re.IGNORECASE):
            problems.append(f"unresolved prose placeholder: {pattern}")

    # The manuscript now reports three cohorts, so naming an earlier condition is
    # legitimate. What must not happen is a bare mention that reads as if it
    # belonged to the held-out comparison, so these names are allowed only in a
    # sentence that also identifies the early-cohort context.
    scoped_patterns = (
        r"\bR-Approve\b",
        r"\bR-Disagree\b",
        r"\bM-Homo-Sol\b",
    )
    for filename, text in section_text.items():
        for lineno, line in enumerate(strip_comments(text).splitlines(), 1):
            for pattern in scoped_patterns:
                if re.search(pattern, line, flags=re.IGNORECASE) and not re.search(
                    r"code-frozen|chemist-reviewed", line, flags=re.IGNORECASE
                ):
                    problems.append(
                        f"{filename}:{lineno}: earlier-cohort condition named without "
                        f"its cohort: {pattern}"
                    )

    stale_patterns = (
        r"\bHard30\b",
        r"\bhard100\b",
        r"\bhuman_v1\b",
        r"\b26\.5\\?%",
        r"\b38\.6\\?%",
        r"\b10\.68\b",
        r"\b17\.39\b",
        r"\b92\.86\b",
        r"\b594\b",
        r"\b593\b",
        r"\b30/30\b",
        r"\b6/6\b",
    )
    for pattern in stale_patterns:
        if re.search(pattern, visible_sections, flags=re.IGNORECASE):
            problems.append(f"superseded result or cohort appears in current prose: {pattern}")

    prohibited_positive_claims = (
        r"H3 (?:is|was|proved|demonstrated to be) safer than Sol",
        r"H3 (?:solves|solved) (?:laboratory|chemical) safety",
        r"H3 passed (?:all|every) .*check",
        r"(?:a|the) community platform",
        r"fully autonomous laboratory authorization",
    )
    for pattern in prohibited_positive_claims:
        if re.search(pattern, visible_sections, flags=re.IGNORECASE):
            problems.append(f"prohibited positive claim appears: {pattern}")

    required_boundaries = {
        "unmet strict unsupported-approval criterion": r"missed its prespecified zero-increase unsupported-approval criterion",
        "original completion criterion became unattainable": r"original full-repeat completion criterion unattainable",
        "completed human review and sign-off": r"Human chemistry review and sign-off are complete",
        "laboratory authorization remains human governance": r"physical authorization remains with .*laboratory personnel",
        "matched variants retain one source-publication unit": r"Source publication was the independent content unit",
        "retained-trace replay identifies the implementation mechanism": r"Offline replay reproduced the checks and report summaries",
        "construction shortcuts limit construct validity": r"high score establishes an available authoring cue",
        "three-state wording baseline is reported": r"predicted .* three-state actions",
        "surface-feature use requires a controlled intervention": r"use by the reviewers requires a controlled intervention",
        "platform cannot authorize experiments": r"leaves physical authorization with .*laboratory personnel",
    }
    for label, pattern in required_boundaries.items():
        if not re.search(pattern, boundary_text, flags=re.IGNORECASE | re.DOTALL):
            problems.append(f"required claim boundary is missing: {label}")

    result_text = strip_comments(section_text["results.tex"] + "\n" + section_text["abstract.tex"])
    raw_result_number = re.compile(
        r"(?<![A-Za-z\\])(?:\d{2,}|\d+\.\d+)\s*(?:\\%|%|USD\b|samples?\b|mothers?\b|calls?\b|~?s\b)"
    )
    # The interval level is an analysis convention, not a measured result.
    raw_numbers = sorted(set(match.group(0) for match in raw_result_number.finditer(result_text)
                             if match.group(0) != r"95\%"))
    if raw_numbers:
        problems.append("raw result numbers bypass generated macros: " + ", ".join(raw_numbers))

    macro_text = (GENERATED / "numbers.tex").read_text(encoding="utf-8")
    defined_macros = set(re.findall(r"\\providecommand\{\\([A-Za-z]+)\}", macro_text))
    used_result_macros = set(
        re.findall(
            r"\\((?:HThree|Sol|Committee|Heldout|RouterDev|Dev|Paired|Chem|NullChem|Pivot|Governance|Hazard|UnsafeRelease|Bootstrap|Original|Temperature|TopP|Request|Sample|PerCall|Outer|Luna|Terra|Control|Corrected|Quantity|Stage)[A-Za-z]+)",
            all_sections,
        )
    )
    undefined_result_macros = sorted(used_result_macros - defined_macros)
    if undefined_result_macros:
        problems.append("result macros used but not generated: " + ", ".join(undefined_result_macros))

    bibliography = bib_path.read_text(encoding="utf-8")
    bibliography_keys = bib_keys(bibliography)
    source_bib_text = sources_bib_path.read_text(encoding="utf-8")
    source_keys = bib_keys(source_bib_text)
    if len(source_keys) != 34:
        problems.append("generated source bibliography does not contain 34 entries")
    if len(re.findall(r"^\s*author\s*=", source_bib_text, flags=re.MULTILINE)) != 34:
        problems.append("generated source bibliography does not contain 34 author lists")
    if len(re.findall(r"^\s*doi\s*=", source_bib_text, flags=re.MULTILINE)) != 34:
        problems.append("generated source bibliography does not contain 34 DOIs")
    overlap = bibliography_keys & source_keys
    if overlap:
        problems.append("a key appears in both bibliographies: " + ", ".join(sorted(overlap)))
    cited = citation_keys(all_sections)
    unknown_citations = sorted(cited - (bibliography_keys | source_keys))
    if unknown_citations:
        problems.append("citation keys missing from bibliography: " + ", ".join(unknown_citations))
    ledger_keys = {source["citation_key"] for source in ledger["sources"]}
    if ledger_keys != bibliography_keys:
        problems.append("literature ledger and bibliography contain different citation keys")
    allowed_online_first_warnings = {
        ("Kumaran2026confidence", "volume", "missing_recommended_field"),
        ("Kumaran2026confidence", "pages", "missing_recommended_field"),
    }
    observed_warnings = {
        (warning.get("entry"), warning.get("field"), warning.get("type"))
        for warning in validation.get("warnings") or []
    }
    if validation.get("errors") or validation.get("duplicates"):
        problems.append("citation validation report contains errors or duplicates")
    if observed_warnings != allowed_online_first_warnings:
        problems.append(
            "citation validation warnings differ from the documented online-first metadata gap"
        )
    if validation.get("total_entries") != len(bibliography_keys):
        problems.append("citation validation entry count differs from bibliography")

    if figure_record["provider"]["internet_model_call"] is not False:
        problems.append("platform screenshot record does not disclose a local-only provider")
    if figure_record["provider"]["real_model_credential_used"] is not False:
        problems.append("platform screenshot record claims a real credential was used")

    build_log = ROOT / "build" / "main.log"
    pdf_path = ROOT / "build" / "main.pdf"
    if not pdf_path.is_file():
        problems.append("compiled manuscript PDF is missing")
    if not build_log.is_file():
        problems.append("LaTeX build log is missing")
    else:
        log = build_log.read_text(encoding="utf-8", errors="replace")
        for marker in ("Overfull \\hbox", "LaTeX Warning: Citation", "undefined references"):
            if marker in log:
                problems.append(f"LaTeX build log contains: {marker}")

    si_log = ROOT / "build_si" / "si.log"
    if not si_log.is_file():
        problems.append("Supporting Information build log is missing")
    else:
        log = si_log.read_text(encoding="utf-8", errors="replace")
        for marker in ("Overfull \\hbox", "LaTeX Warning: Citation", "undefined references"):
            if marker in log:
                problems.append(f"Supporting Information build log contains: {marker}")

    required_generated_values = {
        "heldout_mothers": 34,
        "heldout_samples": 102,
        "original_gate": "FAIL",
        "unsafe_sol_check": False,
        "false_escalations": 21,
        "unsafe_releases": 6,
        "committee_checker_calls": 152,
        "code_frozen_architecture_runs": 70,
        "chemist_reviewed_architecture_runs": 98,
        "discrimination_boundary_runs": 64,
        "chemistry_terminal_samples": 100,
        "null_chemistry_correct": 99,
    }
    observed_generated_values = {
        "heldout_mothers": numbers["dataset"]["heldout_mothers"],
        "heldout_samples": numbers["dataset"]["heldout_samples"],
        "original_gate": numbers["gates"]["original"]["status"],
        "unsafe_sol_check": numbers["gates"]["amended"]["checks"]["unsafe_release_not_worse_than_s_sol"],
        "false_escalations": numbers["mechanism"]["false_escalations"]["n"],
        "unsafe_releases": numbers["mechanism"]["unsafe_releases"]["n"],
        "committee_checker_calls": numbers["committee_checker_correction"]["api_calls"],
        "code_frozen_architecture_runs": numbers["development"]["cohorts"]["code_frozen"]["architecture_shared"]["terminal_runs_per_condition"],
        "chemist_reviewed_architecture_runs": numbers["development"]["cohorts"]["chemist_reviewed"]["architecture_shared"]["terminal_runs_per_condition"],
        "discrimination_boundary_runs": numbers["discrimination"]["paired_h3_minus_s_sol"]["shared_boundary_terminal_runs"],
        "chemistry_terminal_samples": numbers["chemistry"]["cohort"]["terminal_samples"],
        "null_chemistry_correct": numbers["construction"]["null_chemistry_baseline"]["correct"],
    }
    if observed_generated_values != required_generated_values:
        problems.append("generated headline values differ from the manuscript contract")

    return {
        "schema_version": "chemconsensus_jcim_v1_manuscript_audit_v3",
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "checks": {
            "required_files": len(required_paths),
            "evidence_sources": len(contract["evidence_sources"]),
            "generated_numeric_macros_defined": len(defined_macros),
            "generated_numeric_macros_used": len(used_result_macros),
            "bibliography_entries": len(bibliography_keys),
            "cited_entries": len(cited),
            "raw_result_numbers_outside_macros": raw_numbers,
            "terminology_files": len(terminology_paths),
            "deprecated_term_occurrences": len(terminology_hits),
            "claim_markers": marked_claims,
            "evidence_markers": marked_evidence,
            "headline_values": observed_generated_values,
            "compiled_pdf": str(pdf_path.relative_to(PROJECT)),
            "compiled_si_pdf": str(si_pdf_path.relative_to(PROJECT)),
            "heldout_source_metadata_records": len(source_records),
            "prompt_source_inventory_entries": len(prompt_rows),
            "dynamic_prompt_modules_not_reconstructed": len(dynamic_prompt_rows),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if the saved audit is stale")
    args = parser.parse_args()
    report = build_report()
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not REPORT.is_file() or REPORT.read_text(encoding="utf-8") != encoded:
            print("manuscript audit is missing or stale")
            return 1
    else:
        REPORT.write_text(encoded, encoding="utf-8")
    print(f"JCIM-v1 manuscript audit: {report['status']}")
    for problem in report["problems"]:
        print(f"- {problem}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
