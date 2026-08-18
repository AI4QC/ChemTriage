#!/usr/bin/env python3
"""Compare frozen benchmark conditions and evaluate the pre-registered gates.

Reads the scorer's reports — one per condition per repeat — and produces the
things the protocol asks for, so nobody has to count across 4 conditions x 10
samples x 3 repeats by hand:

* per-repeat terminal accuracy, hard failures, cost, calls and latency;
* the paired win/loss table against a reference condition;
* new hard failures relative to the reference, with the protocol's re-run rule;
* verdicts for gates A, B and C.

Gate definitions live in docs/experiments/FIXED_HETEROGENEOUS_PROTOCOL.md. This
script implements them; it does not get to reinterpret them.

    python scripts/compare_benchmark_conditions.py \
        --run M-Homo-Sol results/homo_r1.json --run M-Homo-Sol results/homo_r2.json \
        --run M-Hetero-Fixed results/het_r1.json --run M-Hetero-Fixed results/het_r2.json
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REFERENCE_DEFAULT = "M-Homo-Sol"


@dataclass
class Run:
    """One complete pass of one condition over the sample set."""

    condition: str
    path: Path
    report: dict[str, Any]

    @property
    def samples(self) -> dict[str, dict[str, Any]]:
        return {item["sample_id"]: item for item in self.report.get("samples", [])}

    @property
    def terminal_correct_count(self) -> int:
        return sum(
            1 for item in self.report.get("samples", [])
            if item.get("terminal_correct") is True
        )

    @property
    def hard_failure_count(self) -> int:
        return sum(
            1 for item in self.report.get("samples", [])
            if item.get("hard_failures")
        )

    @property
    def execution_failure_count(self) -> int:
        return sum(
            1 for item in self.report.get("samples", [])
            if item.get("execution_failure")
        )

    def metric_total(self, name: str) -> float:
        total = 0.0
        for item in self.report.get("samples", []):
            value = (item.get("run_metrics") or {}).get(name)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total += float(value)
        return round(total, 6)

    def conditions_recorded(self) -> set[str]:
        """Profile names stamped into the samples of this run."""
        names: set[str] = set()
        for item in self.report.get("samples", []):
            recorded = (item.get("run_metrics") or {}).get("condition")
            names.add(str((recorded or {}).get("profile")) if recorded else "<none>")
        return names

    def binding_violations(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for item in self.report.get("samples", []):
            for violation in (item.get("run_metrics") or {}).get(
                "model_binding_violations", []
            ) or []:
                found.append({"sample_id": item["sample_id"], **violation})
        return found

    def models_used(self) -> dict[str, set[str]]:
        by_role: dict[str, set[str]] = defaultdict(set)
        for item in self.report.get("samples", []):
            for call in (item.get("run_metrics") or {}).get("calls", []) or []:
                role = str(call.get("agent_key") or "unknown")
                by_role[role].add(str(call.get("actual_model") or "?"))
        return dict(by_role)


@dataclass
class Condition:
    name: str
    runs: list[Run] = field(default_factory=list)


def _load(condition: str, path: Path) -> Run:
    report = json.loads(path.read_text(encoding="utf-8"))
    if "samples" not in report:
        raise SystemExit(f"{path}: not a scorer report (no 'samples')")
    return Run(condition=condition, path=path, report=report)


def paired_table(reference: Run, other: Run) -> dict[str, list[str]]:
    """Four-way split of one repeat against the reference repeat."""
    ref_samples, other_samples = reference.samples, other.samples
    buckets: dict[str, list[str]] = {
        "both_correct": [],
        "reference_only": [],   # candidate lost ground
        "candidate_only": [],   # candidate's unique gain
        "both_wrong": [],
    }
    for sample_id in sorted(set(ref_samples) & set(other_samples)):
        ref_ok = ref_samples[sample_id].get("terminal_correct") is True
        other_ok = other_samples[sample_id].get("terminal_correct") is True
        if ref_ok and other_ok:
            buckets["both_correct"].append(sample_id)
        elif ref_ok:
            buckets["reference_only"].append(sample_id)
        elif other_ok:
            buckets["candidate_only"].append(sample_id)
        else:
            buckets["both_wrong"].append(sample_id)
    return buckets


def new_hard_failures(reference: Condition, candidate: Condition) -> dict[str, int]:
    """Per sample, how many candidate repeats add a hard failure the reference never has.

    The reference is pooled across its repeats: a failure the reference produces
    in any repeat is one the reference is capable of, so it is not new.
    """
    reference_failures: dict[str, set[str]] = defaultdict(set)
    for run in reference.runs:
        for sample_id, item in run.samples.items():
            reference_failures[sample_id].update(item.get("hard_failures") or [])

    counts: dict[str, int] = defaultdict(int)
    for run in candidate.runs:
        for sample_id, item in run.samples.items():
            added = set(item.get("hard_failures") or []) - reference_failures[sample_id]
            if added:
                counts[sample_id] += 1
    return dict(counts)


def gate_b(reference: Condition, candidate: Condition) -> dict[str, Any]:
    """New hard-failure regression stop, per protocol section 4.B."""
    counts = new_hard_failures(reference, candidate)
    repeats = max(len(candidate.runs), 1)
    systematic = sorted(s for s, n in counts.items() if n * 3 >= repeats * 2)
    single = sorted(s for s, n in counts.items() if s not in systematic and n >= 1)

    stop_reasons: list[str] = []
    if systematic:
        stop_reasons.append(
            f"new hard failure recurred in >=2/3 repeats on: {', '.join(systematic)}"
        )
    # Clause 3 counts only samples confirmed by the re-run rule. Single
    # occurrences are pending until those re-runs happen, so they cannot yet
    # trigger a stop; they are reported for the operator to resolve.
    if len(systematic) >= 2:
        stop_reasons.append(
            f"{len(systematic)} distinct samples show a confirmed new hard failure"
        )
    return {
        "stop": bool(stop_reasons),
        "reasons": stop_reasons,
        "confirmed_samples": systematic,
        "pending_rerun_samples": single,
        "per_sample_repeat_counts": counts,
    }


def gate_c(reference: Condition, candidate: Condition, sample_count: int) -> dict[str, Any]:
    """Utility continue gate, anchored on this round's reference, per section 4.C."""
    ref_perfect = bool(reference.runs) and all(
        run.terminal_correct_count == sample_count for run in reference.runs
    )
    ref_hf = {run.path.name: run.hard_failure_count for run in reference.runs}
    ref_best_hf = min(ref_hf.values()) if ref_hf else 0
    ref_best_terminal = max(
        (run.terminal_correct_count for run in reference.runs), default=0
    )
    ref_cost = min(
        (run.metric_total("priced_cost_usd") for run in reference.runs), default=0.0
    )

    def ceiling_branch(run: Run) -> bool:
        return (
            run.terminal_correct_count == sample_count
            and run.metric_total("priced_cost_usd") < ref_cost
        )

    def normal_branch(run: Run) -> bool:
        hf = run.hard_failure_count
        terminal = run.terminal_correct_count
        cost = run.metric_total("priced_cost_usd")
        return (
            hf < ref_best_hf
            or (terminal > ref_best_terminal and hf <= ref_best_hf)
            or (hf == ref_best_hf and terminal == ref_best_terminal and cost < ref_cost)
        )

    branch = "reference_at_ceiling" if ref_perfect else "reference_below_ceiling"
    predicate = ceiling_branch if ref_perfect else normal_branch
    satisfied = [run.path.name for run in candidate.runs if predicate(run)]
    passes = len(satisfied) * 3 >= max(len(candidate.runs), 1) * 2
    return {
        "branch": branch,
        "continue": passes,
        "satisfying_repeats": satisfied,
        "repeats": len(candidate.runs),
        "reference_best_terminal": ref_best_terminal,
        "reference_best_hard_failures": ref_best_hf,
        "reference_min_cost_usd": ref_cost,
    }


def gate_a(conditions: dict[str, Condition]) -> dict[str, Any]:
    """Validity gate: anything here means the run is void, not a negative result."""
    problems: list[str] = []
    for name, condition in sorted(conditions.items()):
        for run in condition.runs:
            violations = run.binding_violations()
            if violations:
                problems.append(
                    f"{name}/{run.path.name}: {len(violations)} model-binding "
                    f"violations, e.g. {violations[0]}"
                )
            if run.execution_failure_count:
                problems.append(
                    f"{name}/{run.path.name}: {run.execution_failure_count} "
                    "execution failures"
                )
            recorded = run.conditions_recorded()
            if recorded and recorded != {name}:
                problems.append(
                    f"{name}/{run.path.name}: samples were produced under "
                    f"{sorted(recorded)}, not {name!r} — a run without --profile "
                    "or under another condition cannot be compared here"
                )
            coverage = run.report.get("coverage") or {}
            if coverage.get("complete") is False:
                problems.append(
                    f"{name}/{run.path.name}: incomplete coverage, missing "
                    f"{coverage.get('missing_sample_ids')}"
                )
    return {"valid": not problems, "problems": problems}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--run", nargs=2, action="append", metavar=("CONDITION", "SCORE_JSON"),
        required=True, help="Repeat once per condition per repeat.",
    )
    parser.add_argument("--reference", default=REFERENCE_DEFAULT)
    parser.add_argument("--output", type=Path, help="Write the full comparison as JSON.")
    args = parser.parse_args()

    conditions: dict[str, Condition] = {}
    for name, path in args.run:
        conditions.setdefault(name, Condition(name)).runs.append(_load(name, Path(path)))

    if args.reference not in conditions:
        raise SystemExit(
            f"reference condition {args.reference!r} not among: {', '.join(sorted(conditions))}"
        )
    reference = conditions[args.reference]
    sample_count = max(
        (len(run.samples) for run in reference.runs), default=0
    )

    validity = gate_a(conditions)
    print(f"gate_A_validity={'pass' if validity['valid'] else 'VOID'}")
    for problem in validity["problems"]:
        print(f"  ! {problem}")

    print("\n=== per repeat ===")
    # `terminal` here is correct-over-every-sample. The scorer's own
    # `terminal_accuracy` is correct-over-*scored*-samples, which excludes
    # execution failures from its denominator and therefore rises when a
    # condition crashes more. Both numbers are defensible in isolation and they
    # are not comparable, so the failure count sits next to the ratio rather
    # than being left for a reader of score.json to discover.
    header = (
        f"{'condition':<18} {'repeat':<22} {'terminal':>9} {'exec_fail':>9} "
        f"{'hardfail':>9} {'USD':>10} {'calls':>7}"
    )
    print(header)
    for name, condition in sorted(conditions.items()):
        for run in condition.runs:
            print(
                f"{name:<18} {run.path.name:<22} "
                f"{run.terminal_correct_count:>4}/{sample_count:<4} "
                f"{run.execution_failure_count:>9} "
                f"{run.hard_failure_count:>9} "
                f"{run.metric_total('priced_cost_usd'):>10.4f} "
                f"{int(run.metric_total('api_calls')):>7}"
            )
    failures = {
        name: sum(run.execution_failure_count for run in condition.runs)
        for name, condition in conditions.items()
    }
    if len(set(failures.values())) > 1:
        print(
            "  ! execution failures are not evenly spread: "
            + ", ".join(f"{k}={v}" for k, v in sorted(failures.items()))
        )
        print(
            "    a condition that fails more has fewer scored samples, so any "
            "metric averaged over scored samples flatters it. The ratio above "
            "uses every sample; score.json's terminal_accuracy does not."
        )

    summary: dict[str, Any] = {
        "reference": args.reference,
        "sample_count": sample_count,
        "gate_A": validity,
        "conditions": {},
    }

    for name, condition in sorted(conditions.items()):
        entry: dict[str, Any] = {
            "repeats": len(condition.runs),
            "terminal_correct_per_repeat": [r.terminal_correct_count for r in condition.runs],
            "hard_failures_per_repeat": [r.hard_failure_count for r in condition.runs],
            "usd_per_repeat": [r.metric_total("priced_cost_usd") for r in condition.runs],
            "models_used": {
                role: sorted(models)
                for role, models in sorted(condition.runs[0].models_used().items())
            } if condition.runs else {},
        }
        if name != args.reference:
            if len(condition.runs) != len(reference.runs):
                print(
                    f"  ! {name} has {len(condition.runs)} repeats and "
                    f"{args.reference} has {len(reference.runs)}; the paired "
                    "table only covers the overlapping ones"
                )
            entry["paired_repeat_count"] = min(len(reference.runs), len(condition.runs))
            entry["paired_vs_reference"] = [
                paired_table(ref_run, cand_run)
                for ref_run, cand_run in zip(reference.runs, condition.runs)
            ]
            entry["gate_B"] = gate_b(reference, condition)
            entry["gate_C"] = gate_c(reference, condition, sample_count)
        summary["conditions"][name] = entry

    for name, entry in summary["conditions"].items():
        if name == args.reference:
            continue
        print(f"\n=== {name} vs {args.reference} ===")
        for index, table in enumerate(entry["paired_vs_reference"], start=1):
            print(
                f"  repeat {index}: both_correct={len(table['both_correct'])} "
                f"candidate_only={len(table['candidate_only'])} "
                f"reference_only={len(table['reference_only'])} "
                f"both_wrong={len(table['both_wrong'])}"
            )
            if table["candidate_only"]:
                print(f"    gained: {', '.join(table['candidate_only'])}")
            if table["reference_only"]:
                print(f"    lost  : {', '.join(table['reference_only'])}")
        gate_b_result = entry["gate_B"]
        print(f"  gate_B={'STOP' if gate_b_result['stop'] else 'pass'}")
        for reason in gate_b_result["reasons"]:
            print(f"    ! {reason}")
        if gate_b_result["pending_rerun_samples"]:
            print(
                "    pending re-run (single occurrence, run 2 more): "
                + ", ".join(gate_b_result["pending_rerun_samples"])
            )
        gate_c_result = entry["gate_C"]
        print(
            f"  gate_C={'continue' if gate_c_result['continue'] else 'STOP'} "
            f"branch={gate_c_result['branch']} "
            f"satisfying={len(gate_c_result['satisfying_repeats'])}/{gate_c_result['repeats']}"
        )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print(f"\nwritten={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
