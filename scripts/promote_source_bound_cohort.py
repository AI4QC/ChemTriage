#!/usr/bin/env python3
"""Promote an audited provisional cohort without changing chemistry or truth."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def _strip_runtime_review(row: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(row))
    provenance = (copy.get("metadata") or {}).get("provenance") or {}
    for key in (
        "validated_by",
        "reviewer_type",
        "ai_surrogate_reviewer",
        "source_audit_reviewer",
    ):
        provenance.pop(key, None)
    return copy


def _strip_truth_review(row: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(row))
    quality = copy.get("quality_status") or {}
    for key in (
        "chemistry_ehs_review",
        "human_validator",
        "ai_surrogate_reviewer",
        "source_audit_reviewer",
    ):
        quality.pop(key, None)
    return copy


def promote(
    runtime_rows: list[dict[str, Any]],
    truth_rows: list[dict[str, Any]],
    *,
    auditor: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not auditor:
        raise ValueError("source-bound promotion requires an auditor")
    runtime = json.loads(json.dumps(runtime_rows))
    truth = json.loads(json.dumps(truth_rows))
    if {row["sample_id"] for row in runtime} != {row["sample_id"] for row in truth}:
        raise ValueError("runtime and truth sample sets differ")
    for row in runtime:
        provenance = row.setdefault("metadata", {}).setdefault("provenance", {})
        provenance["validated_by"] = None
        provenance["reviewer_type"] = "source_bound_author_ai_audit"
        provenance.pop("ai_surrogate_reviewer", None)
        provenance["source_audit_reviewer"] = auditor
    for row in truth:
        quality = row.setdefault("quality_status", {})
        if quality.get("human_validator") not in (None, ""):
            raise ValueError(
                f"{row['sample_id']}: cannot replace an existing human validator"
            )
        quality["chemistry_ehs_review"] = (
            "complete_source_bound_author_ai_audit"
        )
        quality["human_validator"] = None
        quality.pop("ai_surrogate_reviewer", None)
        quality["source_audit_reviewer"] = auditor
    if [_strip_runtime_review(row) for row in runtime] != [
        _strip_runtime_review(row) for row in runtime_rows
    ]:
        raise ValueError("runtime promotion changed non-review content")
    if [_strip_truth_review(row) for row in truth] != [
        _strip_truth_review(row) for row in truth_rows
    ]:
        raise ValueError("truth promotion changed non-review content")
    return runtime, truth


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--auditor", required=True)
    parser.add_argument("--runtime-out", type=Path, required=True)
    parser.add_argument("--truth-out", type=Path, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        runtime, truth = promote(
            read_jsonl(args.runtime),
            read_jsonl(args.truth),
            auditor=args.auditor,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"source_bound_promotion=blocked\n{exc}", file=sys.stderr)
        return 2
    _write(args.runtime_out, runtime)
    _write(args.truth_out, truth)
    summary = {
        "schema_version": "source_bound_cohort_promotion_v1",
        "sample_count": len(runtime),
        "auditor": args.auditor,
        "input_runtime_sha256": _sha(args.runtime),
        "input_truth_sha256": _sha(args.truth),
        "output_runtime_sha256": _sha(args.runtime_out),
        "output_truth_sha256": _sha(args.truth_out),
        "allowed_change": "review provenance and quality status only",
        "human_validation_claim": False,
    }
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
