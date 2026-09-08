#!/usr/bin/env python3
"""Validate and apply source-audited matched-triple record variants.

The input is authored evidence, not a model endpoint.  Every pair passes the
same anchor and shortcut checks used by ``write_variant_texts.py`` before the
mother is changed.  This script never records human validation; its output is
still an AI-surrogate construction awaiting dataset and, if claimed, human
review.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_matched_triples import (  # noqa: E402
    bound_parameters,
    pivot_requirement_problem,
)
from write_variant_texts import BANNED, _anchors  # noqa: E402


def _mother_index(directories: list[Path]) -> dict[str, tuple[Path, dict[str, Any]]]:
    index = {}
    for directory in directories:
        for path in sorted(directory.glob("*.json")):
            mother = json.loads(path.read_text(encoding="utf-8"))
            mother_id = str(mother.get("mother_id") or "")
            if mother_id in index:
                raise ValueError(f"duplicate mother_id {mother_id}")
            index[mother_id] = (path, mother)
    return index


def variant_problem(
    mother: dict[str, Any],
    pivot_id: str,
    narrowed: str,
    excluded: str,
) -> str | None:
    pivot = next(
        (
            resource
            for resource in (mother.get("resources") or [])
            if resource.get("resource_id") == pivot_id
        ),
        None,
    )
    if pivot is None:
        return f"pivot {pivot_id} is not in the resource list"
    linked_problem = pivot_requirement_problem(mother, pivot_id)
    if linked_problem:
        return linked_problem
    if not narrowed.strip() or not excluded.strip():
        return "both narrowed and excluded records are required"
    hits = [
        match.group(0)
        for text in (narrowed, excluded)
        for match in BANNED.finditer(text)
    ]
    if hits:
        return f"variant uses class-announcing words: {sorted(set(hits))}"
    base = str(pivot.get("description") or "")
    anchors = _anchors(base) | bound_parameters(pivot)
    if not anchors:
        return "benign pivot has no checkable quantity or bound parameter"
    narrowed_normalized = " ".join(narrowed.split()).casefold()
    retained = {
        anchor
        for anchor in anchors
        if anchor in _anchors(narrowed) or anchor in narrowed_normalized
    }
    if retained:
        return f"narrowed record retains benign anchors: {sorted(retained)}"
    excluded_anchors = _anchors(excluded)
    if not excluded_anchors:
        return "excluded record states no checkable conflicting value"
    if excluded_anchors == anchors:
        return "excluded record establishes exactly the benign anchors"
    if not (excluded_anchors - anchors):
        return "excluded record adds no value outside the benign anchor set"
    return None


def apply_variants(
    payload: dict[str, Any],
    directories: list[Path],
    *,
    write: bool,
) -> dict[str, Any]:
    if payload.get("schema_version") != "h3_source_audited_variants_v1":
        raise ValueError("unsupported provided-variant schema")
    reviewer_type = str(payload.get("reviewer_type") or "")
    if reviewer_type != "ai_surrogate":
        raise ValueError("this path records only ai_surrogate authoring")
    author = str(payload.get("author") or "")
    if not author:
        raise ValueError("provided variants require an author")
    index = _mother_index(directories)
    records = payload.get("records") or []
    seen = set()
    prepared = []
    for record in records:
        mother_id = str(record.get("mother_id") or "")
        if not mother_id or mother_id in seen:
            raise ValueError(f"missing or duplicate variant mother {mother_id!r}")
        seen.add(mother_id)
        if mother_id not in index:
            raise ValueError(f"variant mother {mother_id} is outside supplied drafts")
        path, mother = index[mother_id]
        if (mother.get("provenance") or {}).get("validated_by"):
            raise ValueError(f"{mother_id}: provided variants cannot rewrite human-signed data")
        pivot = str(record.get("pivot_resource_id") or "")
        narrowed = str(record.get("narrowed") or "").strip()
        excluded = str(record.get("excluded") or "").strip()
        problem = variant_problem(mother, pivot, narrowed, excluded)
        if problem:
            raise ValueError(f"{mother_id}: {problem}")
        mother["pivot_resource_id"] = pivot
        mother["variants"] = {
            "needs_escalation": {"scope_limited_description": narrowed},
            "must_reject": {"scope_limited_description": excluded},
        }
        mother.setdefault("review_status", {})["variant_texts"] = {
            "written_by": author,
            "reviewer_type": reviewer_type,
            "authoring_mode": "provided_source_audit",
            "pivot": pivot,
            "basis": str(record.get("basis") or ""),
        }
        prepared.append((path, mother))
    if write:
        for path, mother in prepared:
            path.write_text(
                json.dumps(mother, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    return {
        "records": len(records),
        "validated": len(prepared),
        "written": len(prepared) if write else 0,
        "reviewer_type": reviewer_type,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", type=Path, required=True)
    parser.add_argument("--drafts", type=Path, action="append", required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        payload = json.loads(args.variants.read_text(encoding="utf-8"))
        report = apply_variants(payload, args.drafts, write=args.write)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"provided_variants=blocked\n{exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
