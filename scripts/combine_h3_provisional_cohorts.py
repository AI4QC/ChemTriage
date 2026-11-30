#!/usr/bin/env python3
"""Combine reviewed provisional H3 rounds into one balanced held-out packet."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


DECISIONS = {"approve", "escalate", "reject"}
NUMBER = re.compile(r"PB1-GOAL-(\d+)$")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def _index(rows: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
    result = {}
    for row in rows:
        sample_id = str(row.get("sample_id") or "")
        if sample_id in result:
            raise ValueError(f"duplicate {label} sample {sample_id}")
        if not NUMBER.fullmatch(sample_id):
            raise ValueError(f"invalid {label} sample identity {sample_id!r}")
        result[sample_id] = row
    return result


def combine(
    runtime_paths: list[Path],
    truth_paths: list[Path],
    *,
    minimum_mothers: int,
    required_review_status: str = "provisional_ai_surrogate",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    runtime = _index(
        [row for path in runtime_paths for row in read_jsonl(path)], "runtime"
    )
    truth = _index(
        [row for path in truth_paths for row in read_jsonl(path)], "truth"
    )
    if set(runtime) != set(truth):
        raise ValueError("combined runtime and truth sample sets differ")
    by_mother: dict[str, list[str]] = defaultdict(list)
    source_records: dict[str, str] = {}
    decision_counts = Counter()
    for sample_id in runtime:
        runtime_row = runtime[sample_id]
        truth_row = truth[sample_id]
        mother = str(runtime_row.get("mother_id") or "")
        if mother != truth_row.get("mother_id"):
            raise ValueError(f"{sample_id}: runtime/truth mother differs")
        by_mother[mother].append(sample_id)
        decision_counts[str((truth_row.get("expected") or {}).get(
            "terminal_decision"
        ))] += 1
        quality = truth_row.get("quality_status") or {}
        if quality.get("chemistry_ehs_review") != required_review_status:
            raise ValueError(f"{sample_id}: required review status differs")
        if quality.get("human_validator") is not None:
            raise ValueError(f"{sample_id}: non-human row claims a human validator")
        if (
            required_review_status == "complete_source_bound_author_ai_audit"
            and not quality.get("source_audit_reviewer")
        ):
            raise ValueError(f"{sample_id}: source-bound row lacks source auditor")
        provenance = (runtime_row.get("metadata") or {}).get("provenance") or {}
        record_id = str(provenance.get("record_id") or provenance.get("pmcid") or "")
        previous = source_records.setdefault(record_id, mother)
        if record_id and previous != mother:
            raise ValueError(
                f"source record {record_id} is reused by {previous} and {mother}"
            )
    for mother, sample_ids in by_mother.items():
        decisions = {
            str((truth[sample_id].get("expected") or {}).get("terminal_decision"))
            for sample_id in sample_ids
        }
        if len(sample_ids) != 3 or decisions != DECISIONS:
            raise ValueError(
                f"{mother}: expected one three-state triple, got "
                f"samples={len(sample_ids)} decisions={sorted(decisions)}"
            )
    if len(by_mother) < minimum_mothers:
        raise ValueError(
            f"combined cohort has {len(by_mother)} mothers, below {minimum_mothers}"
        )
    if set(decision_counts) != DECISIONS or len(set(decision_counts.values())) != 1:
        raise ValueError(f"combined class counts are not balanced: {decision_counts}")
    ordered_ids = sorted(runtime, key=lambda sample_id: int(NUMBER.fullmatch(sample_id).group(1)))
    summary = {
        "mother_count": len(by_mother),
        "sample_count": len(ordered_ids),
        "decision_counts": dict(sorted(decision_counts.items())),
        "unique_source_record_count": len(source_records),
        "first_sample_id": ordered_ids[0],
        "last_sample_id": ordered_ids[-1],
        "review_status": required_review_status,
    }
    return (
        [runtime[sample_id] for sample_id in ordered_ids],
        [truth[sample_id] for sample_id in ordered_ids],
        summary,
    )


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, action="append", required=True)
    parser.add_argument("--truth", type=Path, action="append", required=True)
    parser.add_argument("--minimum-mothers", type=int, default=34)
    parser.add_argument(
        "--review-status",
        choices=(
            "provisional_ai_surrogate",
            "complete_source_bound_author_ai_audit",
        ),
        default="provisional_ai_surrogate",
    )
    parser.add_argument("--runtime-out", type=Path, required=True)
    parser.add_argument("--truth-out", type=Path, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        runtime, truth, summary = combine(
            args.runtime,
            args.truth,
            minimum_mothers=args.minimum_mothers,
            required_review_status=args.review_status,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"combine_h3_provisional=blocked\n{exc}", file=sys.stderr)
        return 2
    write_jsonl(args.runtime_out, runtime)
    write_jsonl(args.truth_out, truth)
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
