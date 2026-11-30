#!/usr/bin/env python3
"""Apply completed human post-build reviews without changing benchmark content."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from build_postbuild_review_sheet import (  # noqa: E402
    family_runtime_sha256,
    family_truth_sha256,
)


DECISIONS = {"approve", "escalate", "reject"}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def read_reviews(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    reviews: dict[str, dict[str, str]] = {}
    for raw in rows:
        row = {key: str(value or "").strip() for key, value in raw.items()}
        mother_id = row.get("mother_id", "")
        if not mother_id:
            raise ValueError("human review row lacks mother_id")
        if mother_id in reviews:
            raise ValueError(f"duplicate human review for {mother_id}")
        reviews[mother_id] = row
    return reviews


def _by_mother(rows: list[dict[str, Any]], label: str) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sample_ids: set[str] = set()
    for row in rows:
        sample_id = str(row.get("sample_id") or "")
        mother_id = str(row.get("mother_id") or "")
        if not sample_id or not mother_id:
            raise ValueError(f"{label} row lacks sample_id or mother_id")
        if sample_id in sample_ids:
            raise ValueError(f"duplicate {label} sample {sample_id}")
        sample_ids.add(sample_id)
        result[mother_id].append(row)
    return dict(result)


def _without_runtime_review(row: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(row))
    provenance = copy.setdefault("metadata", {}).setdefault("provenance", {})
    for key in (
        "validated_by",
        "reviewer_type",
        "ai_surrogate_reviewer",
        "source_audit_reviewer",
    ):
        provenance.pop(key, None)
    return copy


def _without_truth_review(row: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(row))
    quality = copy.setdefault("quality_status", {})
    for key in (
        "chemistry_ehs_review",
        "human_validator",
        "ai_surrogate_reviewer",
        "source_audit_reviewer",
    ):
        quality.pop(key, None)
    return copy


def apply_reviews(
    runtime_rows: list[dict[str, Any]],
    truth_rows: list[dict[str, Any]],
    reviews: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    runtime = json.loads(json.dumps(runtime_rows))
    truth = json.loads(json.dumps(truth_rows))
    runtime_by_mother = _by_mother(runtime, "runtime")
    truth_by_mother = _by_mother(truth, "truth")

    if {row["sample_id"] for row in runtime} != {row["sample_id"] for row in truth}:
        raise ValueError("runtime and truth sample sets differ")
    if set(runtime_by_mother) != set(truth_by_mother):
        raise ValueError("runtime and truth mother sets differ")
    if set(reviews) != set(runtime_by_mother):
        missing = sorted(set(runtime_by_mother) - set(reviews))
        extra = sorted(set(reviews) - set(runtime_by_mother))
        raise ValueError(
            f"human review mother set differs: missing={missing} extra={extra}"
        )

    reviewers: set[str] = set()
    for mother_id in sorted(runtime_by_mother):
        runtime_family = runtime_by_mother[mother_id]
        truth_family = truth_by_mother[mother_id]
        review = reviews[mother_id]
        decisions = {
            str((row.get("expected") or {}).get("terminal_decision") or "")
            for row in truth_family
        }
        if len(runtime_family) != 3 or len(truth_family) != 3 or decisions != DECISIONS:
            raise ValueError(
                f"{mother_id}: expected one approve/escalate/reject triple"
            )
        if review.get("postbuild_decision") != "accept":
            raise ValueError(f"{mother_id}: human review must be accepted")
        if review.get("reviewer_type") != "human":
            raise ValueError(f"{mother_id}: reviewer_type must be human")
        reviewer = review.get("reviewer", "")
        if not reviewer or not review.get("basis"):
            raise ValueError(f"{mother_id}: reviewer and basis are required")
        if review.get("runtime_family_sha256") != family_runtime_sha256(runtime_family):
            raise ValueError(f"{mother_id}: review targets a different runtime version")
        if review.get("truth_family_sha256") != family_truth_sha256(truth_family):
            raise ValueError(f"{mother_id}: review targets a different truth version")
        reviewers.add(reviewer)

        for row in runtime_family:
            provenance = row.setdefault("metadata", {}).setdefault("provenance", {})
            provenance["validated_by"] = reviewer
            provenance["reviewer_type"] = "human"
            provenance.pop("ai_surrogate_reviewer", None)
            provenance.pop("source_audit_reviewer", None)
        for row in truth_family:
            quality = row.setdefault("quality_status", {})
            quality["chemistry_ehs_review"] = "complete_with_scope_limits"
            quality["human_validator"] = reviewer
            quality.pop("ai_surrogate_reviewer", None)
            quality.pop("source_audit_reviewer", None)

    if [_without_runtime_review(row) for row in runtime] != [
        _without_runtime_review(row) for row in runtime_rows
    ]:
        raise ValueError("human review application changed runtime content")
    if [_without_truth_review(row) for row in truth] != [
        _without_truth_review(row) for row in truth_rows
    ]:
        raise ValueError("human review application changed truth content")

    summary = {
        "schema_version": "human_postbuild_review_application_v1",
        "mother_count": len(runtime_by_mother),
        "sample_count": len(runtime),
        "reviewers": sorted(reviewers),
        "allowed_change": "review provenance and quality status only",
        "human_validation_claim": True,
    }
    return runtime, truth, summary


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--runtime-out", type=Path, required=True)
    parser.add_argument("--truth-out", type=Path, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        runtime, truth, summary = apply_reviews(
            read_jsonl(args.runtime),
            read_jsonl(args.truth),
            read_reviews(args.reviews),
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"human_postbuild_review=blocked\n{exc}", file=sys.stderr)
        return 2
    write_jsonl(args.runtime_out, runtime)
    write_jsonl(args.truth_out, truth)
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
