"""Full experiment suite runner with multi-seed, checkpoint/resume, and concurrency."""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from rich.console import Console
from rich.panel import Panel

from chemconsensus.config import Config
from chemconsensus.evaluation_core import (
    DEFAULT_DATA_DIR,
    aggregate_seed_metrics,
    load_entries,
    mcnemar_exact_pvalue,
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
from chemconsensus.latex_tables import generate_all_tables

console = Console()


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except Exception:
        pass


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _build_seed_job(
    *,
    runner: Callable[..., Any],
    entries: list,
    base_config: Config,
    output_dir: Path,
    experiment_name: str,
    seed: int,
    demo_mode: bool,
    engine: str | None,
    kwargs: dict[str, Any] | None = None,
) -> Callable[[], dict]:
    kwargs = kwargs or {}

    def _job() -> dict:
        _seed_everything(seed)
        cfg = copy.copy(base_config)
        cfg.experiment_seed = seed
        checkpoint_dir = output_dir / "checkpoints"

        if runner is run_mode_on_entries:
            checkpoint_path = checkpoint_dir / f"{experiment_name}_seed{seed}.json"
            return runner(
                entries,
                cfg,
                kwargs["mode"],
                demo_mode=demo_mode,
                engine=engine,
                config_overrides=kwargs.get("config_overrides"),
                checkpoint_path=checkpoint_path,
            )

        if runner is run_ablation:
            return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, modes=kwargs.get("modes"))}
        if runner is run_leave_one_out:
            return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, base_mode=kwargs.get("base_mode", "full_system"))}
        if runner is run_fpr_sweep:
            return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, base_mode=kwargs.get("base_mode", "full_system"))}
        if runner is run_threshold_sensitivity:
            return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, base_mode=kwargs.get("base_mode", "full_system"))}
        if runner is run_hyperparameter_sweep:
            return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, base_mode=kwargs.get("base_mode", "full_system"))}
        raise ValueError(f"Unsupported runner for experiment job: {runner}")

    return _job


def _run_seed_jobs(
    *,
    runner: Callable[..., Any],
    entries: list,
    config: Config,
    output_dir: Path,
    experiment_name: str,
    seeds: list[int],
    demo_mode: bool,
    engine: str | None,
    max_workers: int,
    kwargs: dict[str, Any] | None = None,
) -> dict[int, dict]:
    jobs = {
        seed: _build_seed_job(
            runner=runner,
            entries=entries,
            base_config=config,
            output_dir=output_dir,
            experiment_name=experiment_name,
            seed=seed,
            demo_mode=demo_mode,
            engine=engine,
            kwargs=kwargs,
        )
        for seed in seeds
    }

    results: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(job): seed for seed, job in jobs.items()}
        for future in as_completed(future_map):
            seed = future_map[future]
            results[seed] = future.result()
    return results


def _summarize_seeded_mode_runs(seed_runs: dict[int, dict]) -> dict:
    per_seed = []
    for seed, run_data in sorted(seed_runs.items()):
        summary = dict(run_data["summary"])
        summary["seed"] = seed
        per_seed.append(summary)
    aggregate = aggregate_seed_metrics(per_seed)
    return {"per_seed": per_seed, "aggregate": aggregate}


def run_all_experiments(
    config: Config,
    data_dir: Path,
    output_dir: Path,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    limit: int = 0,
    skip: list[str] | None = None,
    seeds: list[int] | None = None,
    max_workers: int = 3,
    resume: bool = True,
) -> dict:
    """Run the publication-oriented experiment suite."""
    del resume  # Resume behavior is handled implicitly by checkpoint-aware seed jobs.

    skip = skip or []
    seeds = seeds or [42, 43, 44]
    output_dir.mkdir(parents=True, exist_ok=True)
    entries = load_entries(data_dir, limit=limit if limit > 0 else None)
    if not entries:
        console.print(f"[bold red]No entries found in {data_dir}[/bold red]")
        return {}

    mode_label = "LIVE" if not demo_mode else "DEMO"
    run_timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    console.print(
        Panel(
            f"[bold]Dataset:[/bold] {data_dir} ({len(entries)} entries)\n"
            f"[bold]Mode:[/bold] {mode_label}\n"
            f"[bold]Engine:[/bold] {engine or 'auto'}\n"
            f"[bold]Output:[/bold] {output_dir}\n"
            f"[bold]Run ID:[/bold] {run_timestamp}\n"
            f"[bold]Seeds:[/bold] {seeds}\n"
            f"[bold]Workers:[/bold] {max_workers}",
            title="ChemConsensus Full Experiment Suite",
            border_style="magenta",
        )
    )

    all_results: dict[str, Any] = {
        "experiment_id": run_timestamp,
        "metadata": {
            "mode": mode_label,
            "total_scenarios": len(entries),
            "seeds": seeds,
            "max_workers": max_workers,
            "output_dir": str(output_dir),
            "model_backbone": config.planner_model,
        },
    }

    if "baseline" not in skip:
        console.rule("[bold green]Experiment 1: Baseline vs Full System[/bold green]")
        baseline_seed_runs = _run_seed_jobs(
            runner=run_mode_on_entries,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="baseline_single_agent",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"mode": "single_agent"},
        )
        full_seed_runs = _run_seed_jobs(
            runner=run_mode_on_entries,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="baseline_full_system",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"mode": "full_system"},
        )
        baseline_payload = _summarize_seeded_mode_runs(baseline_seed_runs)
        consensus_payload = _summarize_seeded_mode_runs(full_seed_runs)
        all_results["baseline"] = {
            "single_agent": baseline_payload,
            "full_system": consensus_payload,
        }
        _save_json(output_dir / "baseline_vs_consensus.json", all_results["baseline"])

    if "ablation" not in skip:
        console.rule("[bold green]Experiment 2: Baseline + Ablation Matrix[/bold green]")
        ablation: dict[str, Any] = {}
        ablation_seed_runs: dict[str, dict[int, dict]] = {}
        for mode in ABLATION_MODE_KEYS:
            seed_runs = _run_seed_jobs(
                runner=run_mode_on_entries,
                entries=entries,
                config=config,
                output_dir=output_dir,
                experiment_name=f"ablation_{mode}",
                seeds=seeds,
                demo_mode=demo_mode,
                engine=engine,
                max_workers=max_workers,
                kwargs={"mode": mode},
            )
            ablation_seed_runs[mode] = seed_runs
            ablation[mode] = {
                "label": mode,
                "per_seed": [
                    {"seed": seed, **seed_runs[seed]["summary"]}
                    for seed in sorted(seed_runs)
                ],
                "aggregate": aggregate_seed_metrics(
                    [{"seed": seed, **seed_runs[seed]["summary"]} for seed in sorted(seed_runs)]
                ),
            }

        if "no_deliberation" in ablation and "full_system" in ablation:
            p_values = []
            for seed in seeds:
                full_run = ablation_seed_runs["full_system"][seed]
                nd_run = ablation_seed_runs["no_deliberation"][seed]
                p_values.append(mcnemar_exact_pvalue(nd_run["results"], full_run["results"]))
            ablation["no_deliberation"]["aggregate"]["mcnemar_pvalue_vs_full_system"] = {
                "mean": sum(p_values) / len(p_values),
                "per_seed": p_values,
            }

        all_results["ablation"] = ablation
        _save_json(output_dir / "ablation.json", {"ablation": ablation})

    if "leave_one_out" not in skip:
        console.rule("[bold green]Experiment 3: Leave-One-Out[/bold green]")
        leave_one_out = _run_seed_jobs(
            runner=run_leave_one_out,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="leave_one_out",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"base_mode": "full_system"},
        )
        all_results["leave_one_out"] = {
            str(seed): payload["rows"] for seed, payload in sorted(leave_one_out.items())
        }
        _save_json(output_dir / "leave_one_out.json", {"leave_one_out": all_results["leave_one_out"]})

    if "fpr_sweep" not in skip:
        console.rule("[bold green]Experiment 4: FPR Sweep[/bold green]")
        fpr_sweep = _run_seed_jobs(
            runner=run_fpr_sweep,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="fpr_sweep",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"base_mode": "full_system"},
        )
        all_results["fpr_sweep"] = {str(seed): payload["rows"] for seed, payload in sorted(fpr_sweep.items())}
        _save_json(output_dir / "fpr_sweep.json", {"fpr_sweep": all_results["fpr_sweep"]})

    if "sensitivity" not in skip:
        console.rule("[bold green]Experiment 5: Threshold Sensitivity[/bold green]")
        sensitivity = _run_seed_jobs(
            runner=run_threshold_sensitivity,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="threshold_sensitivity",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"base_mode": "full_system"},
        )
        all_results["threshold_sensitivity"] = {str(seed): payload["rows"] for seed, payload in sorted(sensitivity.items())}
        _save_json(output_dir / "sensitivity.json", {"threshold_sensitivity": all_results["threshold_sensitivity"]})

    if "hyperparameter_sensitivity" not in skip:
        console.rule("[bold green]Experiment 6: Hyperparameter Sensitivity[/bold green]")
        hyper = _run_seed_jobs(
            runner=run_hyperparameter_sweep,
            entries=entries,
            config=config,
            output_dir=output_dir,
            experiment_name="hyperparameter_sensitivity",
            seeds=seeds,
            demo_mode=demo_mode,
            engine=engine,
            max_workers=max_workers,
            kwargs={"base_mode": "full_system"},
        )
        all_results["hyperparameter_sensitivity"] = {str(seed): payload["rows"] for seed, payload in sorted(hyper.items())}
        _save_json(output_dir / "hyperparameter_sensitivity.json", {"hyperparameter_sensitivity": all_results["hyperparameter_sensitivity"]})

    combined_path = output_dir / "all_results.json"
    _save_json(combined_path, all_results)

    tables_dir = output_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    generate_all_tables(str(combined_path), output_dir=str(tables_dir))

    console.print(
        Panel(
            f"[bold]Results:[/bold] {output_dir}\n"
            f"[bold]LaTeX:[/bold] {tables_dir}\n"
            f"[bold]Combined:[/bold] {combined_path}",
            title="Experiment Suite Complete",
            border_style="green",
        )
    )
    return all_results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chemconsensus-experiments",
        description="Run the full ChemConsensus experiment suite",
    )
    parser.add_argument("--demo", action="store_true", help="Demo mode (mock LLM)")
    parser.add_argument("--live", action="store_true", help="Live mode (real LLM)")
    parser.add_argument("--env-file", type=str, default=None, help="Path to .env file")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help="Path to evaluation dataset")
    parser.add_argument("--output-dir", type=str, default="results", help="Output directory for results")
    parser.add_argument("--engine", type=str, choices=["heuristic", "xtb"], help="Force physics engine")
    parser.add_argument("--limit", type=int, default=0, help="Limit entries (0 = all)")
    parser.add_argument("--workers", type=int, default=3, help="Maximum concurrent seed jobs")
    parser.add_argument("--seeds", type=int, nargs="*", default=[42, 43, 44], help="Random seeds for repeated runs")
    parser.add_argument("--disable-external-search", action="store_true", help="Disable live literature/search enrichment for framework validation.")
    parser.add_argument(
        "--skip",
        type=str,
        nargs="*",
        default=[],
        help="Experiments to skip: baseline ablation leave_one_out fpr_sweep sensitivity hyperparameter_sensitivity",
    )

    args = parser.parse_args(argv)
    demo_mode = args.demo if args.demo else not args.live
    config = Config.from_env(env_file=args.env_file)
    if args.disable_external_search:
        config.disable_external_search = True

    run_all_experiments(
        config=config,
        data_dir=Path(args.data_dir),
        output_dir=Path(args.output_dir),
        demo_mode=demo_mode,
        engine=args.engine,
        limit=args.limit,
        skip=args.skip,
        seeds=args.seeds,
        max_workers=max(1, args.workers),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
