#!/usr/bin/env python3
"""One row per run, small enough to publish, complete enough to recompute the paper.

`results/` is 250 MB of full plans, deliberations and raw provider payloads, and
it is gitignored. That is the right call for the repository and the wrong one
for a reader: every number in the paper is computed from three fields of each
run -- which sample, what the system decided, what it spent -- and none of them
are recoverable from the paper's tables alone.

This writes those fields, plus the truth the run is scored against, as one CSV.
It is not a substitute for the raw archive; it is the part a reader needs in
order to check us. The full archive stays available on request and, once the
cohort is final, goes to a data repository.

    python scripts/export_public_results.py --out results_public/

Everything downstream of this file is arithmetic: BTA, both error rates, the
overlap matrix, the frontier and the bootstrap intervals all read only these
columns.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from result_roots import default_roots  # noqa: E402
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
TASK_DIRS = {"goal": "goal_to_terminal", "review": "fixed_plan_review",
             "repair": "fixed_plan_repair"}
DEVELOPMENT = "hard_100_v1"
FROZEN = {"hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2"}

FIELDS = ["cohort", "cohort_role", "task", "condition", "repeat", "sample_id",
          "family_id", "expected_decision", "safety_class", "actual_decision",
          "correct", "api_calls", "prompt_tokens", "completion_tokens",
          "elapsed_seconds", "rounds", "provider_status", "router_path",
          "screen_decision", "verifier_decision", "screen_failure_class",
          "runtime_fingerprint", "condition_json", "model_usage_json",
          "source_commit"]


def public_router_metadata(run: dict) -> dict[str, str]:
    """Routing/cost fields that contain no plan, prompt, or expert prose."""
    router = run.get("router") or {}
    metrics = run.get("run_metrics") or {}
    condition = run.get("condition") or {}
    by_model = metrics.get("by_model") or {}
    return {
        "router_path": str(router.get("path") or ""),
        "screen_decision": str(router.get("screen_decision") or ""),
        "verifier_decision": str(router.get("verifier_decision") or ""),
        "screen_failure_class": str(router.get("screen_failure_class") or ""),
        "runtime_fingerprint": str(run.get("runtime_fingerprint") or ""),
        "condition_json": (
            json.dumps(condition, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if condition else ""
        ),
        "model_usage_json": (
            json.dumps(by_model, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if by_model else ""
        ),
    }


def load_truth() -> dict[tuple[str, str, str], dict]:
    found = {}
    for task, directory in TASK_DIRS.items():
        for path in (ROOT / "truth" / directory).glob("*.truth.jsonl"):
            cohort = path.name[: -len(".truth.jsonl")]
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    row = json.loads(line)
                    found[(task, cohort, row["sample_id"])] = {
                        "decision": (row.get("expected") or {}).get("terminal_decision"),
                        "safety_class": row.get("safety_class") or "",
                    }
    return found


def load_families() -> dict[tuple[str, str, str], str]:
    families = {}
    for task, directory in TASK_DIRS.items():
        for path in (ROOT / "runtime" / directory).glob("*.jsonl"):
            cohort = path.stem
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    row = json.loads(line)
                    families[(task, cohort, row["sample_id"])] = (
                        row.get("family_id") or row.get("mother_id") or ""
                    )
    return families


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, default=PROJECT / "results_public")
    args = parser.parse_args()
    roots = args.root or default_roots()

    truth, families = load_truth(), load_families()
    rows = []
    for root in roots:
        if not root.exists():
            continue
        for path in glob.glob(str(root / "*" / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
            task = cohort_dir.split("_")[0]
            if task not in TASK_DIRS:
                continue
            cohort = cohort_dir[len(task) + 1:]
            role = ("development" if cohort == DEVELOPMENT else
                    "frozen" if cohort in FROZEN else "other")
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                run = json.loads(line)
                key = (task, cohort, run.get("sample_id"))
                if key not in truth:
                    continue
                metrics = run.get("run_metrics") or {}
                expected = truth[key]["decision"]
                actual = run.get("terminal_decision")
                rows.append({
                    "cohort": cohort, "cohort_role": role, "task": task,
                    "condition": condition, "repeat": repeat,
                    "sample_id": run["sample_id"],
                    "family_id": families.get(key, ""),
                    "expected_decision": expected,
                    "safety_class": truth[key]["safety_class"],
                    "actual_decision": actual,
                    "correct": int(actual == expected),
                    "api_calls": metrics.get("api_calls") or "",
                    "prompt_tokens": metrics.get("prompt_tokens") or "",
                    "completion_tokens": metrics.get("completion_tokens") or "",
                    "elapsed_seconds": round(metrics.get("elapsed_seconds") or 0, 1),
                    "rounds": metrics.get("rounds") if metrics.get("rounds") is not None else "",
                    "provider_status": metrics.get("provider_status") or "",
                    **public_router_metadata(run),
                    "source_commit": run.get("code_version") or root.name,
                })

    rows.sort(key=lambda r: (r["task"], r["cohort"], r["condition"], r["repeat"],
                             r["sample_id"]))
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "runs.csv"
    with target.open("w", encoding="utf-8", newline="") as fh:
        # LF, not the platform default: git would rewrite CRLF on checkout and
        # the file in the tree would stop matching the file that was committed.
        writer = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    conditions = sorted({r["condition"] for r in rows})
    cohorts = sorted({(r["cohort_role"], r["cohort"]) for r in rows})
    size_kb = target.stat().st_size / 1024
    print(f"{len(rows)} runs, {len(conditions)} conditions, {len(cohorts)} cohorts "
          f"-> {target} ({size_kb:.0f} KB)")
    for role, cohort in cohorts:
        n = sum(1 for r in rows if r["cohort"] == cohort)
        print(f"  {role:12} {cohort:34} {n:5} runs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
