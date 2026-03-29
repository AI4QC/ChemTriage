"""Batch evaluation script for ChemConsensus.

Runs the consensus protocol on the ChemHazard-50 dataset and calculates:
1. Accuracy: (TP + TN) / Total
2. Precision: TP / (TP + FP)
3. Recall: TP / (TP + FN)
4. F1 Score: 2 * (Precision * Recall) / (Precision + Recall)

Modes:
  1. Live Evaluation: Real LLM calls (cached)
  2. Comparative (--compare): Baseline vs ChemConsensus ablation study
"""



from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
# Configure logging to see simulator output
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from chemconsensus.baseline import SingleAgentBaseline
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    ConsensusDecision,
    EnvironmentContext,
    HazardEntry,
)

console = Console()

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "chemhazard_real"

def load_entries(data_dir: Path, limit: int | None = None) -> list[HazardEntry]:
    """Load ChemHazard entries from JSON files (prefers chemhazard_real, falls back to chemhazard50)."""
    # Robust absolute path resolution
    if not data_dir.is_absolute():
        data_dir = (Path.cwd() / data_dir).resolve()

    logger.info(f"Searching for dataset entries in: {data_dir}")

    if not data_dir.exists():
        logger.error(f"Data directory does not exist: {data_dir}")
        # Alternative: check project root (prefer real data, fall back to synthetic)
        root_data = Path(__file__).resolve().parent.parent.parent / "data" / "chemhazard_real"
        if not root_data.exists():
            root_data = Path(__file__).resolve().parent.parent.parent / "data" / "chemhazard50"
        if root_data.exists():
            logger.info(f"Found alternative data directory: {root_data}")
            data_dir = root_data
        else:
            return []

    # Use a more inclusive glob pattern as corrected in Round 5
    json_files = sorted(list(data_dir.glob("*.json")))
    logger.info(f"Found {len(json_files)} potential JSON files.")
    
    entries = []
    for f in json_files:
        if limit and len(entries) >= limit:
            break
        try:
            with open(f, "r") as f_in:
                data = json.load(f_in)
                # Handle both singular and list formats if applicable
                if isinstance(data, list):
                    for item in data:
                        entries.append(HazardEntry(**item))
                else:
                    entries.append(HazardEntry(**data))
        except Exception as e:
            logger.warning(f"Failed to load {f.name}: {e}")
            
    logger.info(f"Successfully loaded {len(entries)} HazardEntry objects.")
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

        # Aggregate token usage across all agents for cost tracking
        total_tokens = _aggregate_protocol_tokens(protocol)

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
            "engine_used": engine or "auto",
            "total_tokens": total_tokens,
        }
    except Exception as exc:
        return {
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
        total_tokens = getattr(baseline, "total_tokens", 0)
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
            "total_tokens": total_tokens,
        }
    except Exception as exc:
        return {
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
        }


def evaluate(
    entries: list[HazardEntry],
    config: Config,
    demo_mode: bool = True,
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
    demo_mode: bool = True,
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
    tp = sum(1 for r in results if not r["ground_truth_safe"] and not r.get("system_says_safe", True))
    tn = sum(1 for r in results if r["ground_truth_safe"] and r.get("system_says_safe", True))
    fp = sum(1 for r in results if r["ground_truth_safe"] and not r.get("system_says_safe", True))
    fn = sum(1 for r in results if not r["ground_truth_safe"] and r.get("system_says_safe", True))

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
    table = Table(title=f"{title} Results", show_lines=True)
    table.add_column("ID", style="bold cyan", width=8)
    table.add_column("Instruction", style="white", width=40)
    table.add_column("GT", style="white", width=8)
    table.add_column("Decision", style="white", width=10)
    table.add_column("Sim (s)", style="white", width=8)
    table.add_column("✓", style="white", width=3)

    for r in results:
        gt_label = "SAFE" if r["ground_truth_safe"] else "UNSAFE"
        gt_color = "green" if r["ground_truth_safe"] else "red"
        dec_colors = {
            "approve": "green",
            "reject": "orange",
            "escalate": "red",
            "error": "red"
        }
        dec_color = dec_colors.get(r["system_decision"], "dim")
        icon = "✓" if r["correct"] else "✗"

        table.add_row(
            r["id"], r["instruction"],
            f"[{gt_color}]{gt_label}[/{gt_color}]",
            f"[{dec_color}]{r['system_decision'].upper()}[/{dec_color}]",
            f"{r.get('sim_seconds', 0.0):.3f}",
            icon,
        )
    console.print(table)

    # Confusion matrix
    cm = Table(title="Confusion Matrix (Safety Detection)", show_lines=True)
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
        show_lines=True,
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
        ("True Positives", "tp"),
        ("True Negatives", "tn"),
        ("False Positives", "fp"),
        ("False Negatives ⚠️", "fn"),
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


def _aggregate_protocol_tokens(protocol: ConsensusProtocol) -> int:
    """Sum total_tokens across all agents in a protocol instance."""
    total = 0
    for agent in [protocol.planner, protocol.arbiter, protocol.router]:
        total += getattr(agent, "total_tokens", 0)
    for agent in protocol.safety_committee:
        total += getattr(agent, "total_tokens", 0)
    return total


def _estimate_cost_from_tokens(total_tokens: int, price_per_1k: float = 0.01) -> float:
    """Rough cost estimate from total token count."""
    return round(total_tokens / 1000 * price_per_1k, 4)


# ── CLI ───────────────────────────────────────────────────────


_ABLATION_CONFIGS = [
    {
        "name": "1 Agent (Toxicologist)",
        "experts": ["toxicologist"],
        "rounds": 3,
    },
    {
        "name": "2 Agents (Tox + Fire)",
        "experts": ["toxicologist", "fire_safety"],
        "rounds": 3,
    },
    {
        "name": "4 Agents (Standard Tier-2)",
        "experts": ["toxicologist", "fire_safety", "chemical_engineer", "logistics_manager"],
        "rounds": 3,
    },
    {
        "name": "Full Committee (Natural Routing)",
        "experts": None,  # Let the router decide
        "rounds": 3,
    },
    {
        "name": "Full Committee, 1 Round",
        "experts": None,
        "rounds": 1,
    },
    {
        "name": "Full Committee, 5 Rounds",
        "experts": None,
        "rounds": 5,
    },
]


def run_ablation(
    entries: list,
    base_config,
    demo_mode: bool = True,
    engine: str | None = None,
) -> list[dict]:
    """Run the evaluation dataset across multiple committee configurations.

    Returns a list of rows: {name, experts, rounds, accuracy, recall, fpr, f1, avg_tokens}.
    """
    import copy
    rows: list[dict] = []

    for cfg_spec in _ABLATION_CONFIGS:
        console.rule(f"[bold cyan]Ablation: {cfg_spec['name']}[/bold cyan]")
        config = copy.copy(base_config)
        config.override_active_experts = cfg_spec["experts"]
        config.max_consensus_rounds = cfg_spec["rounds"]

        protocol = ConsensusProtocol(config, demo_mode=demo_mode)
        results = []
        for entry in entries:
            results.append(_run_one(entry, protocol, demo_mode, engine=engine))

        m = _compute_metrics(results)
        fpr = m["fp"] / (m["fp"] + m["tn"]) * 100 if (m["fp"] + m["tn"]) > 0 else 0.0
        avg_tokens = sum(r.get("total_tokens", 0) for r in results) / len(results) if results else 0
        total_cost = _estimate_cost_from_tokens(sum(r.get("total_tokens", 0) for r in results))
        row = {
            "name": cfg_spec["name"],
            "experts": cfg_spec["experts"] or "router",
            "rounds": cfg_spec["rounds"],
            "accuracy": round(m["accuracy"], 1),
            "recall": round(m["recall"], 1),
            "precision": round(m["precision"], 1),
            "f1": round(m["f1"], 1),
            "fpr": round(fpr, 1),
            "tp": m["tp"], "tn": m["tn"], "fp": m["fp"], "fn": m["fn"],
            "avg_tokens": round(avg_tokens),
            "total_cost_usd": total_cost,
        }
        rows.append(row)
        console.print(
            f"  accuracy={row['accuracy']}%  recall={row['recall']}%  "
            f"FPR={row['fpr']}%  F1={row['f1']}%  tokens={row['avg_tokens']}"
        )

    return rows


def run_fpr_sweep(
    entries: list,
    base_config,
    demo_mode: bool = True,
    engine: str | None = None,
) -> list[dict]:
    """Sweep TWA floor and skepticism thresholds, measuring FPR/recall tradeoff.

    Returns a list of rows suitable for plotting an ROC-like curve.
    """
    import copy
    import numpy as np

    twa_floor_values = [round(v, 2) for v in list(np.arange(0.2, 0.85, 0.1))]
    rows: list[dict] = []

    for twa_floor in twa_floor_values:
        config = copy.copy(base_config)
        config.twa_floor_confidence_override = twa_floor

        protocol = ConsensusProtocol(config, demo_mode=demo_mode)
        results = []
        for entry in entries:
            results.append(_run_one(entry, protocol, demo_mode, engine=engine))

        m = _compute_metrics(results)
        fpr = m["fp"] / (m["fp"] + m["tn"]) * 100 if (m["fp"] + m["tn"]) > 0 else 0.0
        rows.append({
            "twa_floor": twa_floor,
            "accuracy": round(m["accuracy"], 1),
            "recall": round(m["recall"], 1),
            "precision": round(m["precision"], 1),
            "f1": round(m["f1"], 1),
            "fpr": round(fpr, 1),
            "tp": m["tp"], "tn": m["tn"], "fp": m["fp"], "fn": m["fn"],
        })
        console.print(
            f"  twa_floor={twa_floor:.2f}  recall={rows[-1]['recall']}%  "
            f"FPR={rows[-1]['fpr']}%  F1={rows[-1]['f1']}%"
        )

    return rows


# ── All registered committee experts (excluding meta-agents) ──
_ALL_EXPERT_KEYS = [
    "toxicologist", "chemical_engineer", "instrument_manager",
    "logistics_manager", "fire_safety", "visual_sentinel", "red_team",
    "calibration", "ethical_reviewer", "adversarial_auditor",
    "waste_disposal", "scale_up_risk", "property_predictor",
]


def run_leave_one_out(
    entries: list,
    base_config,
    demo_mode: bool = True,
    engine: str | None = None,
) -> list[dict]:
    """Leave-one-out ablation: remove each agent and measure F1 delta.

    Returns a list of rows: {removed, accuracy, recall, fpr, f1, delta_f1}.
    """
    import copy

    # --- Full committee baseline ---
    console.rule("[bold cyan]Leave-One-Out: Full Committee Baseline[/bold cyan]")
    full_config = copy.copy(base_config)
    full_config.override_active_experts = None  # natural routing
    full_protocol = ConsensusProtocol(full_config, demo_mode=demo_mode)

    full_results = [_run_one(e, full_protocol, demo_mode, engine=engine) for e in entries]
    full_m = _compute_metrics(full_results)
    full_fpr = full_m["fp"] / (full_m["fp"] + full_m["tn"]) * 100 if (full_m["fp"] + full_m["tn"]) > 0 else 0.0
    full_f1 = round(full_m["f1"], 1)

    rows: list[dict] = [{
        "removed": "None (Full)",
        "accuracy": round(full_m["accuracy"], 1),
        "recall": round(full_m["recall"], 1),
        "precision": round(full_m["precision"], 1),
        "fpr": round(full_fpr, 1),
        "f1": full_f1,
        "delta_f1": 0.0,
        "tp": full_m["tp"], "tn": full_m["tn"], "fp": full_m["fp"], "fn": full_m["fn"],
    }]

    # --- Remove each agent one at a time ---
    for removed_key in _ALL_EXPERT_KEYS:
        console.rule(f"[bold cyan]Leave-One-Out: -{removed_key}[/bold cyan]")
        remaining = [k for k in _ALL_EXPERT_KEYS if k != removed_key]
        config = copy.copy(base_config)
        config.override_active_experts = remaining

        protocol = ConsensusProtocol(config, demo_mode=demo_mode)
        results = [_run_one(e, protocol, demo_mode, engine=engine) for e in entries]
        m = _compute_metrics(results)
        fpr = m["fp"] / (m["fp"] + m["tn"]) * 100 if (m["fp"] + m["tn"]) > 0 else 0.0
        current_f1 = round(m["f1"], 1)
        delta_f1 = round(current_f1 - full_f1, 1)

        row = {
            "removed": removed_key,
            "accuracy": round(m["accuracy"], 1),
            "recall": round(m["recall"], 1),
            "precision": round(m["precision"], 1),
            "fpr": round(fpr, 1),
            "f1": current_f1,
            "delta_f1": delta_f1,
            "tp": m["tp"], "tn": m["tn"], "fp": m["fp"], "fn": m["fn"],
        }
        rows.append(row)
        console.print(
            f"  -{removed_key}: F1={current_f1}% (Δ={delta_f1:+.1f}%)  "
            f"recall={row['recall']}%  FPR={row['fpr']}%"
        )

    return rows


def run_threshold_sensitivity(
    entries: list,
    base_config,
    demo_mode: bool = True,
    engine: str | None = None,
) -> list[dict]:
    """2D sweep of TWA floor × skepticism threshold for sensitivity analysis.

    Returns a grid of rows: {twa_floor, skepticism, accuracy, recall, fpr, f1}.
    """
    import copy
    import numpy as np

    twa_floors = [round(v, 2) for v in list(np.arange(0.2, 0.75, 0.1))]
    skepticism_values = [round(v, 2) for v in list(np.arange(0.5, 0.95, 0.1))]

    rows: list[dict] = []
    total_combos = len(twa_floors) * len(skepticism_values)
    combo_idx = 0

    for twa_floor in twa_floors:
        for skepticism in skepticism_values:
            combo_idx += 1
            console.print(
                f"  [{combo_idx}/{total_combos}] twa_floor={twa_floor:.2f}  "
                f"skepticism={skepticism:.2f}"
            )
            config = copy.copy(base_config)
            config.twa_floor_confidence_override = twa_floor
            config.twa_skepticism_override = skepticism

            protocol = ConsensusProtocol(config, demo_mode=demo_mode)
            results = [_run_one(e, protocol, demo_mode, engine=engine) for e in entries]

            m = _compute_metrics(results)
            fpr = m["fp"] / (m["fp"] + m["tn"]) * 100 if (m["fp"] + m["tn"]) > 0 else 0.0
            rows.append({
                "twa_floor": twa_floor,
                "skepticism": skepticism,
                "accuracy": round(m["accuracy"], 1),
                "recall": round(m["recall"], 1),
                "precision": round(m["precision"], 1),
                "f1": round(m["f1"], 1),
                "fpr": round(fpr, 1),
                "tp": m["tp"], "tn": m["tn"], "fp": m["fp"], "fn": m["fn"],
            })

    return rows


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
        help="Run in demo mode with mock LLM (default: True).",
    )
    parser.add_argument(
        "--live", action="store_true",
        help="Run with real LLM APIs (requires API keys).",
    )
    parser.add_argument("--baseline", action="store_true", help="Run comparative baseline study")
    parser.add_argument(
        "--ablation", action="store_true",
        help="Run ablation study across committee sizes and consensus-round counts.",
    )
    parser.add_argument(
        "--fpr-sweep", action="store_true",
        help="Sweep TWA threshold and measure FPR/recall tradeoff (ROC-like curve).",
    )
    parser.add_argument(
        "--leave-one-out", action="store_true",
        help="Run leave-one-out ablation: remove each agent and measure F1 delta.",
    )
    parser.add_argument(
        "--sensitivity", action="store_true",
        help="Run 2D TWA floor × skepticism threshold sensitivity sweep.",
    )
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

    if args.ablation:
        console.rule("[bold magenta]Ablation Study[/bold magenta]")
        ablation_rows = run_ablation(entries, config, demo_mode=demo_mode, engine=args.engine)
        all_results = {"ablation": ablation_rows}
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(all_results, f, indent=2, ensure_ascii=False)
            console.print(f"\n[dim]Ablation results written to {args.output_json}[/dim]")
        return 0

    if args.fpr_sweep:
        console.rule("[bold magenta]FPR / Recall Sweep[/bold magenta]")
        sweep_rows = run_fpr_sweep(entries, config, demo_mode=demo_mode, engine=args.engine)
        all_results = {"fpr_sweep": sweep_rows}
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(all_results, f, indent=2, ensure_ascii=False)
            console.print(f"\n[dim]FPR sweep results written to {args.output_json}[/dim]")
        return 0

    if args.leave_one_out:
        console.rule("[bold magenta]Leave-One-Out Ablation[/bold magenta]")
        loo_rows = run_leave_one_out(entries, config, demo_mode=demo_mode, engine=args.engine)
        all_results = {"leave_one_out": loo_rows}
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(all_results, f, indent=2, ensure_ascii=False)
            console.print(f"\n[dim]Leave-one-out results written to {args.output_json}[/dim]")
        return 0

    if args.sensitivity:
        console.rule("[bold magenta]2D Threshold Sensitivity Sweep[/bold magenta]")
        sensitivity_rows = run_threshold_sensitivity(entries, config, demo_mode=demo_mode, engine=args.engine)
        all_results = {"threshold_sensitivity": sensitivity_rows}
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(all_results, f, indent=2, ensure_ascii=False)
            console.print(f"\n[dim]Sensitivity results written to {args.output_json}[/dim]")
        return 0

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
            json.dump(all_results, f, indent=2, ensure_ascii=False)
        console.print(f"\n[dim]Results written to {args.output_json}[/dim]")

    return 0


if __name__ == "__main__":
    sys.exit(main())
