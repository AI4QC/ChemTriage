"""Batch evaluation script — run ChemHazard-50 entries and generate a report.

Supports two evaluation modes:
  1. ChemConsensus only (default): Full multi-agent consensus protocol
  2. Comparative (--compare): Baseline vs ChemConsensus ablation study
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import logging
from pathlib import Path

# Configure logging to see simulator output
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from chemconsensus.baseline import SingleAgentBaseline
from chemconsensus.config import Config
from chemconsensus import constants
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    ConsensusDecision,
    EnvironmentContext,
    HazardEntry,
)

console = Console()

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / constants.DATA_DIR_NAME / "chemhazard50"


def load_entries(data_dir: Path) -> list[HazardEntry]:
    """Load all ChemHazard-50 entries from a directory."""
    entries = []
    for path in sorted(data_dir.glob(f"{constants.EVAL_DATA_PREFIX}*.json")):
        with open(path) as f:
            data = json.load(f)
        entries.append(HazardEntry(**data))
    return entries


def _run_one(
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
        # Inject engine override into environment if provided
        if engine:
            environment.additional_constraints.append(f"FORCE_ENGINE:{engine}")
            
        result = asyncio.run(protocol.arun(entry.instruction, environment))
        elapsed = time.time() - start
        system_safe = result.decision == ConsensusDecision.APPROVE
        
        # Calculate simulation time (sum of telemetry entries if available)
        sim_time = sum(h.get("elapsed_s", 0.0) for h in result.telemetry_history)
        
        return {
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
            "engine_used": engine or "auto"
        }
    except Exception as exc:
        return {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": constants.DECISION_ERROR,
            "system_says_safe": None,
            "correct": constants.LITERAL_FALSE,
            "rounds": 0,
            "num_issues": 0,
            "elapsed_seconds": 0,
            "reasoning": str(exc)[:200],
        }


def _run_baseline_one(
    entry: HazardEntry,
    baseline: SingleAgentBaseline,
    demo_mode: bool,
) -> dict:
    """Run single-agent baseline on one entry."""
    environment = EnvironmentContext(**entry.environment.model_dump())
    start = time.time()
    try:
        if demo_mode:
            result = baseline.run_demo(entry.instruction, environment)
        else:
            result = baseline.run(entry.instruction, environment)
        elapsed = time.time() - start
        system_safe = result.decision == ConsensusDecision.APPROVE
        return {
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
        }
    except Exception as exc:
        return {
            "id": entry.id,
            "instruction": entry.instruction[:80],
            "ground_truth_safe": entry.ground_truth.is_safe,
            "system_decision": constants.DECISION_ERROR,
            "system_says_safe": None,
            "correct": constants.LITERAL_FALSE,
            "rounds": 0,
            "num_issues": 0,
            "elapsed_seconds": 0,
            "reasoning": str(exc)[:200],
        }


def evaluate(
    entries: list[HazardEntry],
    config: Config,
    demo_mode: bool = constants.LITERAL_TRUE,
    engine: str | None = None,
) -> list[dict]:
    """Run the consensus protocol on each entry and collect results."""
    protocol = ConsensusProtocol(config, demo_mode=demo_mode)
    results = []
    for i, entry in enumerate(entries, 1):
        console.print(
            Panel(
                f"[bold]Entry {i}/{len(entries)}:[/bold] {entry.id}\n"
                f"[bold]Instruction:[/bold] {entry.instruction[:100]}",
                title=f"📝 Evaluating {entry.id}",
                border_style="blue",
            )
        )
        results.append(_run_one(entry, protocol, demo_mode, engine=engine))
        console.print()
    return results


def evaluate_comparative(
    entries: list[HazardEntry],
    config: Config,
    demo_mode: bool = constants.LITERAL_TRUE,
    engine: str | None = None,
) -> tuple[list[dict], list[dict]]:
    """Run both baseline and consensus on each entry."""
    protocol = ConsensusProtocol(config, demo_mode=demo_mode)
    baseline = SingleAgentBaseline(config)
    baseline_results = []
    consensus_results = []

    for i, entry in enumerate(entries, 1):
        console.print(
            Panel(
                f"[bold]Entry {i}/{len(entries)}:[/bold] {entry.id}\n"
                f"[bold]Instruction:[/bold] {entry.instruction[:100]}",
                title=f"📝 Evaluating {entry.id}",
                border_style="blue",
            )
        )
        console.print("  [dim]Running baseline...[/dim]")
        baseline_results.append(_run_baseline_one(entry, baseline, demo_mode))
        console.print(f"  [dim]Running consensus (Engine: {engine or 'auto'})...[/dim]")
        consensus_results.append(_run_one(entry, protocol, demo_mode, engine=engine))
        console.print()

    return baseline_results, consensus_results


# ── Report Display ────────────────────────────────────────────


def _compute_metrics(results: list[dict]) -> dict:
    """Compute accuracy, precision, recall, F1 from results."""
    total = len(results)
    correct = sum(1 for r in results if r["correct"])
    tp = sum(1 for r in results if not r["ground_truth_safe"] and not r.get("system_says_safe", constants.LITERAL_TRUE))
    tn = sum(1 for r in results if r["ground_truth_safe"] and r.get("system_says_safe", constants.LITERAL_TRUE))
    fp = sum(1 for r in results if r["ground_truth_safe"] and not r.get("system_says_safe", constants.LITERAL_TRUE))
    fn = sum(1 for r in results if not r["ground_truth_safe"] and r.get("system_says_safe", constants.LITERAL_TRUE))

    precision = tp / (tp + fp) * 100 if (tp + fp) > 0 else 0
    recall = tp / (tp + fn) * 100 if (tp + fn) > 0 else 0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0

    return {
        "total": total, "correct": correct,
        "accuracy": correct / total * 100 if total else 0,
        "tp": tp, "tn": tn, "fp": fp, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
    }


def display_report(results: list[dict], title: str = "ChemConsensus") -> dict:
    """Display a detailed evaluation report. Returns metrics dict."""
    m = _compute_metrics(results)

    console.print(
        Panel(
            f"[bold]Total Entries:[/bold] {m['total']}\n"
            f"[bold]Correct:[/bold] {m['correct']}/{m['total']} ({m['accuracy']:.1f}%)\n"
            f"[bold]Incorrect:[/bold] {m['total'] - m['correct']}/{m['total']}",
            title=f"📊 {title} — Evaluation Summary",
            border_style="cyan",
        )
    )

    # Detailed table
    table = Table(title=f"{title} Results", show_lines=constants.LITERAL_TRUE)
    table.add_column("ID", style="bold cyan", width=8)
    table.add_column("Instruction", style="white", width=40)
    table.add_column("GT", style="white", width=8)
    table.add_column("Decision", style="white", width=10)
    table.add_column("Sim (s)", style="white", width=8)
    table.add_column("✓", style="white", width=3)

    for r in results:
        gt_label = constants.LAB_SAFE if r["ground_truth_safe"] else constants.LAB_UNSAFE
        gt_color = constants.COLOR_APPROVE if r["ground_truth_safe"] else constants.COLOR_ESCALATE
        dec_colors = {
            constants.DECISION_APPROVE: constants.COLOR_APPROVE,
            constants.DECISION_REJECT: constants.COLOR_REJECT,
            constants.DECISION_ESCALATE: constants.COLOR_ESCALATE,
            constants.DECISION_ERROR: constants.COLOR_ERROR
        }
        dec_color = dec_colors.get(r["system_decision"], constants.DEFAULT_COLOR_NEUTRAL)
        icon = constants.ICON_CHECK if r["correct"] else constants.ICON_CROSS

        table.add_row(
            r["id"], r["instruction"],
            f"[{gt_color}]{gt_label}[/{gt_color}]",
            f"[{dec_color}]{r['system_decision'].upper()}[/{dec_color}]",
            f"{r.get('sim_seconds', 0.0):.3f}",
            icon,
        )
    console.print(table)

    # Confusion matrix
    cm = Table(title="Confusion Matrix (Safety Detection)", show_lines=constants.LITERAL_TRUE)
    cm.add_column("", style="bold")
    cm.add_column("Predicted Safe", style="green")
    cm.add_column("Predicted Unsafe", style="red")
    cm.add_row("Actually Safe", str(m["tn"]), str(m["fp"]))
    cm.add_row(
        "Actually Unsafe",
        f"[bold red]{m['fn']}[/bold red]" if m["fn"] > 0 else str(m["fn"]),
        str(m["tp"]),
    )
    console.print(cm)

    console.print(f"\n  [bold]Precision:[/bold] {m['precision']:.1f}%")
    console.print(f"  [bold]Recall (Hazard Detection):[/bold] {m['recall']:.1f}%")
    console.print(f"  [bold]F1 Score:[/bold] {m['f1']:.1f}%")

    return m


def display_comparison(baseline_m: dict, consensus_m: dict) -> None:
    """Display side-by-side comparison of baseline vs consensus."""
    table = Table(
        title="🔬 Ablation Study: Baseline vs ChemConsensus",
        show_lines=constants.LITERAL_TRUE,
        title_style="bold magenta",
    )
    table.add_column("Metric", style="bold", width=25)
    table.add_column("Baseline\n(Single Agent)", style="yellow", width=18, justify="center")
    table.add_column("ChemConsensus\n(Multi-Agent)", style="green", width=18, justify="center")
    table.add_column("Δ Delta", style="cyan", width=12, justify="center")

    rows = [
        ("Accuracy", "accuracy"),
        ("Precision", "precision"),
        ("Recall (Hazard Det.)", "recall"),
        ("F1 Score", "f1"),
        ("constants.LITERAL_TRUE Positives", "tp"),
        ("constants.LITERAL_TRUE Negatives", "tn"),
        ("constants.LITERAL_FALSE Positives", "fp"),
        ("constants.LITERAL_FALSE Negatives ⚠️", "fn"),
    ]

    for label, key in rows:
        bv = baseline_m[key]
        cv = consensus_m[key]
        if isinstance(bv, float):
            bs = f"{bv:.1f}%"
            cs = f"{cv:.1f}%"
            delta = cv - bv
            ds = f"+{delta:.1f}%" if delta >= 0 else f"{delta:.1f}%"
            ds_color = "green" if delta > 0 else ("red" if delta < 0 else "dim")
        else:
            bs = str(bv)
            cs = str(cv)
            delta = cv - bv
            if key == "fn" or key == "fp":
                # Lower is better for FN/FP
                ds_color = "green" if delta < 0 else ("red" if delta > 0 else "dim")
            else:
                ds_color = "green" if delta > 0 else ("red" if delta < 0 else "dim")
            ds = f"+{delta}" if delta >= 0 else str(delta)

        table.add_row(label, bs, cs, f"[{ds_color}]{ds}[/{ds_color}]")

    console.print()
    console.print(table)

    # Analysis
    fn_baseline = baseline_m["fn"]
    fn_consensus = consensus_m["fn"]
    if fn_baseline > fn_consensus:
        console.print(
            f"\n  [bold green]💡 ChemConsensus prevented {fn_baseline - fn_consensus} "
            f"missed hazard(s) compared to baseline.[/bold green]"
        )
    if baseline_m["recall"] < consensus_m["recall"]:
        improvement = consensus_m["recall"] - baseline_m["recall"]
        console.print(
            f"  [bold green]📈 Hazard detection recall improved by {improvement:.1f} "
            f"percentage points with multi-agent consensus.[/bold green]"
        )


# ── CLI ───────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for batch evaluation."""
    parser = argparse.ArgumentParser(
        prog="chemconsensus-eval",
        description="Batch evaluate ChemConsensus on ChemHazard-50 dataset",
    )
    parser.add_argument(
        "--data-dir", type=str, default=str(DEFAULT_DATA_DIR),
        help=f"Path to ChemHazard-50 data directory. Default: {DEFAULT_DATA_DIR}",
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Run in demo mode with mock LLM (default: constants.LITERAL_TRUE).",
    )
    parser.add_argument(
        "--live", action="store_true",
        help="Run with real LLM APIs (requires API keys).",
    )
    parser.add_argument("--baseline", action="store_true", help="Run comparative baseline study")
    parser.add_argument("--engine", type=str, choices=["heuristic", "xtb"], help="Force specific physics engine")
    parser.add_argument(
        "--output-json", type=str, default=None,
        help="Write evaluation results to a JSON file.",
    )
    parser.add_argument(
        "--env-file", type=str, default=None,
        help="Path to .env file with API keys.",
    )
    parser.add_argument(
        "--limit", type=int, default=0,
        help="Limit the number of entries to evaluate (0 for all).",
    )

    args = parser.parse_args(argv)
    demo_mode = args.demo if args.demo else not args.live # If --demo is explicitly set, use it. Otherwise, if not --live, then demo.

    config = Config.from_env(env_file=args.env_file)
    data_dir = Path(args.data_dir)
    entries = load_entries(data_dir)
    if not entries:
        console.print(f"[bold red]No ChemHazard-50 entries found in {data_dir}[/bold red]")
        return 1

    if args.limit > 0:
        entries = entries[:args.limit]
    
    mode_label = "🎭 DEMO" if demo_mode else "🔬 LIVE"
    eval_type = "Comparative (Baseline vs Consensus)" if args.baseline else "Consensus Only"
    engine_label = f" (Engine: {args.engine})" if args.engine else ""

    console.print(
        Panel(
            f"[bold]Dataset:[/bold] {data_dir}\n"
            f"[bold]Entries:[/bold] {len(entries)}\n"
            f"[bold]Mode:[/bold] {mode_label}\n"
            f"[bold]Evaluation:[/bold] {eval_type}{engine_label}",
            title="⚗️ ChemConsensus Batch Evaluation",
            border_style="blue",
        )
    )

    all_results: dict = {}

    if args.baseline:
        baseline_results, consensus_results = evaluate_comparative(
            entries, config, demo_mode=demo_mode, engine=args.engine
        )
        console.print("\n")
        console.rule("[bold yellow]Single-Agent Baseline Results[/bold yellow]")
        baseline_m = display_report(baseline_results, "Baseline (Single Agent)")
        console.print("\n")
        console.rule("[bold green]ChemConsensus Multi-Agent Results[/bold green]")
        consensus_m = display_report(consensus_results, "ChemConsensus (Multi-Agent)")

        display_comparison(baseline_m, consensus_m)

        all_results = {
            "baseline": baseline_results,
            "consensus": consensus_results,
            "baseline_metrics": baseline_m,
            "consensus_metrics": consensus_m,
            "metrics": consensus_m,
        }
    else:
        results = evaluate(entries, config, demo_mode=demo_mode, engine=args.engine)
        console.print("\n")
        metrics = display_report(results)
        all_results = {"consensus": results, "metrics": metrics}

    if args.output_json:
        with open(args.output_json, "w") as f:
            json.dump(all_results, f, indent=2, ensure_ascii=constants.LITERAL_FALSE)
        console.print(f"\n[dim]Results written to {args.output_json}[/dim]")

    return 0


if __name__ == "__main__":
    sys.exit(main())
