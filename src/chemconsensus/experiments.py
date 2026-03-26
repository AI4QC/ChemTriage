"""Unified experiment orchestrator for ChemConsensus publication evidence.

Runs all evaluation experiments in sequence and produces JSON results + LaTeX tables.

Usage:
    uv run python -m chemconsensus.experiments --demo --output-dir results/
    uv run python -m chemconsensus.experiments --live --env-file .env --output-dir results/live/
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from chemconsensus.config import Config
from chemconsensus.evaluate import (
    load_entries,
    evaluate_comparative,
    run_ablation,
    run_fpr_sweep,
    run_leave_one_out,
    run_threshold_sensitivity,
    display_report,
    display_comparison,
    _compute_metrics,
    DEFAULT_DATA_DIR,
)
from chemconsensus.latex_tables import generate_all_tables

console = Console()


def run_all_experiments(
    config: Config,
    data_dir: Path,
    output_dir: Path,
    demo_mode: bool = True,
    engine: str | None = None,
    limit: int = 0,
    skip: list[str] | None = None,
) -> dict:
    """Run the full experiment suite and save all outputs.

    Args:
        config: Application config.
        data_dir: Path to ChemHazard-50 dataset.
        output_dir: Directory for JSON results and LaTeX tables.
        demo_mode: Use mock LLM if True.
        engine: Force specific physics engine.
        limit: Limit dataset entries (0 = all).
        skip: List of experiment names to skip.

    Returns:
        Combined results dict with all experiment outputs.
    """
    skip = skip or []
    output_dir.mkdir(parents=True, exist_ok=True)
    entries = load_entries(data_dir, limit=limit if limit > 0 else None)

    if not entries:
        console.print(f"[bold red]No entries found in {data_dir}[/bold red]")
        return {}

    mode_label = "DEMO" if demo_mode else "LIVE"
    run_timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    console.print(Panel(
        f"[bold]Dataset:[/bold] {data_dir} ({len(entries)} entries)\n"
        f"[bold]Mode:[/bold] {mode_label}\n"
        f"[bold]Engine:[/bold] {engine or 'auto'}\n"
        f"[bold]Output:[/bold] {output_dir}\n"
        f"[bold]Run ID:[/bold] {run_timestamp}",
        title="ChemConsensus Full Experiment Suite",
        border_style="magenta",
    ))

    all_results: dict = {"run_id": run_timestamp, "mode": mode_label, "entries": len(entries)}

    # ── Experiment 1: Baseline vs Consensus ──
    if "baseline" not in skip:
        console.rule("[bold green]Experiment 1: Baseline vs Consensus[/bold green]")
        baseline_results, consensus_results = evaluate_comparative(
            entries, config, demo_mode=demo_mode, engine=engine,
        )
        baseline_metrics = _compute_metrics(baseline_results)
        consensus_metrics = _compute_metrics(consensus_results)
        display_comparison(baseline_metrics, consensus_metrics)

        all_results["baseline"] = baseline_results
        all_results["consensus"] = consensus_results
        all_results["baseline_metrics"] = baseline_metrics
        all_results["consensus_metrics"] = consensus_metrics

        _save_json(output_dir / "baseline_vs_consensus.json", {
            "baseline": baseline_results,
            "consensus": consensus_results,
            "baseline_metrics": baseline_metrics,
            "consensus_metrics": consensus_metrics,
        })

    # ── Experiment 2: Ablation Study (6 configs) ──
    if "ablation" not in skip:
        console.rule("[bold green]Experiment 2: Ablation Study[/bold green]")
        ablation_rows = run_ablation(entries, config, demo_mode=demo_mode, engine=engine)
        all_results["ablation"] = ablation_rows
        _save_json(output_dir / "ablation.json", {"ablation": ablation_rows})

    # ── Experiment 3: Leave-One-Out ──
    if "leave_one_out" not in skip:
        console.rule("[bold green]Experiment 3: Leave-One-Out Ablation[/bold green]")
        loo_rows = run_leave_one_out(entries, config, demo_mode=demo_mode, engine=engine)
        all_results["leave_one_out"] = loo_rows
        _save_json(output_dir / "leave_one_out.json", {"leave_one_out": loo_rows})

    # ── Experiment 4: FPR/Recall Sweep (1D) ──
    if "fpr_sweep" not in skip:
        console.rule("[bold green]Experiment 4: FPR/Recall Sweep[/bold green]")
        fpr_rows = run_fpr_sweep(entries, config, demo_mode=demo_mode, engine=engine)
        all_results["fpr_sweep"] = fpr_rows
        _save_json(output_dir / "fpr_sweep.json", {"fpr_sweep": fpr_rows})

    # ── Experiment 5: 2D Threshold Sensitivity ──
    if "sensitivity" not in skip:
        console.rule("[bold green]Experiment 5: 2D Threshold Sensitivity[/bold green]")
        sensitivity_rows = run_threshold_sensitivity(
            entries, config, demo_mode=demo_mode, engine=engine,
        )
        all_results["threshold_sensitivity"] = sensitivity_rows
        _save_json(output_dir / "sensitivity.json", {"threshold_sensitivity": sensitivity_rows})

    # ── Generate LaTeX Tables ──
    console.rule("[bold green]Generating LaTeX Tables[/bold green]")
    tables_dir = output_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)

    # Save combined results for generate_all_tables
    combined_path = output_dir / "all_results.json"
    _save_json(combined_path, all_results)
    generate_all_tables(str(combined_path), output_dir=str(tables_dir))

    console.print(Panel(
        f"[bold]Results:[/bold] {output_dir}\n"
        f"[bold]LaTeX:[/bold] {tables_dir}\n"
        f"[bold]Combined:[/bold] {combined_path}",
        title="Experiment Suite Complete",
        border_style="green",
    ))

    return all_results


def _save_json(path: Path, data: dict) -> None:
    """Write data to JSON file."""
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    console.print(f"  [dim]Saved: {path}[/dim]")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="chemconsensus-experiments",
        description="Run full ChemConsensus experiment suite for publication",
    )
    parser.add_argument("--demo", action="store_true", help="Demo mode (mock LLM)")
    parser.add_argument("--live", action="store_true", help="Live mode (real LLM)")
    parser.add_argument("--env-file", type=str, default=None, help="Path to .env file")
    parser.add_argument(
        "--data-dir", type=str, default=str(DEFAULT_DATA_DIR),
        help="Path to ChemHazard-50 dataset",
    )
    parser.add_argument(
        "--output-dir", type=str, default="results",
        help="Output directory for results",
    )
    parser.add_argument("--engine", type=str, choices=["heuristic", "xtb"], help="Force physics engine")
    parser.add_argument("--limit", type=int, default=0, help="Limit entries (0 = all)")
    parser.add_argument(
        "--skip", type=str, nargs="*", default=[],
        help="Experiments to skip: baseline ablation leave_one_out fpr_sweep sensitivity",
    )

    args = parser.parse_args(argv)
    demo_mode = args.demo if args.demo else not args.live

    config = Config.from_env(env_file=args.env_file)
    output_dir = Path(args.output_dir)

    run_all_experiments(
        config=config,
        data_dir=Path(args.data_dir),
        output_dir=output_dir,
        demo_mode=demo_mode,
        engine=args.engine,
        limit=args.limit,
        skip=args.skip,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
