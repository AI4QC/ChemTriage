#!/usr/bin/env python3
"""Prepare or execute the 18 corrected-packet runs with the original model code."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from build_postbuild_review_sheet import family_runtime_sha256, family_truth_sha256
from execute_prompt_matched_ablation_plan import execute_plan, git_head
from run_locked_meor_matrix import _condition_command, EXPECTED_CONDITIONS

HISTORICAL_HEAD = "d25c5abf42170623ed6cfa5aabb11e1cff0218da"
AMENDMENT = PROJECT / "data/scientific_safety/plan_benchmark_v1/provisional/targeted_review_amendment_20260929/manifest.json"


def compile_plan(execution_root: Path, env_file: Path, output_root: Path) -> dict:
    execution_root, env_file, output_root = (
        path.resolve() for path in (execution_root, env_file, output_root)
    )
    observed = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=execution_root, text=True
    ).strip()
    if observed != HISTORICAL_HEAD:
        raise ValueError("execution checkout differs from the original evaluation code")
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=execution_root, text=True,
    ).strip():
        raise ValueError("the historical execution checkout has edited tracked files")
    python = execution_root / ".venv/bin/python"
    if not python.is_file():
        raise ValueError(f"execution Python is absent: {python}")
    manifest = json.loads(AMENDMENT.read_text())
    runtime_path = PROJECT / manifest["outputs"]["runtime"]
    truth_path = PROJECT / manifest["outputs"]["truth"]
    runtime = [json.loads(line) for line in runtime_path.read_text().splitlines()]
    truth = [json.loads(line) for line in truth_path.read_text().splitlines()]
    units = []
    for family_position, family in enumerate(manifest["families"]):
        mid = family["mother_id"]
        run_rows = [row for row in runtime if row["mother_id"] == mid]
        truth_rows = [row for row in truth if row["mother_id"] == mid]
        if family_runtime_sha256(run_rows) != family["amended_runtime_family_sha256"]:
            raise ValueError(f"{mid}: runtime no longer matches its amendment manifest")
        if family_truth_sha256(truth_rows) != family["amended_truth_family_sha256"]:
            raise ValueError(f"{mid}: truth no longer matches its amendment manifest")
        if {row["sample_id"] for row in run_rows} != set(family["sample_ids"]):
            raise ValueError(f"{mid}: sample list differs from the amendment")
        for position, sample_id in enumerate(family["sample_ids"]):
            offset = (position + family_position) % len(EXPECTED_CONDITIONS)
            order = EXPECTED_CONDITIONS[offset:] + EXPECTED_CONDITIONS[:offset]
            for condition in order:
                run_dir = output_root / "units" / sample_id / condition
                predictions, raw_dir = run_dir / "predictions.jsonl", run_dir / "raw"
                command = _condition_command(
                    condition, runtime=runtime_path,
                    cohort="targeted_review_amendment_20260929",
                    env_file=env_file, predictions=predictions, raw_dir=raw_dir,
                )
                command[0] = str(python)
                command[1] = str(execution_root / command[1])
                command += ["--sample-id", sample_id]
                units.append({
                    "condition": condition, "repeat": "amendment1",
                    "sample_id": sample_id, "mother_id": mid,
                    "execution_root": str(execution_root),
                    "run_dir": str(run_dir), "predictions": str(predictions),
                    "raw_dir": str(raw_dir), "command": command,
                })
    if len(units) != 18:
        raise ValueError(f"expected 18 corrected-packet units, got {len(units)}")
    return {
        "schema_version": "chemtriage_targeted_review_rerun_plan_v1",
        "analysis_role": "posthoc_corrected_packet_evaluation",
        "code_head": git_head(), "execution_code_head": observed,
        "execution_root": str(execution_root),
        "dataset_manifest": str(AMENDMENT),
        "runtime": str(runtime_path), "truth": str(truth_path),
        "dataset_families": manifest["families"],
        "requested_records_per_system": 6, "planned_units": len(units),
        "model_requests_started": False,
        "rate_card": {"name": "openai_experiment_start", "usd_per_million_tokens": {
            "gpt-5.6-sol": {"input": 5, "output": 30},
            "gpt-5.6-terra": {"input": 2, "output": 12},
            "gpt-5.6-luna": {"input": 0.2, "output": 1.2},
        }},
        "run_policy": "Two complete profile probes must pass before execution; submit each corrected sample once per system, preserve every failure, and do not resume original-packet predictions.",
        "comparison_policy": "Report the six corrected packets separately. An updated 102-record table, when complete, combines these with 96 retained original records and identifies the different execution dates. The original primary comparison stays archived.",
        "units": units,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execution-root", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        plan = compile_plan(args.execution_root, args.env_file, args.output_root)
        out = args.output_root.resolve()
        if out.exists() and any(out.iterdir()):
            raise ValueError("choose a new output directory to preserve every prior attempt")
        out.mkdir(parents=True, exist_ok=True)
        plan_path = out / "plan.json"
        plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
        print(f"planned={len(plan['units'])} models_called=0 plan={plan_path}", flush=True)
        if not args.execute:
            return 0
        if not args.env_file.is_file():
            raise ValueError("supply the restored CLIProxyAPI environment file before execution")
        # Use the same project-owned proxy route; never fall back to a new provider.
        from dotenv import dotenv_values
        from urllib.parse import urlsplit
        env = dotenv_values(args.env_file)
        base = urlsplit(env.get("LLM_BASE_URL") or "")
        if env.get("LLM_PROVIDER") != "openai-compatible" or base.hostname not in {"127.0.0.1", "localhost"}:
            raise ValueError("execution requires the local CLIProxyAPI route or SSH forward")
        for round_number in (1, 2):
            path = out / f"preflight-round-{round_number}.log"
            with path.open("w") as log:
                probe = subprocess.run([
                    str(args.execution_root.resolve() / ".venv/bin/python"),
                    "scripts/preflight_profile_smoke.py", "--profile", "M-Hetero-Fixed",
                    "--env-file", str(args.env_file.resolve()),
                ], cwd=args.execution_root, stdout=log, stderr=subprocess.STDOUT)
            if probe.returncode or "preflight=pass" not in path.read_text():
                raise ValueError(f"preflight round {round_number} failed; no benchmark submitted")
        report = execute_plan(plan, jobs=args.jobs)
        (out / "execution_summary.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"submitted={report['submitted_units']} all_exit_zero={report['all_submitted_units_exit_zero']}")
        return 0 if report["submitted_units"] == 18 and report["all_submitted_units_exit_zero"] else 1
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"targeted_rerun=stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
