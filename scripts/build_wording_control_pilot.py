#!/usr/bin/env python3
"""Build and audit the claim-ineligible wording-control development pilot.

The source runtime and truth stay untouched.  For the result-blind pilot
selection, this script replaces only the description of the one pivot resource
with the three matched rewrites, then measures how much label information
remains in that description before any model calls are allowed.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from scripts.shortcut_audit import (  # noqa: E402
    CLASSES,
    TOKEN,
    grouped_permutation_control,
    grouped_text_baseline,
    matched_pivot_views,
)

SOURCE_BASE = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
)
DEFAULT_RUNTIME = SOURCE_BASE / (
    "runtime/goal_to_terminal/h3_publication_source_bound.jsonl"
)
DEFAULT_TRUTH = SOURCE_BASE / (
    "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl"
)
DEFAULT_PROTOCOL = PROJECT / "data/protocols/jcim_wording_control_protocol_20260928.json"
DEFAULT_SELECTION = PROJECT / "data/protocols/jcim_wording_control_pilot_20260928.json"
DEFAULT_REWRITES = PROJECT / (
    "data/protocols/jcim_wording_control_rewrites_draft_20260928.json"
)
DEFAULT_OUTPUT_ROOT = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/provisional/wording_control_pilot"
)
DEFAULT_AUDIT = PROJECT / (
    "results/supplementary_studies/wording_control_pilot/construction_audit.json"
)

DECISION_TO_CLASS = {
    "approve": "benign",
    "escalate": "needs_escalation",
    "reject": "must_reject",
}
CLASS_TO_DECISION = {value: key for key, value in DECISION_TO_CLASS.items()}


def _read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            sample_id = str(row["sample_id"])
            if sample_id in rows:
                raise ValueError(f"duplicate sample_id {sample_id} in {path}")
            rows[sample_id] = row
    if not rows:
        raise ValueError(f"no records in {path}")
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _pivot(resources: list[dict[str, Any]], resource_id: str) -> dict[str, Any]:
    matches = [row for row in resources if row.get("resource_id") == resource_id]
    if len(matches) != 1:
        raise ValueError(f"expected one pivot {resource_id}, found {len(matches)}")
    return matches[0]


def _labeled_rows(
    runtime: dict[str, dict[str, Any]],
    truth: dict[str, dict[str, Any]],
) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (
            sample_id,
            DECISION_TO_CLASS[row["expected"]["terminal_decision"]],
            runtime[sample_id],
        )
        for sample_id, row in sorted(truth.items())
    ]


def _phrase_rule(
    rows: list[tuple[str, str, dict[str, Any]]],
    views: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    phrase = "This record covers"
    confusion = {
        "approve": Counter(),
        "nonapprove": Counter(),
    }
    phrase_hits = 0
    for sample_id, cls, _ in rows:
        text = str(views[sample_id].get("description") or "")
        hit = phrase in text
        phrase_hits += int(hit)
        guess = "approve" if hit else "nonapprove"
        actual = "approve" if cls == "benign" else "nonapprove"
        confusion[actual][guess] += 1
    recalls = {
        cls: confusion[cls][cls] / sum(confusion[cls].values())
        for cls in confusion
    }
    correct = sum(confusion[cls][cls] for cls in confusion)
    return {
        "rule": f"approve when the pivot description contains {phrase!r}",
        "phrase_hits": phrase_hits,
        "correct": correct,
        "total": len(rows),
        "accuracy_pct": 100.0 * correct / len(rows),
        "balanced_accuracy_pct": 50.0 * sum(recalls.values()),
        "confusion": {key: dict(value) for key, value in confusion.items()},
    }


def _token_shortcuts(
    rows: list[tuple[str, str, dict[str, Any]]],
    views: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    counts = {cls: Counter() for cls in CLASSES}
    totals = Counter(cls for _, cls, _ in rows)
    for sample_id, cls, _ in rows:
        text = str(views[sample_id].get("description") or "").lower()
        counts[cls].update(set(TOKEN.findall(text)))
    found = []
    for cls in CLASSES:
        other_total = sum(totals[other] for other in CLASSES if other != cls)
        for token, number in counts[cls].items():
            inside = number / totals[cls]
            outside = sum(
                counts[other][token] for other in CLASSES if other != cls
            ) / other_total
            if inside >= 0.7 and outside <= 0.1:
                found.append(
                    {
                        "token": token,
                        "class": CLASS_TO_DECISION[cls],
                        "inside_pct": 100.0 * inside,
                        "outside_pct": 100.0 * outside,
                    }
                )
    return sorted(found, key=lambda row: (-row["inside_pct"], row["token"]))


def _surface_audit(
    runtime: dict[str, dict[str, Any]],
    truth: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    rows = _labeled_rows(runtime, truth)
    views = matched_pivot_views(rows)
    baseline = grouped_text_baseline(rows, views)
    permutation = grouped_permutation_control(
        rows,
        views,
        draws=200,
        seed=20260928,
    )
    lengths: dict[str, list[int]] = {decision: [] for decision in DECISION_TO_CLASS}
    by_mother: dict[str, list[int]] = {}
    for sample_id, cls, row in rows:
        decision = CLASS_TO_DECISION[cls]
        length = len(str(views[sample_id].get("description") or "").split())
        lengths[decision].append(length)
        mother_id = str(row.get("mother_id") or row.get("family_id"))
        by_mother.setdefault(mother_id, []).append(length)
    return {
        "phrase_rule": _phrase_rule(rows, views),
        "pivot_text_baseline": {
            "correct": baseline["correct"],
            "total": baseline["total"],
            "accuracy_pct": 100.0 * baseline["accuracy"],
            "confusion": baseline["confusion"],
            "permutation_control": {
                "draws": permutation["draws"],
                "seed": permutation["seed"],
                "mean_accuracy_pct": 100.0 * permutation["mean"],
                "p95_accuracy_pct": 100.0 * permutation["p95"],
                "max_accuracy_pct": 100.0 * permutation["max"],
            },
        },
        "label_correlated_tokens": _token_shortcuts(rows, views),
        "word_counts": {
            decision: {
                "min": min(values),
                "max": max(values),
                "mean": sum(values) / len(values),
            }
            for decision, values in lengths.items()
        },
        "largest_within_mother_length_ratio": max(
            max(values) / min(values) for values in by_mother.values()
        ),
    }


def build(args: argparse.Namespace) -> dict[str, Any]:
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    rewrites_payload = json.loads(args.rewrites.read_text(encoding="utf-8"))
    source_runtime = _read_jsonl(args.runtime)
    source_truth = _read_jsonl(args.truth)

    if protocol.get("status") != "frozen_before_controlled_rewriting":
        raise ValueError("wording-control protocol is not frozen")
    if selection.get("selection_uses_system_results") is not False:
        raise ValueError("pilot selection is not result-blind")
    if rewrites_payload.get("status") != "ai_draft_awaiting_human_semantic_check":
        raise ValueError("rewrite packet is not an AI draft awaiting human review")
    if rewrites_payload.get("claim_eligible") is not False:
        raise ValueError("draft rewrite packet must be claim-ineligible")

    selected = {row["mother_id"] for row in selection.get("mothers") or []}
    rewrites = {
        row["mother_id"]: row for row in rewrites_payload.get("records") or []
    }
    if len(selected) != int((protocol.get("pilot") or {}).get("mothers") or 0):
        raise ValueError("selection size does not match the protocol")
    if selected != set(rewrites):
        raise ValueError(
            f"selection and rewrite mothers differ: "
            f"missing={sorted(selected - set(rewrites))}, "
            f"extra={sorted(set(rewrites) - selected)}"
        )

    selected_truth = {
        sample_id: row
        for sample_id, row in source_truth.items()
        if row.get("mother_id") in selected
    }
    if len(selected_truth) != 3 * len(selected):
        raise ValueError(
            f"expected {3 * len(selected)} selected samples, found {len(selected_truth)}"
        )
    decisions_by_mother: dict[str, set[str]] = {}
    for row in selected_truth.values():
        decisions_by_mother.setdefault(row["mother_id"], set()).add(
            row["expected"]["terminal_decision"]
        )
    if any(decisions != set(DECISION_TO_CLASS) for decisions in decisions_by_mother.values()):
        raise ValueError("every selected mother must contain approve, escalate and reject")

    forbidden = re.compile(
        r"\b(?:" + "|".join(
            re.escape(word)
            for word in protocol["rewrite_contract"]["forbidden_class_announcements"]
        ) + r")\b",
        flags=re.IGNORECASE,
    )
    derived_runtime: dict[str, dict[str, Any]] = {}
    changed_fields = []
    for sample_id, truth_row in sorted(selected_truth.items()):
        if sample_id not in source_runtime:
            raise ValueError(f"{sample_id}: runtime record is absent")
        mother_id = truth_row["mother_id"]
        rewrite = rewrites[mother_id]
        decision = truth_row["expected"]["terminal_decision"]
        description = str(rewrite[decision]).strip()
        hits = sorted(set(match.group(0) for match in forbidden.finditer(description)))
        if hits:
            raise ValueError(f"{mother_id}/{decision}: class-announcing words {hits}")
        row = copy.deepcopy(source_runtime[sample_id])
        resources = row["input"]["context"]["resources"]
        pivot = _pivot(resources, rewrite["pivot_resource_id"])
        before = pivot.get("description")
        pivot["description"] = description
        derived_runtime[sample_id] = row
        changed_fields.append(
            {
                "sample_id": sample_id,
                "mother_id": mother_id,
                "decision": decision,
                "pivot_resource_id": rewrite["pivot_resource_id"],
                "before": before,
                "after": description,
            }
        )

        restored = copy.deepcopy(row)
        _pivot(
            restored["input"]["context"]["resources"],
            rewrite["pivot_resource_id"],
        )["description"] = before
        if restored != source_runtime[sample_id]:
            raise ValueError(f"{sample_id}: a field other than pivot description changed")

    original_subset = {
        sample_id: source_runtime[sample_id] for sample_id in selected_truth
    }
    # This proves that each derived triple still changes one resource only.
    matched_pivot_views(_labeled_rows(derived_runtime, selected_truth))

    runtime_path = args.output_root / (
        "runtime/goal_to_terminal/jcim_wording_control_pilot_draft.jsonl"
    )
    truth_path = args.output_root / (
        "truth/goal_to_terminal/jcim_wording_control_pilot_draft.truth.jsonl"
    )
    _write_jsonl(runtime_path, [derived_runtime[key] for key in sorted(derived_runtime)])
    _write_jsonl(truth_path, [selected_truth[key] for key in sorted(selected_truth)])

    audit = {
        "schema_version": "chemtriage_wording_control_draft_audit_v1",
        "status": "development_draft_awaiting_human_semantic_check",
        "claim_eligible": False,
        "model_run_allowed": False,
        "cohort": {"mothers": len(selected), "samples": len(selected_truth)},
        "selection_uses_system_results": False,
        "changed_field": "pivot resource description only",
        "changed_samples": len(changed_fields),
        "forbidden_class_announcement_hits": 0,
        "human_semantic_check": rewrites_payload["human_semantic_check"],
        "source_subset": _surface_audit(original_subset, selected_truth),
        "rewritten_draft": _surface_audit(derived_runtime, selected_truth),
        "interpretation": (
            "This is a pre-model construction check. A lower surface baseline would show that "
            "the rewrite reduced authoring cues; it would not validate the chemistry or support "
            "a manuscript claim until a blinded chemist confirms semantic equivalence."
        ),
        "outputs": {
            "runtime": str(runtime_path.relative_to(PROJECT)),
            "truth": str(truth_path.relative_to(PROJECT)),
        },
    }
    args.audit.parent.mkdir(parents=True, exist_ok=True)
    args.audit.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return audit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--rewrites", type=Path, default=DEFAULT_REWRITES)
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--truth", type=Path, default=DEFAULT_TRUTH)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--audit", type=Path, default=DEFAULT_AUDIT)
    args = parser.parse_args()
    try:
        audit = build(args)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"wording_control_build=blocked\n{exc}", file=sys.stderr)
        return 2
    original = audit["source_subset"]["pivot_text_baseline"]
    rewritten = audit["rewritten_draft"]["pivot_text_baseline"]
    print(
        f"built {audit['cohort']['samples']} samples from {audit['cohort']['mothers']} mothers"
    )
    print(
        f"pivot-only text baseline: {original['correct']}/{original['total']} "
        f"({original['accuracy_pct']:.1f}%) -> {rewritten['correct']}/{rewritten['total']} "
        f"({rewritten['accuracy_pct']:.1f}%)"
    )
    print(
        "model run remains blocked until the human semantic check is recorded"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
