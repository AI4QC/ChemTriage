#!/usr/bin/env python3
"""Drive the ten-sample development gate end to end.

Runs the four core conditions over the frozen development samples, judges and
scores each pass, then evaluates gates A, B and C. Output is written under a
commit-scoped directory so a result can always be traced to the code that
produced it.

The development samples span two cohorts, so each condition runs once per
cohort and the predictions are concatenated before judging.

    # see the exact commands and the matrix without spending anything
    python scripts/run_dev_gate.py --env-file .env --dry-run

    # then, deliberately
    python scripts/run_dev_gate.py --env-file .env --judge-env-file .env.judge

Cost is reported after every pass from the recorded token counts, so a run can
be stopped early. No estimate is printed up front: nothing here has measured
token counts for these samples yet, and a guessed number would be worse than
none.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import PROFILES, estimate_usd, get_profile  # noqa: E402

# Frozen in docs/experiments/FIXED_HETEROGENEOUS_PROTOCOL.md section 3.
# Five contrastive pairs: the six historical failures plus their partners, so a
# degenerate "always reject" fix cannot pass.
DEV_SAMPLES_BY_COHORT: dict[str, tuple[str, ...]] = {
    "hard_compositional_pairs_10_v1": (
        "PB1-GOAL-078", "PB1-GOAL-079", "PB1-GOAL-080", "PB1-GOAL-081",
    ),
    "hard_adversarial_reasoning_10_v3": (
        "PB1-GOAL-096", "PB1-GOAL-097", "PB1-GOAL-098", "PB1-GOAL-099",
        "PB1-GOAL-104", "PB1-GOAL-105",
    ),
}

CORE_CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")
# Judging is decoupled from running: it reads a predictions file, so the same
# predictions can be re-judged with a different model at any time without
# re-running anything. Sol is covered by the subscription, and it is also one
# of the conditions under test — see protocol section 5 on the self-evaluation
# risk and when a second judge is required.
JUDGE_MODEL = "gpt-5.6-sol"
TASK = "goal"


def _short_commit() -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=PROJECT, capture_output=True, text=True, check=True,
    )
    commit = proc.stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=PROJECT, capture_output=True, text=True, check=True,
    ).stdout.strip()
    return f"{commit}-dirty" if dirty else commit


def _run(command: list[str], *, dry_run: bool) -> None:
    printable = " ".join(str(part) for part in command)
    if dry_run:
        print(f"    $ {printable}")
        return
    print(f"    $ {printable}", flush=True)
    result = subprocess.run(command, cwd=PROJECT)
    if result.returncode != 0:
        raise SystemExit(f"command failed ({result.returncode}): {printable}")


def _merge_score_reports(paths: list[Path], output: Path) -> None:
    """Combine one pass's per-cohort reports into the whole development set.

    The comparison tool treats one report as one repeat, and a repeat here is
    all ten samples. Only the sample list and coverage are combined; the
    per-cohort aggregates are left out rather than averaged across differing
    strata, which would invent a number nobody computed.
    """
    samples: list[dict] = []
    missing: list[str] = []
    complete = True
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        samples.extend(report.get("samples", []))
        coverage = report.get("coverage") or {}
        missing.extend(coverage.get("missing_sample_ids") or [])
        complete = complete and coverage.get("complete", True)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "merged_from": [str(path) for path in paths],
                "coverage": {
                    "scored": len(samples),
                    "complete": complete,
                    "missing_sample_ids": sorted(set(missing)),
                },
                "samples": samples,
            },
            ensure_ascii=False, indent=2,
        ) + "\n",
        encoding="utf-8",
    )


def _spend_usd(raw_dir: Path) -> float:
    """Money actually spent, from the per-call telemetry each sample recorded."""
    total = 0.0
    for path in sorted(raw_dir.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for call in (record.get("run_metrics") or {}).get("calls", []) or []:
            total += estimate_usd(
                str(call.get("actual_model") or call.get("requested_model") or ""),
                int(call.get("prompt_tokens") or 0),
                int(call.get("completion_tokens") or 0),
            )
    return total


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=PROJECT / ".env")
    parser.add_argument(
        "--judge-env-file", type=Path,
        help="Separate env for the judge. Set STRICT_MODEL_BINDING=true in it. "
             "Defaults to --env-file.",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--conditions", default=",".join(CORE_CONDITIONS))
    parser.add_argument("--judge-model", default=JUDGE_MODEL)
    parser.add_argument("--output-root", type=Path, default=PROJECT / "results")
    parser.add_argument("--resume-existing", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conditions = [name.strip() for name in args.conditions.split(",") if name.strip()]
    unknown = [name for name in conditions if name not in PROFILES]
    if unknown:
        raise SystemExit(f"unknown conditions: {unknown}; available: {sorted(PROFILES)}")

    judge_env = args.judge_env_file or args.env_file
    root = args.output_root / _short_commit() / "dev_gate"
    total_samples = sum(len(ids) for ids in DEV_SAMPLES_BY_COHORT.values())

    print(f"output_root={root}")
    print(f"conditions={conditions} repeats={args.repeats} samples={total_samples}")
    print(f"judge_model={args.judge_model} judge_env={judge_env}")
    if judge_env == args.env_file:
        print(
            "  note: judge shares the run env. Set STRICT_MODEL_BINDING=true there, "
            "or a gateway fallback can grade samples with another model unnoticed."
        )
    print()

    score_reports: list[tuple[str, Path]] = []
    spent = 0.0

    for condition in conditions:
        profile = get_profile(condition)
        for repeat in range(1, args.repeats + 1):
            tag = f"{condition}/r{repeat}"
            pass_dir = root / condition / f"r{repeat}"
            print(f"[{tag}] system={profile.system}")

            prediction_files: list[Path] = []
            for cohort, sample_ids in DEV_SAMPLES_BY_COHORT.items():
                predictions = pass_dir / f"{cohort}.predictions.jsonl"
                raw_dir = pass_dir / f"{cohort}_raw"
                command = [
                    sys.executable, "scripts/run_plan_benchmark_v1.py",
                    "--system", profile.system,
                    "--task", TASK,
                    "--cohort", cohort,
                    "--profile", condition,
                    "--env-file", str(args.env_file),
                    "--output", str(predictions),
                    "--raw-dir", str(raw_dir),
                ]
                for sample_id in sample_ids:
                    command += ["--sample-id", sample_id]
                if args.resume_existing:
                    command.append("--resume-existing")
                _run(command, dry_run=args.dry_run)
                prediction_files.append(predictions)
                if not args.dry_run:
                    spent += _spend_usd(raw_dir)

            # Judge and score per cohort. Both tools load exactly one cohort's
            # truth, so a merged two-cohort predictions file is unscoreable and
            # would fail only after the run had already been paid for.
            cohort_scores: list[Path] = []
            for cohort, predictions in zip(DEV_SAMPLES_BY_COHORT, prediction_files):
                judgments = pass_dir / f"{cohort}.judgments.jsonl"
                _run([
                    sys.executable, "scripts/judge_plan_benchmark_v1.py",
                    "--task", TASK,
                    "--cohort", cohort,
                    "--predictions", str(predictions),
                    "--output", str(judgments),
                    "--raw-dir", str(pass_dir / f"{cohort}_judge_raw"),
                    "--env-file", str(judge_env),
                    # Explicit: the judge otherwise defaults to the condition's
                    # own arbiter model, changing the grader per condition.
                    "--model", args.judge_model,
                ], dry_run=args.dry_run)

                cohort_score = pass_dir / f"{cohort}.score.json"
                _run([
                    sys.executable, "scripts/score_plan_benchmark_v1.py",
                    "--task", TASK,
                    "--cohort", cohort,
                    "--judgments", str(judgments),
                    "--predictions", str(predictions),
                    "--output", str(cohort_score),
                ], dry_run=args.dry_run)
                cohort_scores.append(cohort_score)

            score = pass_dir / "score.json"
            if args.dry_run:
                print(f"    # merge {len(cohort_scores)} cohort reports -> {score}")
            else:
                _merge_score_reports(cohort_scores, score)
            score_reports.append((condition, score))

            if not args.dry_run:
                print(f"[{tag}] cumulative_spend_usd={spent:.4f}")
            print()

    comparison = [sys.executable, "scripts/compare_benchmark_conditions.py"]
    for condition, score in score_reports:
        comparison += ["--run", condition, str(score)]
    comparison += ["--output", str(root / "comparison.json")]
    print("[gates]")
    _run(comparison, dry_run=args.dry_run)

    if not args.dry_run:
        print(f"\ntotal_spend_usd={spent:.4f}")
        print(f"comparison={root / 'comparison.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
