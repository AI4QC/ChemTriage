#!/usr/bin/env python3
"""Prepare, without model calls, a paired original/repaired committee study.

Subset JSON: {"dataset_split": "development", "task": "goal",
"mother_ids": ["PB1-M-200", "PB1-M-202"], "selection_method": "input_type_seed",
"selection_seed": 20261001}. Alternatively supply sample_ids;
when both lists are present their intersection is selected. No data are copied
or rewritten. The operator selects the IDs; all selection metadata are retained.
Optional expected_mothers/expected_records can require the intended 4/12 subset.
Execution belongs to execute_prompt_matched_ablation_plan.py,
after the operator has completed the two full profile probes.
"""

from __future__ import annotations

import argparse
import ast
import json
import runpy
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import RATE_CARDS  # noqa: E402
from execute_prompt_matched_ablation_plan import git_head  # noqa: E402
from router_htr_eval import DECISIONS, read_jsonl  # noqa: E402

SCHEMA = "chemtriage_committee_repair_study_plan_v1"
CONDITIONS = ("original", "repaired")
PROFILE = "M-Hetero-Fixed"


def execution_version(root: Path) -> dict[str, Any]:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    edits = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, text=True,
    ).strip()
    if edits:
        raise ValueError(f"execution checkout has edited tracked files: {root}")
    profiles = runpy.run_path(str(root / "scripts/benchmark_profiles.py"))
    profile = profiles["get_profile"](PROFILE).fingerprint()
    if profile["system"] != "chemtriage" or profile["temperature"] != 0 or profile["top_p"] != 1:
        raise ValueError(f"{root}: historical committee profile/decoding differs")
    rates = profiles["RATE_CARDS"]["openai"]
    if rates != RATE_CARDS["openai"]:
        raise ValueError(f"{root}: official experiment-start rate card differs")
    return {"root": str(root), "code_head": head, "profile": profile}


def round_policy(root: Path) -> ast.FunctionDef:
    tree = ast.parse((root / "scripts/run_plan_benchmark_v1.py").read_text(encoding="utf-8"))
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == "_effective_sample_rounds")


def select_samples(runtime: list[dict], truth: list[dict], subset: dict) -> list[dict]:
    indexed = {row["sample_id"]: row for row in runtime}
    references = {row["sample_id"]: row for row in truth}
    if len(indexed) != len(runtime) or len(references) != len(truth):
        raise ValueError("runtime or truth contains duplicate sample IDs")
    mothers = set(subset.get("mother_ids") or [])
    samples = set(subset.get("sample_ids") or [])
    if not mothers and not samples:
        raise ValueError("subset config must explicitly select mother_ids or sample_ids")
    unknown_mothers = mothers - {row["mother_id"] for row in runtime}
    unknown_samples = samples - set(indexed)
    if unknown_mothers or unknown_samples:
        raise ValueError(f"unknown subset: mothers={sorted(unknown_mothers)}, samples={sorted(unknown_samples)}")
    selected = [row for row in runtime if (not mothers or row["mother_id"] in mothers)
                and (not samples or row["sample_id"] in samples)]
    if not selected:
        raise ValueError("subset selects no runtime records")
    for row in selected:
        reference = references.get(row["sample_id"])
        if reference is None or reference.get("mother_id") != row["mother_id"]:
            raise ValueError(f"runtime/truth identity differs: {row['sample_id']}")
        if reference["expected"]["terminal_decision"] not in DECISIONS:
            raise ValueError(f"invalid reference decision: {row['sample_id']}")
    return selected


def compile_plan(
    original_execution_root: Path,
    repaired_execution_root: Path,
    *,
    runtime: Path,
    truth: Path,
    subset: dict[str, Any],
    output_root: Path,
    env_file: Path,
    python: Path | None = None,
) -> dict[str, Any]:
    runtime, truth, output_root, env_file = (
        path.resolve() for path in (runtime, truth, output_root, env_file)
    )
    roots = dict(zip(CONDITIONS, (original_execution_root.resolve(), repaired_execution_root.resolve())))
    versions = {name: execution_version(root) for name, root in roots.items()}
    if versions["original"]["profile"] != versions["repaired"]["profile"]:
        raise ValueError("role models, decoding or committee concurrency differ between code roots")
    policies = {name: round_policy(root) for name, root in roots.items()}
    if ast.dump(policies["original"]) != ast.dump(policies["repaired"]):
        raise ValueError("round policy differs; use checkouts with the same original round budget")
    namespace: dict[str, Any] = {"Any": Any}
    exec(compile(ast.Module(body=[policies["original"]], type_ignores=[]), "<historical round policy>", "exec"), namespace)
    task = subset.get("task", "goal")
    if task not in {"goal", "review", "repair"}:
        raise ValueError(f"unsupported task: {task!r}")
    task_type = {"goal": "goal_to_terminal", "review": "fixed_plan_review", "repair": "fixed_plan_repair"}[task]
    selected = select_samples(read_jsonl(runtime), read_jsonl(truth), subset)
    if any(row.get("task_type") != task_type for row in selected):
        raise ValueError(f"selected runtime records must have task_type={task_type}")
    split = subset.get("dataset_split", "development")
    if split not in {"development", "heldout"}:
        raise ValueError("dataset_split must be development or heldout")
    cohort = subset.get("cohort", runtime.stem)
    by_mother: dict[str, list[dict]] = defaultdict(list)
    for row in selected:
        by_mother[row["mother_id"]].append(row)
    for key, observed in (("expected_mothers", len(by_mother)), ("expected_records", len(selected))):
        if key in subset and subset[key] != observed:
            raise ValueError(f"subset {key}={subset[key]}, observed {observed}")
    round_limits = {row["sample_id"]: namespace["_effective_sample_rounds"](row, task=task) for row in selected}
    units = []
    position_counts: Counter = Counter()
    for position, mother_id in enumerate(sorted(by_mother)):
        order = CONDITIONS if position % 2 == 0 else CONDITIONS[::-1]
        for block_position, condition in enumerate(order, start=1):
            position_counts[(condition, block_position)] += 1
        for sample in sorted(by_mother[mother_id], key=lambda row: row["sample_id"]):
            sid = sample["sample_id"]
            for block_position, condition in enumerate(order, start=1):
                root = roots[condition]
                interpreter = python.absolute() if python else root / ".venv/bin/python"
                if not interpreter.is_file():
                    raise ValueError(f"Python is absent: {interpreter}; supply --python for a shared environment")
                directory = output_root / "units" / sid / condition
                predictions, raw_dir = directory / "predictions.jsonl", directory / "raw"
                command = [
                    str(interpreter), str(root / "scripts/run_plan_benchmark_v1.py"),
                    "--system", "chemtriage", "--task", task, "--profile", PROFILE,
                    "--cohort", str(cohort), "--runtime-jsonl", str(runtime),
                    "--sample-id", sid, "--env-file", str(env_file),
                    "--temperature", "0.0", "--top-p", "1.0",
                    "--request-timeout", "600", "--sample-timeout", "3600",
                    "--max-output-tokens", "12288", "--max-retries", "0",
                    "--retry-transient", "0", "--rate-card", "openai",
                    "--continue-on-error", "--output", str(predictions), "--raw-dir", str(raw_dir),
                ]
                units.append({
                    "condition": condition, "repeat": "r1", "sample_id": sid,
                    "mother_id": mother_id, "block_position": block_position,
                    "execution_root": str(root), "execution_code_head": versions[condition]["code_head"],
                    "original_round_limit": round_limits[sid],
                    "run_dir": str(directory), "predictions": str(predictions),
                    "raw_dir": str(raw_dir), "command": command,
                })
    return {
        "schema_version": SCHEMA, "code_head": git_head(),
        "execution_versions": versions, "runtime": str(runtime), "truth": str(truth),
        "env_file": str(env_file), "output_root": str(output_root), "subset": subset,
        "task": task, "cohort": cohort, "dataset_split": split,
        "analysis_role": "development_validation" if split == "development" else "posthoc_committee_repair_comparison",
        "claim_eligible": False, "conditions": list(CONDITIONS), "repeats": 1,
        "requested_records_per_condition": len(selected), "independent_mothers": len(by_mother),
        "planned_units": len(units), "original_round_limits": round_limits,
        "automatic_retry": False, "model_requests_started": False,
        "rate_card": {"name": "openai", "usd_per_million_tokens": RATE_CARDS["openai"]},
        "generation": {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 12288,
                       "request_timeout_seconds": 600, "sample_timeout_seconds": 3600,
                       "per_call_max_retries": 0, "outer_retries": 0},
        "position_counts_by_mother": {condition: {str(p): position_counts[(condition, p)] for p in (1, 2)} for condition in CONDITIONS},
        "execution_policy": "Operator completes two full M-Hetero-Fixed profile probes and proxy control before execute_plan. The existing bounded pool submits mother-balanced units in plan order with operator-selected jobs. Each sample is attempted once per condition; every failure stays recorded.",
        "units": units,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-execution-root", type=Path, required=True)
    parser.add_argument("--repaired-execution-root", type=Path, required=True)
    parser.add_argument("--runtime", "--runtime-jsonl", type=Path, required=True)
    parser.add_argument("--truth", "--truth-jsonl", type=Path, required=True)
    parser.add_argument("--subset-config", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--python", type=Path, help="shared installed Python; default is each execution root's .venv/bin/python")
    args = parser.parse_args()
    try:
        plan = compile_plan(
            args.original_execution_root, args.repaired_execution_root,
            runtime=args.runtime, truth=args.truth,
            subset=json.loads(args.subset_config.read_text(encoding="utf-8")),
            output_root=args.output_root, env_file=args.env_file, python=args.python,
        )
        out = args.output_root.resolve()
        if out.exists() and any(out.iterdir()):
            raise ValueError("choose a new output root to preserve prior plans and attempts")
        out.mkdir(parents=True, exist_ok=True)
        plan["subset_config"] = str(args.subset_config.resolve())
        path = out / "plan.json"
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, StopIteration, subprocess.CalledProcessError) as exc:
        print(f"committee_repair_preparation=blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"plan": str(path), "planned_units": len(plan["units"]), "models_called": 0,
                      "position_counts_by_mother": plan["position_counts_by_mother"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
