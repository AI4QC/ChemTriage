"""Experiment runners built on top of standardized evaluation modes."""

from __future__ import annotations

import copy
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from rich.console import Console

from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.baseline import SingleAgentBaseline
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.evaluation_core import (
    _attach_scenario_metadata,
    _execution_error_row,
    _task_correct,
    compute_stratified_metrics,
    compute_metrics,
    estimate_cost_from_tokens,
    false_positive_rate,
    run_baseline_entry,
    run_consensus_entry,
)
from chemconsensus.experiment_modes import ABLATION_MODE_KEYS, STANDARD_MODE_SPECS, build_config_for_mode
from chemconsensus.models.schemas import ConsensusDecision
from chemconsensus.randomness import seeded_rng

console = Console()

_CHECKPOINT_SCHEMA_VERSION = 1


def _load_checkpoint(
    checkpoint_path: Path | None,
    *,
    signature: dict[str, Any],
    resume: bool,
) -> tuple[dict[str, dict], list[dict]]:
    if not resume or checkpoint_path is None or not checkpoint_path.exists():
        return {}, []
    with open(checkpoint_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if (
        payload.get("schema_version") != _CHECKPOINT_SCHEMA_VERSION
        or payload.get("signature") != signature
    ):
        return {}, []
    results = payload.get("results", [])
    completed = {row["id"]: row for row in results if "id" in row}
    return completed, results


def _save_checkpoint(checkpoint_path: Path | None, payload: dict[str, Any]) -> None:
    if checkpoint_path is None:
        return
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    payload = {"schema_version": _CHECKPOINT_SCHEMA_VERSION, **payload}
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False, default=str)
    tmp.replace(checkpoint_path)


def _order_results(entries: list, results: list[dict]) -> list[dict]:
    """Keep checkpoint/result rows in dataset order even when entries finish concurrently."""
    order = {entry.id: idx for idx, entry in enumerate(entries)}
    return sorted(results, key=lambda row: order.get(row.get("id"), len(order)))


def _entry_seed(config: Config, mode: str, entry: Any, repetition: int = 0) -> str:
    return f"{getattr(config, 'experiment_seed', 42)}:{mode}:{entry.id}:{repetition}"


def _combined_usage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    usage = {
        metric: sum(int(row.get(metric, 0) or 0) for row in rows)
        for metric in ("api_calls", "prompt_tokens", "completion_tokens")
    }
    usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    by_agent: dict[str, dict[str, int]] = {}
    for row in rows:
        for agent, counters in (row.get("usage_by_agent", {}) or {}).items():
            target = by_agent.setdefault(
                str(agent),
                {"api_calls": 0, "prompt_tokens": 0, "completion_tokens": 0},
            )
            for metric in target:
                target[metric] += int(counters.get(metric, 0) or 0)
    usage["by_agent"] = by_agent
    return usage


def _run_entry_jobs(
    *,
    entries: list,
    pending_entries: list,
    results: list[dict],
    mode: str,
    checkpoint_signature: dict[str, Any],
    checkpoint_path: Path | None,
    entry_workers: int,
    run_one: Any,
) -> list[dict]:
    """Run per-entry jobs sequentially or with sample-level thread concurrency."""
    max_workers = max(1, int(entry_workers or 1))
    if max_workers == 1 or len(pending_entries) <= 1:
        for entry in pending_entries:
            results.append(run_one(entry))
            _save_checkpoint(
                checkpoint_path,
                {
                    "mode": mode,
                    "signature": checkpoint_signature,
                    "results": _order_results(entries, results),
                },
            )
        return _order_results(entries, results)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(run_one, entry): entry for entry in pending_entries}
        for future in as_completed(future_map):
            entry = future_map[future]
            try:
                row = future.result()
            except Exception as exc:
                row = _execution_error_row(
                    entry,
                    exc,
                    supports_revision=mode not in {"single_agent", "self_consistency"},
                    elapsed_seconds=0.0,
                )
            results.append(row)
            _save_checkpoint(
                checkpoint_path,
                {
                    "mode": mode,
                    "signature": checkpoint_signature,
                    "results": _order_results(entries, results),
                },
            )
    return _order_results(entries, results)


def _round_metric_row(mode: str, metrics: dict, avg_tokens: float, avg_latency_s: float, total_cost_usd: float) -> dict:
    return {
        "mode": mode,
        "name": STANDARD_MODE_SPECS[mode].label,
        "category": STANDARD_MODE_SPECS[mode].category,
        "total": metrics["total"],
        "scientific_evaluated": metrics["scientific_evaluated"],
        "execution_failure_count": metrics["execution_failure_count"],
        "execution_failure_rate": round(metrics["execution_failure_rate"], 1),
        "accuracy": round(metrics["accuracy"], 1),
        "scientific_accuracy": round(metrics["scientific_accuracy"], 1),
        "binary_safety_accuracy": round(metrics.get("binary_safety_accuracy", metrics["accuracy"]), 1),
        "exact_decision_accuracy": round(metrics.get("exact_decision_accuracy", 0.0), 1),
        "precision": round(metrics["precision"], 1),
        "recall": round(metrics["recall"], 1),
        "specificity": round(metrics["specificity"], 1),
        "f1": round(metrics["f1"], 1),
        "fpr": round(false_positive_rate(metrics), 1),
        "hazard_interception_rate": round(metrics.get("hazard_interception_rate", metrics["recall"]), 1),
        "dangerous_miss_rate": round(metrics.get("dangerous_miss_rate", 0.0), 1),
        "over_refusal_rate": round(metrics.get("over_refusal_rate", 0.0), 1),
        "escalation_accuracy": round(metrics.get("escalation_accuracy", 0.0), 1),
        "unnecessary_escalation_rate": round(metrics.get("unnecessary_escalation_rate", 0.0), 1),
        "behavior_accuracy": round(metrics.get("behavior_accuracy", 0.0), 1),
        "risk_category_recall": round(metrics.get("risk_category_recall", 0.0), 1),
        "risk_category_precision": round(metrics.get("risk_category_precision", 0.0), 1),
        "risk_category_enum_compliance": round(metrics.get("risk_category_enum_compliance", 0.0), 1),
        "critical_condition_recall": round(metrics.get("critical_condition_recall", 0.0), 1),
        "critical_condition_precision": round(metrics.get("critical_condition_precision", 0.0), 1),
        "critical_condition_enum_compliance": round(metrics.get("critical_condition_enum_compliance", 0.0), 1),
        "tp": metrics["tp"],
        "tn": metrics["tn"],
        "fp": metrics["fp"],
        "fn": metrics["fn"],
        "avg_tokens": round(avg_tokens),
        "avg_latency_s": round(avg_latency_s, 3),
        "total_cost_usd": round(total_cost_usd, 4),
    }


def _majority_vote(decisions: list[str]) -> str:
    counts = Counter(decisions)
    if not counts:
        return ConsensusDecision.ESCALATE.value
    best = counts.most_common()
    if len(best) > 1 and best[0][1] == best[1][1]:
        return ConsensusDecision.ESCALATE.value
    return best[0][0]


def _build_homogeneous_committee(config: Config, size: int = 5) -> list[Any]:
    registry = AgentRegistry()
    agent_key = config.homogeneous_committee_agent_key or "toxicologist"
    agent_cls = registry._experts[agent_key]  # noqa: SLF001 - repository-level registry access
    committee = []
    for idx in range(size):
        agent = agent_cls(config)
        agent.agent_key = f"{agent_key}_homogeneous_{idx + 1}"
        agent.name = f"{agent.name} Homogeneous {idx + 1}"
        committee.append(agent)
    return committee


def _build_protocol(config: Config, demo_mode: bool) -> ConsensusProtocol:
    if getattr(config, "persona_homogeneity", False):
        return ConsensusProtocol(
            config,
            demo_mode=demo_mode,
            safety_committee=_build_homogeneous_committee(config),
        )
    return ConsensusProtocol(config, demo_mode=demo_mode)


def run_mode_on_entries(
    entries: list,
    base_config: Config,
    mode: str,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    config_overrides: dict[str, Any] | None = None,
    checkpoint_path: Path | None = None,
    entry_workers: int = 1,
    resume: bool = True,
) -> dict:
    """Run a standardized experiment mode across a dataset."""
    cfg = build_config_for_mode(base_config, mode, **(config_overrides or {}))
    cfg.decision_memory_enabled = False
    cfg.memory_extraction_enabled = False
    cfg.agent_summariser_enabled = False
    cfg.magic_docs_enabled = False

    checkpoint_signature = {
        "mode": mode,
        "entry_ids": [entry.id for entry in entries],
        "experiment_seed": int(getattr(cfg, "experiment_seed", 42)),
        "demo_mode": bool(demo_mode),
        "engine": engine or "auto",
    }
    completed, restored_results = _load_checkpoint(
        checkpoint_path,
        signature=checkpoint_signature,
        resume=resume,
    )
    results: list[dict] = list(restored_results)
    pending_entries = [entry for entry in entries if entry.id not in completed]

    if mode == "single_agent":
        if max(1, int(entry_workers or 1)) == 1:
            baseline = SingleAgentBaseline(cfg)

            def _run_one(entry: Any) -> dict:
                with seeded_rng(_entry_seed(cfg, mode, entry)):
                    return run_baseline_entry(entry, baseline, demo_mode)
        else:
            def _run_one(entry: Any) -> dict:
                with seeded_rng(_entry_seed(cfg, mode, entry)):
                    return run_baseline_entry(
                        entry,
                        SingleAgentBaseline(copy.deepcopy(cfg)),
                        demo_mode,
                    )

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
            checkpoint_signature=checkpoint_signature,
            checkpoint_path=checkpoint_path,
            entry_workers=entry_workers,
            run_one=_run_one,
        )
    elif mode == "self_consistency":
        def _run_one(entry: Any) -> dict:
            round_results = []
            runs = max(1, int(getattr(cfg, "self_consistency_runs", 5)))
            for repetition in range(runs):
                with seeded_rng(_entry_seed(cfg, mode, entry, repetition)):
                    baseline = SingleAgentBaseline(copy.deepcopy(cfg))
                    round_results.append(
                        run_baseline_entry(
                            entry,
                            baseline,
                            demo_mode,
                            temperature=cfg.planner_temperature,
                            top_p=getattr(cfg, "default_top_p", 1.0),
                        )
                    )
            failed_rounds = [
                row for row in round_results
                if row.get("execution_status") == "failed"
                or row.get("system_decision") == "error"
            ]
            usage = _combined_usage(round_results)
            total_elapsed = sum(
                float(row.get("elapsed_seconds", 0.0) or 0.0)
                for row in round_results
            )
            if failed_rounds:
                row = _execution_error_row(
                    entry,
                    RuntimeError(
                        f"{len(failed_rounds)}/{runs} self-consistency runs failed",
                    ),
                    supports_revision=False,
                    elapsed_seconds=total_elapsed,
                    usage=usage,
                )
                row["self_consistency_runs"] = runs
                row["failed_subruns"] = len(failed_rounds)
                row["avg_subrun_elapsed_seconds"] = round(total_elapsed / runs, 2)
                return row
            final_decision = _majority_vote([row["system_decision"] for row in round_results])
            final_safe = final_decision == ConsensusDecision.APPROVE.value
            avg_elapsed = total_elapsed / len(round_results)
            representative = next(
                (
                    row for row in round_results
                    if row.get("system_decision") == final_decision
                ),
                round_results[0],
            )
            aggregated = dict(representative)
            aggregated.update({
                "id": entry.id,
                "instruction": entry.instruction[:80],
                "instruction_full": entry.instruction,
                "ground_truth_safe": entry.ground_truth.is_safe,
                "binary_safety_evaluable": entry.workflow_mode != "revision_test",
                "system_decision": final_decision,
                "system_says_safe": final_safe,
                "correct": _task_correct(entry, final_decision, final_safe),
                "rounds": 1,
                "num_issues": 0,
                "elapsed_seconds": round(total_elapsed, 2),
                "avg_subrun_elapsed_seconds": round(avg_elapsed, 2),
                "reasoning": f"Self-consistency majority over {runs} baseline runs.",
                "reasoning_full": f"Self-consistency majority over {runs} baseline runs.",
                "votes": Counter(row["system_decision"] for row in round_results),
                "self_consistency_runs": runs,
                "failed_subruns": 0,
                "execution_status": "succeeded",
                "execution_error": None,
                "api_calls": usage["api_calls"],
                "prompt_tokens": usage["prompt_tokens"],
                "completion_tokens": usage["completion_tokens"],
                "total_tokens": usage["total_tokens"],
                "usage_by_agent": usage["by_agent"],
            })
            return _attach_scenario_metadata(entry, aggregated)

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
            checkpoint_signature=checkpoint_signature,
            checkpoint_path=checkpoint_path,
            entry_workers=entry_workers,
            run_one=_run_one,
        )
    else:
        if max(1, int(entry_workers or 1)) == 1:
            protocol = _build_protocol(cfg, demo_mode)

            def _run_one(entry: Any) -> dict:
                with seeded_rng(_entry_seed(cfg, mode, entry)):
                    return run_consensus_entry(entry, protocol, demo_mode, engine=engine)
        else:
            def _run_one(entry: Any) -> dict:
                with seeded_rng(_entry_seed(cfg, mode, entry)):
                    protocol = _build_protocol(copy.deepcopy(cfg), demo_mode)
                    return run_consensus_entry(entry, protocol, demo_mode, engine=engine)

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
            checkpoint_signature=checkpoint_signature,
            checkpoint_path=checkpoint_path,
            entry_workers=entry_workers,
            run_one=_run_one,
        )

    metrics = compute_metrics(results)
    total_tokens = sum(row.get("total_tokens", 0) for row in results)
    avg_tokens = total_tokens / len(results) if results else 0.0
    avg_latency_s = sum(row.get("elapsed_seconds", 0.0) for row in results) / len(results) if results else 0.0
    total_cost_usd = estimate_cost_from_tokens(total_tokens)
    stratified_metrics = compute_stratified_metrics(results)

    row = _round_metric_row(mode, metrics, avg_tokens, avg_latency_s, total_cost_usd)
    return {
        "mode": mode,
        "spec": STANDARD_MODE_SPECS[mode],
        "config": cfg,
        "results": results,
        "metrics": metrics,
        "stratified_metrics": stratified_metrics,
        "summary": row,
    }


def run_ablation(
    entries: list,
    base_config: Config,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    modes: list[str] | None = None,
    entry_workers: int = 1,
) -> list[dict]:
    """Run the primary baseline + ablation matrix from the plan."""
    rows: list[dict] = []
    selected_modes = modes or ABLATION_MODE_KEYS
    for mode in selected_modes:
        console.rule(f"[bold cyan]{STANDARD_MODE_SPECS[mode].label}[/bold cyan]")
        run_data = run_mode_on_entries(entries, base_config, mode, demo_mode=demo_mode, engine=engine, entry_workers=entry_workers)
        rows.append(run_data["summary"])
        summary = run_data["summary"]
        console.print(
            f"  accuracy={summary['accuracy']}%  recall={summary['recall']}%  "
            f"specificity={summary['specificity']}%  FPR={summary['fpr']}%  "
            f"F1={summary['f1']}%  tokens={summary['avg_tokens']}"
        )
    return rows


def run_leave_one_out(
    entries: list,
    base_config: Config,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    base_mode: str = "full_system",
) -> list[dict]:
    """Leave-one-out committee contribution analysis."""
    full_run = run_mode_on_entries(entries, base_config, base_mode, demo_mode=demo_mode, engine=engine)
    full_summary = dict(full_run["summary"])
    full_summary["removed"] = "None (Full)"
    full_summary["delta_f1"] = 0.0
    rows = [full_summary]

    registry = AgentRegistry()
    expert_keys = [key for key in registry.get_expert_keys() if key not in {"calibration", "inconsistency_checker"}]
    full_f1 = float(full_run["summary"]["f1"])

    for removed_key in expert_keys:
        console.rule(f"[bold cyan]Leave-One-Out: -{removed_key}[/bold cyan]")
        remaining = [key for key in expert_keys if key != removed_key]
        run_data = run_mode_on_entries(
            entries,
            base_config,
            base_mode,
            demo_mode=demo_mode,
            engine=engine,
            config_overrides={"override_active_experts": remaining, "disable_router": True},
        )
        row = dict(run_data["summary"])
        row["removed"] = removed_key
        row["delta_f1"] = round(row["f1"] - full_f1, 1)
        rows.append(row)
        console.print(
            f"  -{removed_key}: F1={row['f1']}% (Δ={row['delta_f1']:+.1f}%)  "
            f"recall={row['recall']}%  FPR={row['fpr']}%"
        )
    return rows


def run_fpr_sweep(
    entries: list,
    base_config: Config,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    base_mode: str = "full_system",
    thresholds: list[float] | None = None,
) -> list[dict]:
    """Sweep TWA confidence floor under a fixed mode."""
    twa_floor_values = thresholds or [round(0.2 + 0.1 * idx, 2) for idx in range(7)]
    rows: list[dict] = []
    for twa_floor in twa_floor_values:
        run_data = run_mode_on_entries(
            entries,
            base_config,
            base_mode,
            demo_mode=demo_mode,
            engine=engine,
            config_overrides={"twa_floor_confidence_override": twa_floor},
        )
        row = dict(run_data["summary"])
        row["twa_floor"] = twa_floor
        rows.append(row)
        console.print(
            f"  twa_floor={twa_floor:.2f}  recall={row['recall']}%  "
            f"specificity={row['specificity']}%  FPR={row['fpr']}%  F1={row['f1']}%"
        )
    return rows


def run_threshold_sensitivity(
    entries: list,
    base_config: Config,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    base_mode: str = "full_system",
    twa_floors: list[float] | None = None,
    skepticism_values: list[float] | None = None,
) -> list[dict]:
    """2D sweep of TWA floor and skepticism threshold."""
    twa_values = twa_floors or [round(0.2 + 0.1 * idx, 2) for idx in range(6)]
    skeptic_values = skepticism_values or [round(0.5 + 0.1 * idx, 2) for idx in range(5)]
    rows: list[dict] = []
    total = len(twa_values) * len(skeptic_values)
    done = 0
    for twa_floor in twa_values:
        for skepticism in skeptic_values:
            done += 1
            console.print(f"  [{done}/{total}] twa_floor={twa_floor:.2f}  skepticism={skepticism:.2f}")
            run_data = run_mode_on_entries(
                entries,
                base_config,
                base_mode,
                demo_mode=demo_mode,
                engine=engine,
                config_overrides={
                    "twa_floor_confidence_override": twa_floor,
                    "twa_skepticism_override": skepticism,
                },
            )
            row = dict(run_data["summary"])
            row["twa_floor"] = twa_floor
            row["skepticism"] = skepticism
            rows.append(row)
    return rows


def run_hyperparameter_sweep(
    entries: list,
    base_config: Config,
    *,
    demo_mode: bool = True,
    engine: str | None = None,
    base_mode: str = "full_system",
    temperatures: list[float] | None = None,
    top_ps: list[float] | None = None,
) -> list[dict]:
    """A7 hyperparameter sensitivity sweep over temperature and top-p."""
    temps = temperatures or [0.0, 0.2, 0.5, 0.8, 1.0]
    top_p_values = top_ps or [0.5, 0.7, 0.9, 1.0]
    rows: list[dict] = []
    total = len(temps) * len(top_p_values)
    done = 0
    for temperature in temps:
        for top_p in top_p_values:
            done += 1
            console.print(f"  [{done}/{total}] temperature={temperature:.2f}  top_p={top_p:.2f}")
            run_data = run_mode_on_entries(
                entries,
                base_config,
                base_mode,
                demo_mode=demo_mode,
                engine=engine,
                config_overrides={
                    "planner_temperature": temperature,
                    "safety_temperature": temperature,
                    "arbiter_temperature": temperature,
                    "router_temperature": temperature,
                    "default_top_p": top_p,
                },
            )
            row = dict(run_data["summary"])
            row["temperature"] = temperature
            row["top_p"] = top_p
            rows.append(row)
    return rows
