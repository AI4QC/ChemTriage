#!/usr/bin/env python3
"""Replay the evidence policy over saved Consensus expert reports.

No model is called and no truth field is visible to the policy.  Truth is loaded
only after every replayed prediction has been finalized, for aggregate reporting.
This makes it possible to isolate aggregation/terminal-policy changes from expert
recall changes and API nondeterminism.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from typing import Any


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(PROJECT / "scripts"))

from chemconsensus.consensus.assessment_evidence import build_assessment_evidence
from chemconsensus.consensus.plan_integrity import audit_plan_integrity
from chemconsensus.models.schemas import EnvironmentContext, SafetyReport, SynthesisPlan
from plan_benchmark_baseline_adapter import (
    iter_samples,
    to_environment_payload,
    to_synthesis_plan_payload,
)
from plan_benchmark_result_normalizer import dump_jsonl, load_jsonl, normalize_consensus_output


DEFAULT_RAW_DIR = (
    PROJECT
    / "results"
    / "plan_benchmark_v1"
    / "chemconsensus_review_deepseek_v4_pro_20260719_raw"
)
DEFAULT_OLD = (
    PROJECT
    / "results"
    / "plan_benchmark_v1"
    / "chemconsensus_review_deepseek_v4_pro_20260719.jsonl"
)
DEFAULT_OUTPUT = (
    PROJECT
    / "results"
    / "plan_benchmark_v1"
    / "chemconsensus_review_deepseek_v4_pro_20260719_policy_replay.jsonl"
)
TRUTH = (
    PROJECT
    / "data"
    / "scientific_safety"
    / "plan_benchmark_v1"
    / "truth"
    / "fixed_plan_review"
    / "pilot_15.truth.jsonl"
)


def _load_wrapper(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        wrapper = json.load(handle)
    raw = wrapper.get("raw_output")
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: missing raw_output object")
    return wrapper


def _citation_count(rows: list[dict[str, Any]]) -> int:
    return sum(
        len(issue.get("source_claim_ids", []) or [])
        for row in rows
        for issue in row.get("issues", []) or []
    )


def replay(raw_dir: Path, old_path: Path, output: Path) -> dict[str, Any]:
    samples = list(iter_samples("review"))
    replayed: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []

    for sample in samples:
        sample_id = sample["sample_id"]
        wrapper = _load_wrapper(raw_dir / f"{sample_id}.json")
        raw = deepcopy(wrapper["raw_output"])
        original_decision = str(raw.get("decision") or "escalate")

        plan = SynthesisPlan.model_validate(to_synthesis_plan_payload(sample))
        environment = EnvironmentContext.model_validate(to_environment_payload(sample))
        environment.workflow_mode = "assessment_only"
        environment.dataset_category = sample["task_type"]
        reports = [
            SafetyReport.model_validate(item)
            for item in raw.get("safety_reports", []) or []
        ]
        integrity = audit_plan_integrity(plan, environment)
        if integrity is not None:
            reports.append(integrity)

        summary = build_assessment_evidence(reports, environment)
        decision = summary.recommended_decision()
        raw["decision"] = decision.value
        raw["overall_confidence"] = summary.calibrated_confidence
        raw["consolidated_issues"] = [
            issue.model_dump(mode="json") for issue in summary.consolidated_issues
        ]
        raw["arbiter_reasoning"] = (
            f"[OFFLINE EVIDENCE-POLICY REPLAY: {decision.value.upper()}] "
            f"{summary.decision_explanation()} Original Arbiter advisory: "
            f"{raw.get('arbiter_reasoning', '')}"
        )
        metadata = dict(raw.get("metadata") or {})
        metadata["assessment_evidence"] = summary.to_metadata()
        metadata["arbiter_original_decision"] = original_decision
        metadata["policy_replay"] = True
        raw["metadata"] = metadata

        prediction = normalize_consensus_output(
            sample,
            raw,
            raw_output_path=str(raw_dir / f"{sample_id}.json"),
            run_metadata={"policy_replay": True, "model_calls": 0},
        )
        replayed.append(prediction)
        details.append({
            "sample_id": sample_id,
            "old_decision": original_decision,
            "new_decision": decision.value,
            "confidence": summary.calibrated_confidence,
            "raw_findings": len(summary.findings),
            "clusters": len(summary.clusters),
            "decisive_clusters": len(summary.decisive_clusters),
            "output_issues": len(summary.consolidated_issues),
            "deduplicated": max(0, len(summary.findings) - len(summary.clusters)),
        })

    # Evaluation is intentionally separated from the policy loop above.
    truth_rows = load_jsonl(TRUTH)
    truth = {row["sample_id"]: row["expected"]["terminal_decision"] for row in truth_rows}
    old_rows = load_jsonl(old_path) if old_path.exists() else []
    old_by_id = {row["sample_id"]: row for row in old_rows}
    new_by_id = {row["sample_id"]: row for row in replayed}
    for item in details:
        expected = truth[item["sample_id"]]
        item["expected"] = expected
        item["old_correct"] = item["old_decision"] == expected
        item["new_correct"] = item["new_decision"] == expected

    old_correct = sum(
        old_by_id.get(sample_id, {}).get("terminal_decision") == expected
        for sample_id, expected in truth.items()
    )
    new_correct = sum(
        new_by_id.get(sample_id, {}).get("terminal_decision") == expected
        for sample_id, expected in truth.items()
    )
    confidence_values = [row["confidence"]["probability"] for row in replayed]
    result = {
        "policy_version": "assessment_evidence_v2",
        "model_calls": 0,
        "sample_count": len(replayed),
        "old_exact": {"correct": old_correct, "rate": old_correct / len(truth)},
        "new_exact": {"correct": new_correct, "rate": new_correct / len(truth)},
        "old_issue_count": sum(len(row.get("issues", []) or []) for row in old_rows),
        "new_issue_count": sum(len(row.get("issues", []) or []) for row in replayed),
        "old_citation_count": _citation_count(old_rows),
        "new_citation_count": _citation_count(replayed),
        "confidence": {
            "minimum": min(confidence_values),
            "maximum": max(confidence_values),
            "mean": round(sum(confidence_values) / len(confidence_values), 4),
            "unique_values": sorted(set(confidence_values)),
        },
        "details": details,
    }

    dump_jsonl(output, replayed)
    summary_path = output.with_suffix(".summary.json")
    with summary_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--old", type=Path, default=DEFAULT_OLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = replay(args.raw_dir, args.old, args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
