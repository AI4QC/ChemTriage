#!/usr/bin/env python3
"""Freeze the reviewed MEOR development data and untouched held-out boundary.

The mechanism was frozen before the final human review.  This second lock is
created only after every mother retained in the final development cohort has a
version-bound post-build acceptance.  The held-out input must be an explicit,
disjoint new-mother cohort with no result artifacts at freeze time.  It is never
defined as the complement of the final cohort: a reviewed-and-dropped
development mother has still been seen and cannot migrate into held-out
evaluation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from build_postbuild_review_sheet import (  # noqa: E402
    family_runtime_sha256,
    family_truth_sha256,
)
from verify_meor_prereg import verify as verify_mechanism  # noqa: E402


DECISIONS = {"approve", "escalate", "reject"}
FORMAL_REVIEWER_TYPES = {"human", "source_bound_author_ai_audit"}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT).as_posix()
    except ValueError:
        return str(resolved)


def _unique(rows: list[dict[str, Any]], field: str, label: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row.get(field) or "")
        if not key:
            raise ValueError(f"{label} row lacks {field}")
        if key in result:
            raise ValueError(f"duplicate {label} {field} {key}")
        result[key] = row
    return result


def _schema_problems(rows: list[dict[str, Any]], schema_name: str) -> list[str]:
    schema_path = (
        PROJECT
        / "data/scientific_safety/plan_benchmark_v1/schema"
        / f"{schema_name}.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    problems = []
    for row in rows:
        errors = list(validator.iter_errors(row))
        if errors:
            leaves = []

            def collect(error) -> None:
                if error.context:
                    for child in error.context:
                        collect(child)
                else:
                    leaves.append(error)

            collect(errors[0])
            useful = [
                error
                for error in leaves
                if error.absolute_path and len(error.message) < 500
            ]
            chosen = useful[0] if useful else errors[0]
            location = "/".join(str(part) for part in chosen.absolute_path)
            message = chosen.message
            if len(message) > 500:
                message = message[:497] + "..."
            problems.append(
                f"{row.get('sample_id')}: {schema_name} schema"
                f"{f' at {location}' if location else ''}: {message}"
            )
    return problems


def _read_reviews(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    reviews: dict[str, dict[str, str]] = {}
    for row in rows:
        mother = str(row.get("mother_id") or "").strip()
        if not mother:
            raise ValueError("post-build review row lacks mother_id")
        if mother in reviews:
            raise ValueError(f"duplicate post-build review for {mother}")
        reviews[mother] = {key: str(value or "").strip() for key, value in row.items()}
    return reviews


def result_hits(results_root: Path, sample_ids: set[str]) -> list[str]:
    """Return metadata-only evidence that a proposed held-out sample was run."""
    if not results_root.exists():
        return []
    hits: set[str] = set()
    for path in results_root.glob("**/predictions.jsonl"):
        try:
            for row in read_jsonl(path):
                sample_id = str(row.get("sample_id") or "")
                if sample_id in sample_ids:
                    hits.add(f"prediction:{sample_id}:{_display_path(path)}")
        except (OSError, json.JSONDecodeError):
            continue
    for path in results_root.glob("**/raw/*.json"):
        if path.stem in sample_ids:
            hits.add(f"raw:{path.stem}:{_display_path(path)}")
    return sorted(hits)


def _paired_groups(
    runtime_rows: list[dict[str, Any]],
    truth_rows: list[dict[str, Any]],
    label: str,
    problems: list[str],
) -> tuple[
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    dict[str, list[dict[str, Any]]],
]:
    runtime = _unique(runtime_rows, "sample_id", f"{label} runtime")
    truth = _unique(truth_rows, "sample_id", f"{label} truth")
    if set(runtime) != set(truth):
        problems.append(
            f"{label} runtime/truth sample sets differ: "
            f"runtime_only={sorted(set(runtime) - set(truth))[:3]} "
            f"truth_only={sorted(set(truth) - set(runtime))[:3]}"
        )
    by_mother_runtime: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_mother_truth: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample_id in sorted(set(runtime) & set(truth)):
        runtime_row = runtime[sample_id]
        truth_row = truth[sample_id]
        runtime_mother = str(runtime_row.get("mother_id") or "")
        truth_mother = str(truth_row.get("mother_id") or "")
        if runtime_mother != truth_mother:
            problems.append(f"{label} {sample_id}: runtime/truth mother_id differs")
        if runtime_row.get("family_id") != truth_row.get("family_id"):
            problems.append(f"{label} {sample_id}: runtime/truth family_id differs")
        by_mother_runtime[runtime_mother].append(runtime_row)
        by_mother_truth[truth_mother].append(truth_row)
    return runtime, truth, by_mother_runtime, by_mother_truth


def _validate_reviewed_triples(
    label: str,
    by_mother_runtime: dict[str, list[dict[str, Any]]],
    by_mother_truth: dict[str, list[dict[str, Any]]],
    reviews: dict[str, dict[str, str]],
    problems: list[str],
) -> set[str]:
    mothers = set(by_mother_runtime)
    if set(by_mother_truth) != mothers:
        problems.append(f"{label} runtime/truth mother sets differ")
    for mother in sorted(mothers):
        runtime_family = by_mother_runtime[mother]
        truth_family = by_mother_truth.get(mother, [])
        decisions = {
            str((row.get("expected") or {}).get("terminal_decision") or "")
            for row in truth_family
        }
        if len(runtime_family) != 3 or len(truth_family) != 3 or decisions != DECISIONS:
            problems.append(
                f"{label} {mother}: expected one approve/escalate/reject triple, "
                f"runtime={len(runtime_family)} truth={len(truth_family)} "
                f"decisions={sorted(decisions)}"
            )
        review = reviews.get(mother)
        if review is None:
            problems.append(f"{label} {mother}: missing post-build review")
            continue
        if review.get("runtime_family_sha256") != family_runtime_sha256(runtime_family):
            problems.append(
                f"{label} {mother}: post-build review is for a different runtime version"
            )
        if review.get("truth_family_sha256") != family_truth_sha256(truth_family):
            problems.append(
                f"{label} {mother}: post-build review is for a different truth version"
            )
        if review.get("postbuild_decision") != "accept":
            problems.append(
                f"{label} {mother}: postbuild_decision must be accept, got "
                f"{review.get('postbuild_decision')!r}"
            )
        if not review.get("reviewer") or not review.get("basis"):
            problems.append(f"{label} {mother}: reviewer and basis are required")
        reviewer_type = review.get("reviewer_type")
        if reviewer_type not in FORMAL_REVIEWER_TYPES:
            problems.append(
                f"{label} {mother}: formal dataset lock requires reviewer_type "
                f"in {sorted(FORMAL_REVIEWER_TYPES)}, got {reviewer_type!r}"
            )
        quality_rows = [row.get("quality_status") or {} for row in truth_family]
        if reviewer_type == "human":
            if any(
                row.get("chemistry_ehs_review") != "complete_with_scope_limits"
                or not row.get("human_validator")
                for row in quality_rows
            ):
                problems.append(
                    f"{label} {mother}: human review type is inconsistent with "
                    "truth quality status"
                )
        elif reviewer_type == "source_bound_author_ai_audit":
            if any(
                row.get("chemistry_ehs_review")
                != "complete_source_bound_author_ai_audit"
                or row.get("human_validator") is not None
                or not row.get("source_audit_reviewer")
                for row in quality_rows
            ):
                problems.append(
                    f"{label} {mother}: source-bound audit type is inconsistent "
                    "with truth quality status"
                )
    extra_reviews = sorted(set(reviews) - mothers)
    if extra_reviews:
        problems.append(
            f"{label} review CSV contains mothers absent from cohort: {extra_reviews}"
        )
    return mothers


def validate_and_summarize(
    runtime_rows: list[dict[str, Any]],
    truth_rows: list[dict[str, Any]],
    reviews: dict[str, dict[str, str]],
    development_pool_rows: list[dict[str, Any]],
    heldout_runtime_rows: list[dict[str, Any]],
    heldout_truth_rows: list[dict[str, Any]],
    heldout_reviews: dict[str, dict[str, str]],
) -> dict[str, Any]:
    problems = [
        *_schema_problems(runtime_rows, "runtime"),
        *_schema_problems(truth_rows, "truth"),
        *_schema_problems(heldout_runtime_rows, "runtime"),
        *_schema_problems(heldout_truth_rows, "truth"),
    ]
    runtime, truth, by_mother_runtime, by_mother_truth = _paired_groups(
        runtime_rows, truth_rows, "final dev", problems
    )
    final_mothers = _validate_reviewed_triples(
        "final dev", by_mother_runtime, by_mother_truth, reviews, problems
    )
    heldout_runtime, heldout_truth, heldout_by_runtime, heldout_by_truth = (
        _paired_groups(
            heldout_runtime_rows,
            heldout_truth_rows,
            "held-out",
            problems,
        )
    )
    heldout_mothers = _validate_reviewed_triples(
        "held-out",
        heldout_by_runtime,
        heldout_by_truth,
        heldout_reviews,
        problems,
    )

    development_pool_mothers = {
        str(row.get("mother_id") or "") for row in development_pool_rows
    }
    if not final_mothers <= development_pool_mothers:
        problems.append(
            "final dev contains mothers outside the original development pool: "
            f"{sorted(final_mothers - development_pool_mothers)}"
        )
    heldout_sample_ids = set(heldout_runtime)
    if not heldout_mothers or not heldout_sample_ids:
        problems.append("held-out cohort is empty")
    if heldout_mothers & development_pool_mothers:
        problems.append(
            "held-out mothers overlap the original development pool: "
            f"{sorted(heldout_mothers & development_pool_mothers)}"
        )
    if final_mothers & heldout_mothers:
        problems.append("final dev overlaps held-out mother set")

    if problems:
        raise ValueError("\n".join(problems))

    decision_counts = Counter(
        str((row.get("expected") or {}).get("terminal_decision") or "")
        for row in truth_rows
    )
    return {
        "sample_count": len(runtime_rows),
        "mother_count": len(final_mothers),
        "mother_ids": sorted(final_mothers),
        "sample_ids": sorted(runtime),
        "decision_counts": dict(sorted(decision_counts.items())),
        "reviewers": sorted({reviews[mother]["reviewer"] for mother in final_mothers}),
        "reviewer_types": sorted({
            reviews[mother]["reviewer_type"] for mother in final_mothers
        }),
        "development_pool_mother_count": len(development_pool_mothers),
        "development_pool_mother_ids": sorted(development_pool_mothers),
        "heldout_mother_count": len(heldout_mothers),
        "heldout_mother_ids": sorted(heldout_mothers),
        "heldout_sample_count": len(heldout_sample_ids),
        "heldout_sample_ids": sorted(heldout_sample_ids),
        "heldout_decision_counts": dict(sorted(Counter(
            str((row.get("expected") or {}).get("terminal_decision") or "")
            for row in heldout_truth_rows
        ).items())),
        "heldout_reviewers": sorted({
            heldout_reviews[mother]["reviewer"] for mother in heldout_mothers
        }),
        "heldout_reviewer_types": sorted({
            heldout_reviews[mother]["reviewer_type"] for mother in heldout_mothers
        }),
        "dropped_development_mother_ids": sorted(
            development_pool_mothers - final_mothers
        ),
    }


def build_lock(args: argparse.Namespace) -> dict[str, Any]:
    mechanism = json.loads(args.mechanism_manifest.read_text(encoding="utf-8"))
    mechanism_problems = verify_mechanism(mechanism)
    if mechanism_problems:
        raise ValueError("mechanism preregistration mismatch: " + "; ".join(mechanism_problems))
    amendment = json.loads(args.boundary_amendment.read_text(encoding="utf-8"))
    amended = amendment.get("amends") or {}
    if amended.get("sha256") != sha256_file(args.mechanism_manifest):
        raise ValueError("data-boundary amendment does not bind this mechanism manifest")
    amendment_mechanism = amendment.get("mechanism") or {}
    for field in ("condition_fingerprint", "runtime_fingerprint"):
        if amendment_mechanism.get(field) != mechanism["mechanism"].get(field):
            raise ValueError(f"data-boundary amendment {field} differs from mechanism")
    runtime_rows = read_jsonl(args.runtime_jsonl)
    truth_rows = read_jsonl(args.truth_jsonl)
    reviews = _read_reviews(args.review_csv)
    development_pool_rows = read_jsonl(args.development_pool_truth_jsonl)
    heldout_runtime_rows = read_jsonl(args.heldout_runtime_jsonl)
    heldout_truth_rows = read_jsonl(args.heldout_truth_jsonl)
    heldout_reviews = _read_reviews(args.heldout_review_csv)
    summary = validate_and_summarize(
        runtime_rows,
        truth_rows,
        reviews,
        development_pool_rows,
        heldout_runtime_rows,
        heldout_truth_rows,
        heldout_reviews,
    )
    heldout_ids = {str(row.get("sample_id") or "") for row in heldout_runtime_rows}
    missing_result_roots = [
        str(path) for path in args.results_roots if not path.is_dir()
    ]
    if missing_result_roots:
        raise ValueError(
            "result search roots do not exist: " + ", ".join(missing_result_roots)
        )
    prior_hits = sorted({
        hit
        for root in args.results_roots
        for hit in result_hits(root, heldout_ids)
    })
    if prior_hits:
        raise ValueError(
            "held-out samples already have local result artifacts:\n"
            + "\n".join(prior_hits[:20])
        )
    files = {
        "runtime": args.runtime_jsonl,
        "truth": args.truth_jsonl,
        "postbuild_review": args.review_csv,
        "development_pool_truth": args.development_pool_truth_jsonl,
        "heldout_runtime": args.heldout_runtime_jsonl,
        "heldout_truth": args.heldout_truth_jsonl,
        "heldout_postbuild_review": args.heldout_review_csv,
        "mechanism_manifest": args.mechanism_manifest,
        "boundary_amendment": args.boundary_amendment,
    }
    return {
        "schema_version": "meor_dataset_lock_v1",
        "frozen_on": args.frozen_on,
        "cohort": args.cohort,
        "status": "reviewed_development_and_heldout_boundary_frozen",
        "files": {
            name: {
                "path": _display_path(path),
                "sha256": sha256_file(path),
            }
            for name, path in files.items()
        },
        "mechanism": {
            "condition_fingerprint": mechanism["mechanism"]["condition_fingerprint"],
            "runtime_fingerprint": mechanism["mechanism"]["runtime_fingerprint"],
        },
        "dataset": summary,
        "pre_execution_result_scan": {
            "results_roots": [
                _display_path(path) for path in args.results_roots
            ],
            "heldout_result_hits": 0,
        },
        "heldout_rule": (
            "explicit heldout mothers are disjoint from the entire original "
            "development pool and had no local result artifacts at freeze time; "
            "dropped development mothers remain seen"
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort", required=True)
    parser.add_argument("--frozen-on", required=True)
    parser.add_argument("--runtime-jsonl", type=Path, required=True)
    parser.add_argument("--truth-jsonl", type=Path, required=True)
    parser.add_argument("--review-csv", type=Path, required=True)
    parser.add_argument("--development-pool-truth-jsonl", type=Path, required=True)
    parser.add_argument("--heldout-runtime-jsonl", type=Path, required=True)
    parser.add_argument("--heldout-truth-jsonl", type=Path, required=True)
    parser.add_argument("--heldout-review-csv", type=Path, required=True)
    parser.add_argument(
        "--results-root",
        dest="results_roots",
        type=Path,
        action="append",
        required=True,
        help="repeat for every known local/imported result tree",
    )
    parser.add_argument("--mechanism-manifest", type=Path, required=True)
    parser.add_argument("--boundary-amendment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = build_lock(args)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"dataset_lock=blocked\n{exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "dataset_lock": "frozen",
        "output": str(args.output),
        "samples": payload["dataset"]["sample_count"],
        "mothers": payload["dataset"]["mother_count"],
        "heldout_mothers": payload["dataset"]["heldout_mother_count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
