#!/usr/bin/env python3
"""Rebuild every predictions.jsonl from the raw records already on disk.

A refill that ran without the merge fix wrote its own subset over the whole
file. The raw records survive, and `--resume-existing` reconstructs a prediction
from one through the same production path, so nothing has to be bought again.

Only the ids whose raw is actually reusable are passed, so the runner makes no
network call at all -- feeding it the whole cohort makes it try to buy the rest,
and against a closed port each attempt still costs a retry chain.
"""
import importlib.util, json, shlex, subprocess, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("r", "scripts/run_plan_benchmark_v1.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

assert hasattr(runner, "_merged_with_existing"), "runner is missing the merge fix"
code_version = runner._code_version()
print(f"code_version={code_version}")

total_before = total_after = 0
for d in sorted(Path("results/main").glob("*/*/r*")):
    raw_dir, pred = d / "raw", d / "predictions.jsonl"
    if not raw_dir.is_dir():
        continue
    have = 0
    if pred.is_file():
        have = sum(1 for line in pred.open(encoding="utf-8-sig") if line.strip())
    reusable = []
    condition = None
    for path in sorted(raw_dir.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if condition is None:
            condition = record.get("condition")
        if runner._raw_record_is_reusable(record, record.get("condition"), code_version):
            reusable.append(record["sample_id"])
    total_before += have
    if len(reusable) <= have:
        total_after += have
        continue
    cohort_dir, cond, rep = d.parts[-3], d.parts[-2], d.parts[-1]
    task = cohort_dir.split("_")[0]
    cohort = cohort_dir[len(task) + 1:]
    system = "single-agent" if cond.startswith("S-") else "chemconsensus"
    cmd = [".venv/bin/python", "scripts/run_plan_benchmark_v1.py",
           "--system", system, "--task", task, "--cohort", cohort,
           "--profile", cond, "--env-file", "/tmp/rebuild.env",
           "--resume-existing", "--continue-on-error",
           "--output", str(pred), "--raw-dir", str(raw_dir)]
    for sample_id in reusable:
        cmd += ["--sample-id", sample_id]
    log = (d / "rebuild.log").open("w", encoding="utf-8")
    subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    log.close()
    now = sum(1 for line in pred.open(encoding="utf-8-sig") if line.strip())
    total_after += now
    print(f"{cohort_dir}/{cond}/{rep}  {have} -> {now}  (raw 可复用 {len(reusable)})")
print(f"\n总计 {total_before} -> {total_after}")
