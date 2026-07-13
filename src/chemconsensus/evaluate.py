"""Batch evaluation CLI for ChemConsensus."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import io
from pathlib import Path

# ── Windows GBK encoding fix ──────────────────────────────────────────────────
# On Windows, the default console encoding is GBK which cannot render unicode
# emoji used in agent names (e.g. ☣ U+2623). Reconfigure stdout/stderr to
# UTF-8 with 'replace' fallback so encoding errors don't crash the review loop.
def _fix_console_encoding() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        # Only reconfigure if the encoding looks like a narrow Windows codepage
        enc = getattr(stream, "encoding", "") or ""
        if enc.lower().startswith(("gbk", "gb2312", "cp936", "ansi")):
            try:
                if hasattr(stream, "reconfigure"):
                    stream.reconfigure(encoding="utf-8", errors="replace")
                else:
                    # Fallback: wrap the underlying buffer
                    buf = getattr(stream, "buffer", None)
                    if buf is not None:
                        setattr(sys, stream_name,
                                io.TextIOWrapper(buf, encoding="utf-8", errors="replace"))
            except Exception:
                pass  # Best-effort; don't crash on encoding fix failure

_fix_console_encoding()
# ─────────────────────────────────────────────────────────────────────────────

from rich.console import Console
from rich.panel import Panel

from chemconsensus.config import Config
from chemconsensus.evaluation_core import (
    DEFAULT_DATA_DIR,
    compute_metrics as _compute_metrics,
    display_comparison,
    display_report,
    load_entries,
)
from chemconsensus.experiment_modes import ABLATION_MODE_KEYS
from chemconsensus.experiment_runners import (
    run_ablation,
    run_fpr_sweep,
    run_hyperparameter_sweep,
    run_leave_one_out,
    run_mode_on_entries,
    run_threshold_sensitivity,
)

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
console = Console(highlight=False, emoji_variant="text")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for batch evaluation."""
    parser = argparse.ArgumentParser(
        prog="chemconsensus-eval",
        description="Batch evaluate ChemConsensus on the hazard dataset",
    )
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help=f"Dataset path. Default: {DEFAULT_DATA_DIR}")
    parser.add_argument("--demo", action="store_true", help="Run in demo mode with mock LLM.")
    parser.add_argument("--live", action="store_true", help="Run with real LLM APIs.")
    parser.add_argument("--baseline", action="store_true", help="Run the B1 single-agent baseline against full system.")
    parser.add_argument("--ablation", action="store_true", help="Run the baseline + ablation matrix from the plan.")
    parser.add_argument("--fpr-sweep", action="store_true", help="Sweep TWA threshold and measure FPR/recall tradeoff.")
    parser.add_argument("--leave-one-out", action="store_true", help="Run leave-one-out committee ablation.")
    parser.add_argument("--sensitivity", action="store_true", help="Run 2D TWA floor x skepticism sweep.")
    parser.add_argument("--hyperparam-sweep", action="store_true", help="Run A7 temperature / top-p hyperparameter sweep.")
    parser.add_argument("--mode", type=str, default="full_system", help="Standardized evaluation mode for single-run execution.")
    parser.add_argument("--engine", type=str, choices=["heuristic", "xtb"], help="Force specific physics engine.")
    parser.add_argument("--output-json", type=str, default=None, help="Write evaluation results to a JSON file.")
    parser.add_argument("--env-file", type=str, default=None, help="Path to .env file with API keys.")
    parser.add_argument("--limit", type=int, default=0, help="Limit the number of entries to evaluate (0 for all).")
    parser.add_argument("--entry-workers", type=int, default=1, help="Maximum concurrent samples for mode/baseline runs.")
    parser.add_argument("--disable-external-search", action="store_true", help="Disable live literature/search enrichment for framework validation.")

    args = parser.parse_args(argv)
    demo_mode = args.demo if args.demo else not args.live

    config = Config.from_env(env_file=args.env_file)
    if args.disable_external_search:
        config.disable_external_search = True
    data_dir = Path(args.data_dir)
    entries = load_entries(data_dir, limit=args.limit if args.limit > 0 else None)
    if not entries:
        console.print(f"[bold red]No entries found in {data_dir}[/bold red]")
        return 1

    mode_label = "DEMO" if demo_mode else "LIVE"
    console.print(
        Panel(
            f"[bold]Dataset:[/bold] {data_dir}\n"
            f"[bold]Entries:[/bold] {len(entries)}\n"
            f"[bold]Mode:[/bold] {mode_label}\n"
            f"[bold]Experiment Mode:[/bold] {args.mode}",
            title="ChemConsensus Batch Evaluation",
            border_style="blue",
        )
    )

    all_results: dict[str, object] = {}

    if args.ablation:
        console.rule("[bold magenta]Ablation Study[/bold magenta]")
        ablation_rows = run_ablation(entries, config, demo_mode=demo_mode, engine=args.engine, modes=ABLATION_MODE_KEYS)
        all_results = {"ablation": ablation_rows}
    elif args.fpr_sweep:
        console.rule("[bold magenta]FPR / Recall Sweep[/bold magenta]")
        all_results = {"fpr_sweep": run_fpr_sweep(entries, config, demo_mode=demo_mode, engine=args.engine, base_mode=args.mode)}
    elif args.leave_one_out:
        console.rule("[bold magenta]Leave-One-Out Ablation[/bold magenta]")
        all_results = {"leave_one_out": run_leave_one_out(entries, config, demo_mode=demo_mode, engine=args.engine, base_mode=args.mode)}
    elif args.sensitivity:
        console.rule("[bold magenta]2D Threshold Sensitivity Sweep[/bold magenta]")
        all_results = {"threshold_sensitivity": run_threshold_sensitivity(entries, config, demo_mode=demo_mode, engine=args.engine, base_mode=args.mode)}
    elif args.hyperparam_sweep:
        console.rule("[bold magenta]A7 Hyperparameter Sensitivity[/bold magenta]")
        all_results = {"hyperparameter_sensitivity": run_hyperparameter_sweep(entries, config, demo_mode=demo_mode, engine=args.engine, base_mode=args.mode)}
    elif args.baseline:
        baseline_run = run_mode_on_entries(entries, config, "single_agent", demo_mode=demo_mode, engine=args.engine, entry_workers=max(1, args.entry_workers))
        consensus_run = run_mode_on_entries(entries, config, "full_system", demo_mode=demo_mode, engine=args.engine, entry_workers=max(1, args.entry_workers))
        display_report(baseline_run["results"], "Baseline (Single Agent)")
        console.print()
        display_report(consensus_run["results"], "ChemConsensus (Full System)")
        display_comparison(baseline_run["metrics"], consensus_run["metrics"])
        all_results = {
            "baseline": baseline_run["results"],
            "consensus": consensus_run["results"],
            "baseline_metrics": baseline_run["metrics"],
            "consensus_metrics": consensus_run["metrics"],
            "metrics": consensus_run["metrics"],
        }
    else:
        run_data = run_mode_on_entries(entries, config, args.mode, demo_mode=demo_mode, engine=args.engine, entry_workers=max(1, args.entry_workers))
        metrics = display_report(run_data["results"], run_data["spec"].label)
        all_results = {
            "mode": args.mode,
            "consensus": run_data["results"],
            "metrics": metrics,
            "summary": run_data["summary"],
        }

    if args.output_json:
        with open(args.output_json, "w", encoding="utf-8") as handle:
            json.dump(all_results, handle, indent=2, ensure_ascii=False, default=str)
        console.print(f"\n[dim]Results written to {args.output_json}[/dim]")

    return 0


if __name__ == "__main__":
    sys.exit(main())
