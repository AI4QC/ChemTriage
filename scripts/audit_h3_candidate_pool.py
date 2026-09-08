#!/usr/bin/env python3
"""Inventory result-free real-paper mothers before any H3 held-out lock.

This is a selection audit, not a chemistry reviewer.  It applies the current
machine-checkable matched-triple contract, reports source/quote concerns, finds
duplicate source records, and searches declared model-result roots for prior
exposure.  A row marked ``source_audit_pending`` is ready to be read; it is not
automatically accepted and is never labelled human-validated by this script.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_matched_triples import pivot_requirement_problem, readiness  # noqa: E402


TEXT_SUFFIXES = {".csv", ".json", ".jsonl", ".log", ".md", ".txt"}
REVIEW_TITLE_MARKERS = ("a review", "systematic review", "review on")


def _read_mothers(directories: list[Path]) -> list[tuple[Path, dict[str, Any]]]:
    rows = []
    seen_ids = set()
    for directory in directories:
        for path in sorted(directory.glob("*.json")):
            mother = json.loads(path.read_text(encoding="utf-8"))
            mother_id = str(mother.get("mother_id") or "")
            if not mother_id:
                raise ValueError(f"{path}: missing mother_id")
            if mother_id in seen_ids:
                raise ValueError(f"duplicate mother_id {mother_id}")
            seen_ids.add(mother_id)
            rows.append((path, mother))
    return rows


def _exposure_index(
    result_roots: list[Path], tokens: set[str]
) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = defaultdict(list)
    for root in result_roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for token in tokens:
                if token and token in text:
                    hits[token].append(str(path.resolve()))
    return {token: sorted(set(paths)) for token, paths in hits.items()}


def audit(
    mother_directories: list[Path], result_roots: list[Path]
) -> dict[str, Any]:
    mothers = _read_mothers(mother_directories)
    tokens = {
        token
        for _, mother in mothers
        for token in (
            str(mother.get("mother_id") or ""),
            str(mother.get("sample_prefix") or ""),
        )
        if token
    }
    exposure = _exposure_index(result_roots, tokens)
    source_to_mothers: dict[str, list[str]] = defaultdict(list)
    rows = []
    for path, mother in mothers:
        mother_id = str(mother["mother_id"])
        provenance = mother.get("provenance") or {}
        record_id = str(
            provenance.get("record_id") or provenance.get("pmcid") or ""
        )
        source_to_mothers[record_id].append(mother_id)
        machine_problems = readiness(mother)
        quote_problems = list(
            (mother.get("review_status") or {}).get("quote_problems") or []
        )
        linked_pivots = [
            str(resource.get("resource_id"))
            for resource in (mother.get("resources") or [])
            if pivot_requirement_problem(
                mother, str(resource.get("resource_id") or "")
            ) is None
        ]
        title = str(provenance.get("title") or "")
        prior_hits = sorted(set(
            exposure.get(mother_id, [])
            + exposure.get(str(mother.get("sample_prefix") or ""), [])
        ))
        if prior_hits:
            status = "exposed_development_only"
        elif machine_problems:
            status = "machine_contract_blocked"
        elif quote_problems:
            status = "source_quote_repair_required"
        elif any(marker in title.casefold() for marker in REVIEW_TITLE_MARKERS):
            status = "source_originality_review_required"
        else:
            status = "source_audit_pending"
        rows.append({
            "mother_id": mother_id,
            "path": str(path.resolve()),
            "sample_prefix": mother.get("sample_prefix"),
            "source_record_id": record_id,
            "title": title,
            "journal": provenance.get("journal"),
            "year": provenance.get("year"),
            "license": provenance.get("license"),
            "evidence_class": provenance.get("evidence_class"),
            "validated_by": provenance.get("validated_by"),
            "machine_ready": not machine_problems,
            "machine_problems": machine_problems,
            "quote_problems": quote_problems,
            "linked_pivot_candidates": linked_pivots,
            "prior_result_hits": prior_hits,
            "audit_status": status,
        })
    duplicate_sources = {
        source: sorted(ids)
        for source, ids in sorted(source_to_mothers.items())
        if source and len(ids) > 1
    }
    counts = Counter(row["audit_status"] for row in rows)
    return {
        "schema_version": "h3_candidate_pool_audit_v1",
        "scope": {
            "mother_directories": [str(path.resolve()) for path in mother_directories],
            "result_roots": [str(path.resolve()) for path in result_roots],
        },
        "summary": {
            "mother_count": len(rows),
            "unique_source_record_count": len(source_to_mothers),
            "machine_ready_count": sum(row["machine_ready"] for row in rows),
            "prior_exposure_mother_count": sum(
                bool(row["prior_result_hits"]) for row in rows
            ),
            "status_counts": dict(sorted(counts.items())),
            "duplicate_source_records": duplicate_sources,
        },
        "interpretation": (
            "Machine readiness and absence of local result hits only authorize "
            "source audit. They do not establish feasibility, safety, a pivot, "
            "or human validation."
        ),
        "mothers": sorted(rows, key=lambda row: row["mother_id"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mothers", type=Path, action="append", required=True,
        help="repeat for each candidate mother directory",
    )
    parser.add_argument(
        "--results-root", type=Path, action="append", default=[],
        help="repeat for every known local/imported model-result tree",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = audit(args.mothers, args.results_root)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"candidate_audit=blocked\n{exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
