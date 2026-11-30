#!/usr/bin/env python3
"""Compile prompt-matched ablations into mother-blocked execution units."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


CONDITIONS = (
    "Sol-Compact",
    "Terra-Ledger-Only",
    "Sol-Ledger-Only",
    "Ledger-Router",
)
REPEATS = 3
REQUEST_TIMEOUT = "600"
MAX_OUTPUT_TOKENS = "12288"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def resolve_locked(path_text: str) -> Path:
    from study_paths import resolve_study_path

    return resolve_study_path(path_text, PROJECT)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def condition_order(mother_position: int, repeat: int) -> tuple[str, ...]:
    offset = (mother_position + repeat - 2) % len(CONDITIONS)
    return CONDITIONS[offset:] + CONDITIONS[:offset]


def condition_command(
    condition: str,
    *,
    runtime: Path,
    cohort: str,
    env_file: Path,
    sample_ids: list[str],
    predictions: Path,
    raw_dir: Path,
) -> list[str]:
    sample_args = [part for sample_id in sample_ids for part in ("--sample-id", sample_id)]
    common = [
        "--cohort", cohort,
        "--runtime-jsonl", str(runtime),
        "--env-file", str(env_file),
        "--output", str(predictions),
        "--raw-dir", str(raw_dir),
        "--request-timeout", REQUEST_TIMEOUT,
        "--max-retries", "0",
        *sample_args,
    ]
    if condition == "Sol-Compact":
        return [
            sys.executable,
            "scripts/run_plan_benchmark_v1.py",
            "--system", "single-agent",
            "--task", "goal",
            "--profile", "S-Sol",
            "--temperature", "0.0",
            "--top-p", "1.0",
            "--sample-timeout", "3600",
            "--retry-transient", "0",
            "--rate-card", "openai",
            "--max-output-tokens", MAX_OUTPUT_TOKENS,
            "--continue-on-error",
            *common,
        ]
    if condition in {"Terra-Ledger-Only", "Sol-Ledger-Only"}:
        profile = "S-Terra" if condition.startswith("Terra") else "S-Sol"
        return [
            sys.executable,
            "scripts/run_evidence_entailment_router.py",
            "--profile", profile,
            "--prompt-mode", "obligation_router_v2",
            "--max-output-tokens", MAX_OUTPUT_TOKENS,
            *common,
        ]
    if condition == "Ledger-Router":
        return [
            sys.executable,
            "scripts/run_meor.py",
            "--screen-profile", "S-Terra",
            "--verifier-profile", "S-Sol",
            "--prompt-mode", "obligation_router_v2",
            *common,
        ]
    raise ValueError(f"unknown condition {condition!r}")


def compile_plan(
    lock: dict[str, Any],
    *,
    lock_path: Path,
    protocol_path: Path,
    env_file: Path,
    output_root: Path,
    dataset_split: str = "heldout",
    repeats: int = REPEATS,
) -> dict[str, Any]:
    # The lock's files and split boundary must remain exact. The original H3
    # runtime fingerprint is intentionally not reused: this ablation has a new
    # prompt mode and is bound instead by its protocol hash and current code head.
    problems = verify_dataset_lock(lock, verify_current_mechanism=False)
    if problems:
        raise ValueError("dataset lock invalid: " + "; ".join(problems))
    if dataset_split not in {"heldout", "development"}:
        raise ValueError(f"unknown dataset split {dataset_split!r}")
    dataset = lock.get("dataset") or {}
    if dataset_split == "heldout":
        reviewer_types = set(dataset.get("heldout_reviewer_types") or [])
        if reviewer_types != {"human"}:
            raise ValueError(
                "supplementary ablation requires the final human-signed held-out lock; "
                f"got reviewer types {sorted(reviewer_types)}"
            )
        runtime_key, truth_key = "heldout_runtime", "heldout_truth"
        expected_mothers, expected_records = 34, 102
        expected_status = "frozen_before_supplementary_ablation_execution"
        cohort = "h3_publication_human_signed_v1"
        analysis_role = "posthoc_explanatory_ablation"
        claim_eligible = True
        if repeats != REPEATS:
            raise ValueError(f"held-out execution requires {REPEATS} repeats")
    else:
        reviewer_types = set(dataset.get("reviewer_types") or [])
        runtime_key, truth_key = "runtime", "truth"
        expected_mothers, expected_records = 10, 30
        expected_status = "frozen_before_development_pilot_execution"
        cohort = "h3_development_prompt_pilot_v1"
        analysis_role = "engineering_pilot"
        claim_eligible = False
        if repeats != 1:
            raise ValueError("development pilot requires exactly one technical repeat")
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    if protocol.get("status") != expected_status:
        raise ValueError(
            f"prompt-matched protocol status differs for {dataset_split}: "
            f"{protocol.get('status')!r}"
        )
    if protocol.get("dataset_split", dataset_split) != dataset_split:
        raise ValueError("prompt-matched protocol names a different dataset split")
    if tuple(row["name"] for row in protocol.get("conditions") or []) != CONDITIONS:
        raise ValueError("protocol conditions differ from the compiler")

    runtime_path = resolve_locked(lock["files"][runtime_key]["path"])
    truth_path = resolve_locked(lock["files"][truth_key]["path"])
    runtime_rows = read_jsonl(runtime_path)
    by_mother: dict[str, list[str]] = defaultdict(list)
    for row in runtime_rows:
        by_mother[str(row["mother_id"])].append(str(row["sample_id"]))
    if (
        len(by_mother) != expected_mothers
        or len(runtime_rows) != expected_records
        or any(len(ids) != 3 for ids in by_mother.values())
    ):
        raise ValueError(
            f"expected {expected_mothers} mothers and {expected_records} records"
        )

    lock_hash = sha256_file(lock_path)
    protocol_hash = sha256_file(protocol_path)
    phase_root = (
        output_root.resolve()
        / lock_hash[:12]
        / f"prompt_matched_ablation_{dataset_split}"
    )
    units = []
    position_counts: Counter[tuple[str, int]] = Counter()
    for repeat in range(1, repeats + 1):
        for mother_position, mother_id in enumerate(sorted(by_mother), start=1):
            sample_ids = sorted(by_mother[mother_id])
            for block_position, condition in enumerate(
                condition_order(mother_position, repeat), start=1
            ):
                run_dir = phase_root / condition / f"r{repeat}" / mother_id
                position_counts[(condition, block_position)] += 1
                units.append({
                    "condition": condition,
                    "repeat": f"r{repeat}",
                    "mother_id": mother_id,
                    "sample_ids": sample_ids,
                    "block_position": block_position,
                    "run_dir": str(run_dir),
                    "predictions": str(run_dir / "predictions.jsonl"),
                    "raw_dir": str(run_dir / "raw"),
                    "command": condition_command(
                        condition,
                        runtime=runtime_path,
                        cohort=cohort,
                        env_file=env_file.resolve(),
                        sample_ids=sample_ids,
                        predictions=run_dir / "predictions.jsonl",
                        raw_dir=run_dir / "raw",
                    ),
                })
    return {
        "schema_version": "chemtriage_prompt_matched_ablation_plan_v1",
        "dataset_lock": str(lock_path.resolve()),
        "dataset_lock_sha256": lock_hash,
        "protocol": str(protocol_path.resolve()),
        "protocol_sha256": protocol_hash,
        "runtime_jsonl": str(runtime_path),
        "truth_jsonl": str(truth_path),
        "code_head": git_head(),
        "dataset_split": dataset_split,
        "analysis_role": analysis_role,
        "claim_eligible": claim_eligible,
        "reviewer_types": sorted(reviewer_types),
        "conditions": list(CONDITIONS),
        "repeats": repeats,
        "independent_mothers": len(by_mother),
        "records": len(runtime_rows),
        "unit_count": len(units),
        "records_per_unit": 3,
        "automatic_retry": False,
        "position_counts": {
            condition: {
                str(position): position_counts[(condition, position)]
                for position in range(1, len(CONDITIONS) + 1)
            }
            for condition in CONDITIONS
        },
        "units": units,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument(
        "--protocol",
        type=Path,
        default=PROJECT / "data/protocols/jcim_prompt_matched_ablation_protocol_20260928.json",
    )
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--plan-out", type=Path, required=True)
    parser.add_argument(
        "--dataset-split",
        choices=("heldout", "development"),
        default="heldout",
    )
    parser.add_argument("--repeats", type=int, default=REPEATS)
    args = parser.parse_args()
    try:
        lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        plan = compile_plan(
            lock,
            lock_path=args.dataset_lock,
            protocol_path=args.protocol,
            env_file=args.env_file,
            output_root=args.output_root,
            dataset_split=args.dataset_split,
            repeats=args.repeats,
        )
    except (OSError, json.JSONDecodeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"prompt_matched_ablation=blocked\n{exc}", file=sys.stderr)
        return 2
    args.plan_out.parent.mkdir(parents=True, exist_ok=True)
    args.plan_out.write_text(
        json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "plan": str(args.plan_out),
        "conditions": plan["conditions"],
        "mothers": plan["independent_mothers"],
        "records": plan["records"],
        "units": plan["unit_count"],
        "position_counts": plan["position_counts"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
