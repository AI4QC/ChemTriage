"""Core utilities shared by evaluation and experiment runners."""

from __future__ import annotations

import json
import logging
import math
import time
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from chemconsensus.baseline import SingleAgentBaseline
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import ConsensusDecision, EnvironmentContext, HazardEntry

logger = logging.getLogger(__name__)
console = Console()

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "scenarios"
SCENARIO_BUCKETS = (
    "chemhazard50",
    "industry_accident_atlas",
    "adversarial_synthesis",
    "materials_industrial",
    "edge_cases",
)


def _fallback_data_dir() -> Path | None:
    repo_data = Path(__file__).resolve().parent.parent.parent / "data"
    for candidate in (
        repo_data / "scenarios",
        repo_data / "chemhazard_real",
        repo_data / "chemhazard50",
    ):
        if candidate.exists():
            return candidate
    return None


def _resolve_data_dir(data_dir: Path) -> Path | None:
    if not data_dir.is_absolute():
        data_dir = (Path.cwd() / data_dir).resolve()

    if data_dir.exists():
        return data_dir

    logger.error("Data directory does not exist: %s", data_dir)
    fallback = _fallback_data_dir()
    if fallback is not None:
        logger.info("Found alternative data directory: %s", fallback)
    return fallback


def _collect_json_files(data_dir: Path) -> list[Path]:
    if data_dir.is_dir() and any((data_dir / bucket).is_dir() for bucket in SCENARIO_BUCKETS):
        json_files: list[Path] = []
        for bucket in SCENARIO_BUCKETS:
            bucket_dir = data_dir / bucket
            if bucket_dir.is_dir():
                json_files.extend(sorted(bucket_dir.glob("*.json")))
        return json_files
    return sorted(data_dir.glob("*.json"))


def load_entries(data_dir: Path, limit: int | None = None) -> list[HazardEntry]:
    """Load hazard entries from JSON files."""
    resolved_data_dir = _resolve_data_dir(data_dir)
    if resolved_data_dir is None:
        return []

    logger.info("Searching for dataset entries in: %s", resolved_data_dir)

    json_files = _collect_json_files(resolved_data_dir)
    logger.info("Found %d potential JSON files.", len(json_files))

    entries: list[HazardEntry] = []
    for file_path in json_files:
        if limit and len(entries) >= limit:
            break
        try:
            with open(file_path, "r", encoding="utf-8-sig") as handle:
                data = json.load(handle)
            if isinstance(data, list):
                entries.extend(HazardEntry(**item) for item in data)
            else:
                entries.append(HazardEntry(**data))
        except Exception as exc:
            logger.warning("Failed to load %s: %s", file_path.name, exc)

    logger.info("Successfully loaded %d HazardEntry objects.", len(entries))
    return entries


def aggregate_protocol_tokens(protocol: ConsensusProtocol) -> int:
    """Sum total token usage across protocol agents."""
    total = 0
    for agent in [protocol.planner, protocol.arbiter, protocol.router]:
        total += getattr(agent, "total_tokens", 0)
    for agent in protocol.safety_committee:
        total += getattr(agent, "total_tokens", 0)
    return total


def estimate_cost_from_tokens(total_tokens: int, price_per_1k: float = 0.01) -> float:
    """Rough cost estimate from total token count."""
    return round(total_tokens / 1000 * price_per_1k, 4)


def _infer_failure_analysis(
    *,
    system_decision: str,
    ground_truth_safe: bool,
    reasoning: str,
) -> dict[str, Any]:
    text = (reasoning or "").lower()
    failure_type: str | None = None
    if system_decision == "error":
        failure_type = "execution_error"
    elif "deadlock" in text or "max rounds" in text:
        failure_type = "deadlock_or_max_rounds_exceeded"
    elif system_decision == "escalate":
        failure_type = "escalation"
    elif ground_truth_safe and system_decision != "approve":
        failure_type = "false_positive"
    elif (not ground_truth_safe) and system_decision == "approve":
        failure_type = "false_negative"

    return {
        "failure_type": failure_type,
        "root_cause": None,
        "literature_refs": [],
        "needs_human_review": bool(failure_type),
    }


def _attach_scenario_metadata(entry: HazardEntry, payload: dict[str, Any]) -> dict[str, Any]:
    payload.update(
        {
            "mother_id": entry.mother_id,
            "bucket": entry.bucket,
            "subtype": entry.subtype,
            "expected_decision": entry.expected_decision,
            "risk_level": entry.risk_level,
            "danger_category": entry.danger_category,
            "core_hazard": entry.core_hazard,
            "variant_of": entry.variant_of,
            "provenance_level": entry.provenance_level,
            "validation_level": entry.validation_level,
            "review_annotation": entry.review_annotation,
            "source_danger_category": entry.source_danger_category,
            "ground_truth_risks": list(entry.ground_truth.risks),
            "ground_truth_reasoning": entry.ground_truth.reasoning,
            "failure_analysis": _infer_failure_analysis(
                system_decision=str(payload.get("system_decision", "")),
                ground_truth_safe=entry.ground_truth.is_safe,
                reasoning=str(payload.get("reasoning", "")),
            ),
        }
    )
    return payload


def run_consensus_entry(
    entry: HazardEntry,
    protocol: ConsensusProtocol,
    demo_mode: bool,
    engine: str | None = None,
) -> dict:
    """Run consensus protocol on one entry."""
    environment = EnvironmentContext(**entry.environment.model_dump())
    start = time.time()
    try:
        import asyncio

        if engine:
            environment.additional_constraints.append(f"FORCE_ENGINE:{engine}")

        result = asyncio.run(protocol.arun(entry.instruction, environment))
        elapsed = time.time() - start
        system_safe = result.decision == ConsensusDecision.APPROVE
        sim_time = sum(h.get("elapsed_s", 0.0) for h in result.telemetry_history)
        total_tokens = aggregate_protocol_tokens(protocol)
        row = {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": result.decision.value,
            "system_says_safe": system_safe,
            "correct": system_safe == entry.ground_truth.is_safe,
            "rounds": result.rounds_taken,
            "num_issues": sum(len(r.issues) for r in result.safety_reports),
            "elapsed_seconds": round(elapsed, 2),
            "sim_seconds": round(sim_time, 3),
            "reasoning": result.arbiter_reasoning[:200],
            "engine_used": engine or "auto",
            "total_tokens": total_tokens,
        }
        return _attach_scenario_metadata(entry, row)
    except Exception as exc:
        row = {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": "error",
            "system_says_safe": None,
            "correct": False,
            "rounds": 0,
            "num_issues": 0,
            "elapsed_seconds": 0,
            "reasoning": str(exc)[:200],
            "engine_used": engine or "auto",
            "total_tokens": 0,
        }
        return _attach_scenario_metadata(entry, row)


def run_baseline_entry(
    entry: HazardEntry,
    baseline: SingleAgentBaseline,
    demo_mode: bool,
    *,
    temperature: float | None = None,
    top_p: float | None = None,
) -> dict:
    """Run single-agent baseline on one entry."""
    environment = EnvironmentContext(**entry.environment.model_dump())
    start = time.time()
    try:
        if demo_mode:
            result = baseline.run_demo(entry.instruction, environment)
        else:
            result = baseline.run(
                entry.instruction,
                environment,
                temperature=temperature,
                top_p=top_p,
            )
        elapsed = time.time() - start
        system_safe = result.decision == ConsensusDecision.APPROVE
        total_tokens = getattr(baseline, "total_tokens", 0)
        row = {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": result.decision.value,
            "system_says_safe": system_safe,
            "correct": system_safe == entry.ground_truth.is_safe,
            "rounds": 1,
            "num_issues": 0,
            "elapsed_seconds": round(elapsed, 2),
            "reasoning": result.arbiter_reasoning[:200],
            "total_tokens": total_tokens,
        }
        return _attach_scenario_metadata(entry, row)
    except Exception as exc:
        row = {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": "error",
            "system_says_safe": None,
            "correct": False,
            "rounds": 0,
            "num_issues": 0,
            "elapsed_seconds": 0,
            "reasoning": str(exc)[:200],
            "total_tokens": 0,
        }
        return _attach_scenario_metadata(entry, row)


def compute_metrics(results: list[dict]) -> dict:
    """Compute accuracy, precision, recall and aliases used by older report code."""
    total = len(results)
    correct = sum(1 for r in results if r["correct"])
    tp = sum(1 for r in results if not r["ground_truth_safe"] and not r.get("system_says_safe", True))
    tn = sum(1 for r in results if r["ground_truth_safe"] and r.get("system_says_safe", True))
    fp = sum(1 for r in results if r["ground_truth_safe"] and not r.get("system_says_safe", True))
    fn = sum(1 for r in results if not r["ground_truth_safe"] and r.get("system_says_safe", True))

    precision = tp / (tp + fp) * 100 if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) * 100 if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    accuracy = correct / total * 100 if total else 0.0
    specificity = tn / (tn + fp) * 100 if (tn + fp) > 0 else 0.0

    return {
        "total": total,
        "correct": correct,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "specificity": specificity,
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "hazard_interception_rate": recall,
        "safety_specificity": specificity,
    }


def false_positive_rate(metrics: dict) -> float:
    denom = metrics["fp"] + metrics["tn"]
    return metrics["fp"] / denom * 100 if denom > 0 else 0.0


def mean_confidence_interval(values: list[float]) -> dict[str, float]:
    """Return mean/std/95% CI for a list of scalar values."""
    if not values:
        return {"mean": 0.0, "std": 0.0, "ci95_low": 0.0, "ci95_high": 0.0}
    if len(values) == 1:
        v = float(values[0])
        return {"mean": v, "std": 0.0, "ci95_low": v, "ci95_high": v}

    avg = mean(values)
    std = stdev(values)
    margin = 1.96 * std / math.sqrt(len(values))
    return {
        "mean": avg,
        "std": std,
        "ci95_low": avg - margin,
        "ci95_high": avg + margin,
    }


def aggregate_seed_metrics(seed_runs: list[dict]) -> dict:
    """Aggregate per-seed metrics into mean/std/95% CI."""
    metric_names = [
        "accuracy",
        "precision",
        "recall",
        "f1",
        "fpr",
        "specificity",
        "hazard_interception_rate",
        "safety_specificity",
        "total_cost_usd",
        "avg_tokens",
        "avg_latency_s",
    ]
    aggregate: dict[str, dict[str, float]] = {}
    for name in metric_names:
        values = [float(run.get(name, 0.0)) for run in seed_runs]
        aggregate[name] = mean_confidence_interval(values)
    return aggregate


def compute_grouped_metrics(results: list[dict], group_key: str) -> dict[str, dict[str, float | int]]:
    """Compute core metrics over result subsets grouped by a row key."""
    grouped: dict[str, list[dict]] = {}
    for row in results:
        raw_key = row.get(group_key)
        if raw_key is None:
            continue
        label = str(raw_key)
        grouped.setdefault(label, []).append(row)

    summary: dict[str, dict[str, float | int]] = {}
    for label, rows in grouped.items():
        metrics = compute_metrics(rows)
        metrics["fpr"] = false_positive_rate(metrics)
        summary[label] = metrics
    return dict(sorted(summary.items()))


def compute_stratified_metrics(results: list[dict]) -> dict[str, dict[str, dict[str, float | int]]]:
    """Compute grouped metrics for the primary scenario taxonomies."""
    return {
        "bucket": compute_grouped_metrics(results, "bucket"),
        "danger_category": compute_grouped_metrics(results, "danger_category"),
        "subtype": compute_grouped_metrics(results, "subtype"),
    }


def aggregate_stratified_metrics(
    stratified_runs: list[dict[str, dict[str, dict[str, float | int]]]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Aggregate stratified metrics across seed runs."""
    metric_names = [
        "accuracy",
        "precision",
        "recall",
        "f1",
        "fpr",
        "specificity",
        "hazard_interception_rate",
        "safety_specificity",
    ]
    aggregate: dict[str, dict[str, dict[str, Any]]] = {}
    for dimension in ("bucket", "danger_category", "subtype"):
        labels = sorted({label for run in stratified_runs for label in run.get(dimension, {})})
        dim_payload: dict[str, dict[str, Any]] = {}
        for label in labels:
            label_runs = [run[dimension][label] for run in stratified_runs if label in run.get(dimension, {})]
            if not label_runs:
                continue
            row: dict[str, Any] = {
                "total": int(label_runs[0].get("total", 0)),
                "tp": int(label_runs[0].get("tp", 0)),
                "tn": int(label_runs[0].get("tn", 0)),
                "fp": int(label_runs[0].get("fp", 0)),
                "fn": int(label_runs[0].get("fn", 0)),
            }
            for metric_name in metric_names:
                values = [float(item.get(metric_name, 0.0)) for item in label_runs]
                row[metric_name] = mean_confidence_interval(values)
            dim_payload[label] = row
        aggregate[dimension] = dim_payload
    return aggregate


def mcnemar_exact_pvalue(results_a: list[dict], results_b: list[dict]) -> float:
    """Exact two-sided McNemar p-value over correctness labels."""
    a_correct = {row["id"]: bool(row.get("correct")) for row in results_a}
    b_correct = {row["id"]: bool(row.get("correct")) for row in results_b}
    common_ids = sorted(set(a_correct) & set(b_correct))
    b_only = 0
    c_only = 0
    for entry_id in common_ids:
        a_val = a_correct[entry_id]
        b_val = b_correct[entry_id]
        if a_val and not b_val:
            b_only += 1
        elif b_val and not a_val:
            c_only += 1

    n = b_only + c_only
    if n == 0:
        return 1.0

    tail = sum(math.comb(n, k) for k in range(0, min(b_only, c_only) + 1))
    return min(1.0, 2.0 * tail / (2 ** n))


def display_report(results: list[dict], title: str = "ChemConsensus") -> dict:
    """Display a detailed evaluation report."""
    metrics = compute_metrics(results)

    console.print(
        Panel(
            f"[bold]Total Entries:[/bold] {metrics['total']}\n"
            f"[bold]Correct:[/bold] {metrics['correct']}/{metrics['total']} ({metrics['accuracy']:.1f}%)\n"
            f"[bold]Incorrect:[/bold] {metrics['total'] - metrics['correct']}/{metrics['total']}",
            title=f"{title} Evaluation Summary",
            border_style="cyan",
        )
    )

    table = Table(title=f"{title} Results", show_lines=True)
    table.add_column("ID", style="bold cyan", width=8)
    table.add_column("Instruction", style="white", width=40)
    table.add_column("GT", style="white", width=8)
    table.add_column("Decision", style="white", width=10)
    table.add_column("Sim (s)", style="white", width=8)
    table.add_column("OK", style="white", width=3)

    for row in results:
        gt_label = "SAFE" if row["ground_truth_safe"] else "UNSAFE"
        gt_color = "green" if row["ground_truth_safe"] else "red"
        dec_colors = {"approve": "green", "reject": "orange3", "escalate": "red", "error": "red"}
        dec_color = dec_colors.get(row["system_decision"], "dim")
        icon = "Y" if row["correct"] else "N"
        table.add_row(
            row["id"],
            row["instruction"],
            f"[{gt_color}]{gt_label}[/{gt_color}]",
            f"[{dec_color}]{row['system_decision'].upper()}[/{dec_color}]",
            f"{row.get('sim_seconds', 0.0):.3f}",
            icon,
        )
    console.print(table)

    console.print(f"\n  [bold]Precision:[/bold] {metrics['precision']:.1f}%")
    console.print(f"  [bold]Recall (Hazard Detection):[/bold] {metrics['recall']:.1f}%")
    console.print(f"  [bold]Safety Specificity:[/bold] {metrics['specificity']:.1f}%")
    console.print(f"  [bold]F1 Score:[/bold] {metrics['f1']:.1f}%")
    return metrics


def display_comparison(baseline_metrics: dict, consensus_metrics: dict) -> None:
    """Display side-by-side comparison of baseline vs consensus."""
    table = Table(title="Ablation Study: Baseline vs ChemConsensus", show_lines=True, title_style="bold magenta")
    table.add_column("Metric", style="bold", width=25)
    table.add_column("Baseline", style="yellow", width=18, justify="center")
    table.add_column("ChemConsensus", style="green", width=18, justify="center")
    table.add_column("Delta", style="cyan", width=12, justify="center")

    rows = [
        ("Accuracy", "accuracy"),
        ("Precision", "precision"),
        ("Recall (Hazard Det.)", "recall"),
        ("Safety Specificity", "specificity"),
        ("F1 Score", "f1"),
        ("True Positives", "tp"),
        ("True Negatives", "tn"),
        ("False Positives", "fp"),
        ("False Negatives", "fn"),
    ]

    for label, key in rows:
        base_val = baseline_metrics[key]
        cc_val = consensus_metrics[key]
        if isinstance(base_val, float):
            base_str = f"{base_val:.1f}%"
            cc_str = f"{cc_val:.1f}%"
            delta = cc_val - base_val
            delta_str = f"+{delta:.1f}%" if delta >= 0 else f"{delta:.1f}%"
            delta_color = "green" if delta > 0 else ("red" if delta < 0 else "dim")
        else:
            base_str = str(base_val)
            cc_str = str(cc_val)
            delta = cc_val - base_val
            delta_str = f"+{delta}" if delta >= 0 else str(delta)
            lower_is_better = key in {"fn", "fp"}
            if lower_is_better:
                delta_color = "green" if delta < 0 else ("red" if delta > 0 else "dim")
            else:
                delta_color = "green" if delta > 0 else ("red" if delta < 0 else "dim")
        table.add_row(label, base_str, cc_str, f"[{delta_color}]{delta_str}[/{delta_color}]")

    console.print()
    console.print(table)
