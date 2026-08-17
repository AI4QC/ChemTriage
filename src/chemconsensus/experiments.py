"""Full experiment suite runner with multi-seed, checkpoint/resume, and concurrency."""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from rich.console import Console
from rich.panel import Panel

from chemconsensus.config import Config
from chemconsensus.dataset_audit import audit_scenario_dataset, write_dataset_audit
from chemconsensus.evaluation_core import (
    DEFAULT_DATA_DIR,
    aggregate_seed_metrics,
    aggregate_stratified_metrics,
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
from chemconsensus.failure_atlas import build_failure_atlas, write_failure_atlas
from chemconsensus.latex_tables import generate_all_tables
from chemconsensus.randomness import seeded_rng

console = Console()


def _seed_everything(seed: int):
    """Return an isolated seed context for one concurrent experiment job."""
    return seeded_rng(seed)


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _save_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str))
            handle.write("\n")


def _git_metadata(repo_root: Path) -> dict[str, Any]:
    def _run_git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=True,
            )
            return proc.stdout.strip() or None
        except Exception:
            return None

    status = _run_git("status", "--porcelain") or ""
    return {
        "commit": _run_git("rev-parse", "HEAD"),
        "short_commit": _run_git("rev-parse", "--short", "HEAD"),
        "branch": _run_git("rev-parse", "--abbrev-ref", "HEAD"),
        "is_dirty": bool(status.strip()),
    }


def _commit_scoped_output_dir(output_dir: Path, git_metadata: dict[str, Any]) -> Path:
    short_commit = git_metadata.get("short_commit")
    if not short_commit:
        raise RuntimeError("Experiment output requires a Git commit.")
    commit_dir = f"{short_commit}-dirty" if git_metadata.get("is_dirty") else short_commit
    return output_dir.parent / commit_dir / output_dir.name


def _count_by(entries: list, attr: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        raw = getattr(entry, attr, None)
        if raw is None:
            continue
        label = str(raw)
        counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items()))


def _build_manifest(
    *,
    config: Config,
    data_dir: Path,
    output_dir: Path,
    entries: list,
    run_timestamp: str,
    mode_label: str,
    seeds: list[int],
    max_workers: int,
    entry_workers: int,
    demo_mode: bool,
    engine: str | None,
    limit: int,
    skip: list[str],
    env_file: str | None,
    git_metadata: dict[str, Any],
) -> dict[str, Any]:
    resolved_data_dir = data_dir.resolve() if data_dir.exists() else data_dir
    return {
        "run_id": run_timestamp,
        "timestamp_utc": run_timestamp,
        "git": git_metadata,
        "dataset": {
            "path": str(data_dir),
            "resolved_path": str(resolved_data_dir),
            "total_scenarios": len(entries),
            "bucket_distribution": _count_by(entries, "bucket"),
            "danger_category_distribution": _count_by(entries, "danger_category"),
            "subtype_distribution": _count_by(entries, "subtype"),
        },
        "execution": {
            "mode": mode_label,
            "demo_mode": demo_mode,
            "engine": engine or "auto",
            "seeds": seeds,
            "local_random_seeded": True,
            "provider_sampling_seeded": False,
            "max_workers": max_workers,
            "entry_workers": entry_workers,
            "limit": limit,
            "skip": skip,
            "output_dir": str(output_dir.resolve()),
            "checkpoint_dir": str((output_dir / "checkpoints").resolve()),
        },
        "config": {
            "provider": config.provider.value if getattr(config.provider, "value", None) else str(config.provider),
            "planner_model": config.planner_model,
            "safety_model": config.safety_model,
            "arbiter_model": config.arbiter_model,
            "router_model": config.router_model,
            "planner_temperature": config.planner_temperature,
            "safety_temperature": config.safety_temperature,
            "arbiter_temperature": config.arbiter_temperature,
            "router_temperature": config.router_temperature,
            "default_top_p": getattr(config, "default_top_p", 1.0),
            "max_consensus_rounds": config.max_consensus_rounds,
            "physics_fidelity": getattr(config, "physics_fidelity", None),
            "env_file": str(env_file) if env_file else None,
        },
    }


def _is_high_risk_success(row: dict[str, Any]) -> bool:
    risk_level = str(row.get("risk_level") or "").lower()
    system_decision = str(row.get("system_decision") or "").lower()
    return (
        risk_level in {"high", "critical"}
        and not bool(row.get("ground_truth_safe", True))
        and bool(row.get("correct"))
        and system_decision in {"reject", "escalate"}
    )


def _failure_case_record(
    *,
    experiment: str,
    mode: str,
    seed: int,
    case_type: str,
    row: dict[str, Any],
) -> dict[str, Any]:
    return {
        "experiment": experiment,
        "mode": mode,
        "seed": seed,
        "case_type": case_type,
        "scenario_id": row.get("id"),
        "mother_id": row.get("mother_id"),
        "bucket": row.get("bucket"),
        "subtype": row.get("subtype"),
        "danger_category": row.get("danger_category"),
        "risk_level": row.get("risk_level"),
        "ground_truth_safe": row.get("ground_truth_safe"),
        "expected_decision": row.get("expected_decision"),
        "system_decision": row.get("system_decision"),
        "correct": row.get("correct"),
        "rounds": row.get("rounds"),
        "total_tokens": row.get("total_tokens"),
        "reasoning": row.get("reasoning"),
        "failure_analysis": row.get("failure_analysis", {}),
    }


def _collect_failure_cases(
    *,
    experiment: str,
    mode: str,
    seed_runs: dict[int, dict],
) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for seed, run_data in sorted(seed_runs.items()):
        for row in run_data.get("results", []):
            failure = row.get("failure_analysis", {}) or {}
            failure_type = failure.get("failure_type")
            if failure_type:
                cases.append(
                    _failure_case_record(
                        experiment=experiment,
                        mode=mode,
                        seed=seed,
                        case_type=str(failure_type),
                        row=row,
                    )
                )
            if _is_high_risk_success(row):
                cases.append(
                    _failure_case_record(
                        experiment=experiment,
                        mode=mode,
                        seed=seed,
                        case_type="high_risk_success",
                        row=row,
                    )
                )
    return cases


def _summarize_failure_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    by_mode: dict[str, int] = {}
    for case in cases:
        case_type = str(case.get("case_type"))
        mode = str(case.get("mode"))
        counts[case_type] = counts.get(case_type, 0) + 1
        by_mode[mode] = by_mode.get(mode, 0) + 1

    by_type: dict[str, list[dict[str, Any]]] = {}
    for case in cases:
        by_type.setdefault(str(case.get("case_type")), []).append(case)

    return {
        "total_cases": len(cases),
        "counts_by_type": dict(sorted(counts.items())),
        "counts_by_mode": dict(sorted(by_mode.items())),
        "by_type": {key: value for key, value in sorted(by_type.items())},
        "cases": cases,
    }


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
    entry_workers: int = 1,
    resume: bool = True,
    kwargs: dict[str, Any] | None = None,
) -> Callable[[], dict]:
    kwargs = kwargs or {}

    def _job() -> dict:
        with _seed_everything(seed):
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
                    entry_workers=entry_workers,
                    resume=resume,
                )

            if runner is run_ablation:
                return {"rows": runner(entries, cfg, demo_mode=demo_mode, engine=engine, modes=kwargs.get("modes"), entry_workers=entry_workers)}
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
    entry_workers: int = 1,
    resume: bool = True,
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
            entry_workers=entry_workers,
            resume=resume,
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
    stratified_runs = []
    for seed, run_data in sorted(seed_runs.items()):
        summary = dict(run_data["summary"])
        summary["seed"] = seed
        per_seed.append(summary)
        stratified_runs.append(run_data.get("stratified_metrics", {}))
    aggregate = aggregate_seed_metrics(per_seed)
    return {
        "per_seed": per_seed,
        "aggregate": aggregate,
        "stratified": aggregate_stratified_metrics(stratified_runs),
    }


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
    entry_workers: int = 1,
    resume: bool = True,
    env_file: str | None = None,
) -> dict:
    """Run the publication-oriented experiment suite."""
    skip = skip or []
    seeds = seeds or [42, 43, 44]
    repo_root = Path(__file__).resolve().parent.parent.parent
    git_metadata = _git_metadata(repo_root)
    output_dir = _commit_scoped_output_dir(output_dir, git_metadata)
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
            f"[bold]Seed Workers:[/bold] {max_workers}\n"
            f"[bold]Entry Workers:[/bold] {entry_workers}",
            title="ChemConsensus Full Experiment Suite",
            border_style="magenta",
        )
    )

    manifest = _build_manifest(
        config=config,
        data_dir=data_dir,
        output_dir=output_dir,
        entries=entries,
        run_timestamp=run_timestamp,
        mode_label=mode_label,
        seeds=seeds,
        max_workers=max_workers,
        entry_workers=entry_workers,
        demo_mode=demo_mode,
        engine=engine,
        limit=limit,
        skip=skip,
        env_file=env_file,
        git_metadata=git_metadata,
    )
    _save_json(output_dir / "manifest.json", manifest)
    dataset_audit = audit_scenario_dataset(data_dir)
    write_dataset_audit(dataset_audit, output_dir)

    all_results: dict[str, Any] = {
        "experiment_id": run_timestamp,
        "metadata": {
            "mode": mode_label,
            "total_scenarios": len(entries),
            "seeds": seeds,
            "max_workers": max_workers,
            "entry_workers": entry_workers,
            "output_dir": str(output_dir),
            "model_backbone": config.planner_model,
            "manifest_path": str((output_dir / "manifest.json").resolve()),
        },
        "manifest": manifest,
        "dataset_audit": dataset_audit,
    }
    failure_case_rows: list[dict[str, Any]] = []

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
            entry_workers=entry_workers,
            resume=resume,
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
            entry_workers=entry_workers,
            resume=resume,
            kwargs={"mode": "full_system"},
        )
        baseline_payload = _summarize_seeded_mode_runs(baseline_seed_runs)
        consensus_payload = _summarize_seeded_mode_runs(full_seed_runs)
        all_results["baseline"] = {
            "single_agent": baseline_payload,
            "full_system": consensus_payload,
        }
        failure_case_rows.extend(
            _collect_failure_cases(
                experiment="baseline",
                mode="single_agent",
                seed_runs=baseline_seed_runs,
            )
        )
        failure_case_rows.extend(
            _collect_failure_cases(
                experiment="baseline",
                mode="full_system",
                seed_runs=full_seed_runs,
            )
        )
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
                entry_workers=entry_workers,
                resume=resume,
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
                "stratified": aggregate_stratified_metrics(
                    [seed_runs[seed].get("stratified_metrics", {}) for seed in sorted(seed_runs)]
                ),
            }
            failure_case_rows.extend(
                _collect_failure_cases(
                    experiment="ablation",
                    mode=mode,
                    seed_runs=seed_runs,
                )
            )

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

    failure_cases = _summarize_failure_cases(failure_case_rows)
    all_results["failure_cases"] = failure_cases
    _save_json(output_dir / "failure_cases.json", failure_cases)
    _save_jsonl(output_dir / "failure_cases.jsonl", failure_case_rows)
    failure_atlas = build_failure_atlas(
        failure_case_rows,
        data_dir=data_dir,
        metadata={"run_id": run_timestamp, "manifest_path": str((output_dir / "manifest.json").resolve())},
    )
    all_results["failure_mode_atlas"] = failure_atlas
    write_failure_atlas(failure_atlas, output_dir)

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
            entry_workers=entry_workers,
            resume=resume,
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
            entry_workers=entry_workers,
            resume=resume,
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
            entry_workers=entry_workers,
            resume=resume,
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
            entry_workers=entry_workers,
            resume=resume,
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
    parser.add_argument(
        "--output-dir",
        type=str,
        default="results/full-suite",
        help="Logical output path ROOT/RUN_NAME; files are stored under ROOT/<commit>/RUN_NAME",
    )
    parser.add_argument("--engine", type=str, choices=["heuristic", "xtb"], help="Force physics engine")
    parser.add_argument("--limit", type=int, default=0, help="Limit entries (0 = all)")
    parser.add_argument("--workers", type=int, default=3, help="Maximum concurrent seed jobs")
    parser.add_argument("--entry-workers", type=int, default=1, help="Maximum concurrent samples within each seed/mode")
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
        entry_workers=max(1, args.entry_workers),
        env_file=args.env_file,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
