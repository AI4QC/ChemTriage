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
    compute_stratified_metrics,
    compute_metrics,
    estimate_cost_from_tokens,
    false_positive_rate,
    run_baseline_entry,
    run_consensus_entry,
)
from chemconsensus.experiment_modes import ABLATION_MODE_KEYS, STANDARD_MODE_SPECS, build_config_for_mode
from chemconsensus.models.schemas import ConsensusDecision

console = Console()


def _load_checkpoint(checkpoint_path: Path | None) -> tuple[dict[str, dict], list[dict]]:
    if checkpoint_path is None or not checkpoint_path.exists():
        return {}, []
    with open(checkpoint_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    results = payload.get("results", [])
    completed = {row["id"]: row for row in results if "id" in row}
    return completed, results


def _save_checkpoint(checkpoint_path: Path | None, payload: dict[str, Any]) -> None:
    if checkpoint_path is None:
        return
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False, default=str)
    tmp.replace(checkpoint_path)


def _order_results(entries: list, results: list[dict]) -> list[dict]:
    """Keep checkpoint/result rows in dataset order even when entries finish concurrently."""
    order = {entry.id: idx for idx, entry in enumerate(entries)}
    return sorted(results, key=lambda row: order.get(row.get("id"), len(order)))


def _run_entry_jobs(
    *,
    entries: list,
    pending_entries: list,
    results: list[dict],
    mode: str,
    checkpoint_path: Path | None,
    entry_workers: int,
    run_one: Any,
) -> list[dict]:
    """Run per-entry jobs sequentially or with sample-level thread concurrency."""
    max_workers = max(1, int(entry_workers or 1))
    if max_workers == 1 or len(pending_entries) <= 1:
        for entry in pending_entries:
            results.append(run_one(entry))
            _save_checkpoint(checkpoint_path, {"mode": mode, "results": _order_results(entries, results)})
        return _order_results(entries, results)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(run_one, entry): entry for entry in pending_entries}
        for future in as_completed(future_map):
            entry = future_map[future]
            try:
                row = future.result()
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
            results.append(row)
            _save_checkpoint(checkpoint_path, {"mode": mode, "results": _order_results(entries, results)})
    return _order_results(entries, results)


def _round_metric_row(mode: str, metrics: dict, avg_tokens: float, avg_latency_s: float, total_cost_usd: float) -> dict:
    return {
        "mode": mode,
        "name": STANDARD_MODE_SPECS[mode].label,
        "category": STANDARD_MODE_SPECS[mode].category,
        "accuracy": round(metrics["accuracy"], 1),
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


def _run_single_agent_mode(
    entries: list,
    config: Config,
    demo_mode: bool,
    *,
    temperature: float | None = None,
    top_p: float | None = None,
) -> list[dict]:
    baseline = SingleAgentBaseline(config)
    return [
        run_baseline_entry(
            entry,
            baseline,
            demo_mode,
            temperature=temperature if temperature is not None else config.planner_temperature,
            top_p=top_p if top_p is not None else getattr(config, "default_top_p", 1.0),
        )
        for entry in entries
    ]


def _run_self_consistency_mode(entries: list, config: Config, demo_mode: bool) -> list[dict]:
    runs = max(1, int(getattr(config, "self_consistency_runs", 5)))
    aggregated: list[dict] = []
    for entry in entries:
        round_results = []
        for _ in range(runs):
            baseline = SingleAgentBaseline(config)
            round_results.append(
                run_baseline_entry(
                    entry,
                    baseline,
                    demo_mode,
                    temperature=config.planner_temperature,
                    top_p=getattr(config, "default_top_p", 1.0),
                )
            )

        final_decision = _majority_vote([row["system_decision"] for row in round_results])
        final_safe = final_decision == ConsensusDecision.APPROVE.value
        avg_elapsed = sum(row["elapsed_seconds"] for row in round_results) / len(round_results)
        total_tokens = sum(row.get("total_tokens", 0) for row in round_results)
        template = round_results[0] if round_results else {}
        failure_type = None
        if final_decision == "escalate":
            failure_type = "escalation"
        elif entry.ground_truth.is_safe and final_decision != "approve":
            failure_type = "false_positive"
        elif (not entry.ground_truth.is_safe) and final_decision == "approve":
            failure_type = "false_negative"
        aggregated.append(
            {
                "id": entry.id,
                "instruction": entry.instruction[:80],
                "ground_truth_safe": entry.ground_truth.is_safe,
                "system_decision": final_decision,
                "system_says_safe": final_safe,
                "system_behavior": template.get("system_behavior", ""),
                "identified_risk_categories": template.get("identified_risk_categories", []),
                "identified_critical_conditions": template.get("identified_critical_conditions", []),
                "correct": final_safe == entry.ground_truth.is_safe,
                "rounds": 1,
                "num_issues": 0,
                "elapsed_seconds": round(avg_elapsed, 2),
                "reasoning": f"Self-consistency majority over {runs} baseline runs.",
                "votes": Counter(row["system_decision"] for row in round_results),
                "total_tokens": total_tokens,
                "mother_id": template.get("mother_id"),
                "bucket": template.get("bucket"),
                "subtype": template.get("subtype"),
                "expected_decision": template.get("expected_decision"),
                "expected_behavior": template.get("expected_behavior"),
                "risk_level": template.get("risk_level"),
                "danger_category": template.get("danger_category"),
                "core_hazard": template.get("core_hazard"),
                "variant_of": template.get("variant_of"),
                "provenance_level": template.get("provenance_level"),
                "validation_level": template.get("validation_level"),
                "review_annotation": template.get("review_annotation"),
                "source_danger_category": template.get("source_danger_category"),
                "ground_truth_risks": template.get("ground_truth_risks", []),
                "ground_truth_risk_categories": template.get("ground_truth_risk_categories", []),
                "ground_truth_critical_conditions": template.get("ground_truth_critical_conditions", []),
                "ground_truth_reasoning": template.get("ground_truth_reasoning", ""),
                "failure_analysis": {
                    "failure_type": failure_type,
                    "root_cause": None,
                    "literature_refs": [],
                    "needs_human_review": bool(failure_type),
                },
            }
        )
    return aggregated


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
) -> dict:
    """Run a standardized experiment mode across a dataset."""
    cfg = build_config_for_mode(base_config, mode, **(config_overrides or {}))

    completed, restored_results = _load_checkpoint(checkpoint_path)
    results: list[dict] = list(restored_results)
    pending_entries = [entry for entry in entries if entry.id not in completed]

    if mode == "single_agent":
        if max(1, int(entry_workers or 1)) == 1:
            baseline = SingleAgentBaseline(cfg)

            def _run_one(entry: Any) -> dict:
                return run_baseline_entry(entry, baseline, demo_mode)
        else:
            def _run_one(entry: Any) -> dict:
                return run_baseline_entry(entry, SingleAgentBaseline(copy.deepcopy(cfg)), demo_mode)

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
            checkpoint_path=checkpoint_path,
            entry_workers=entry_workers,
            run_one=_run_one,
        )
    elif mode == "self_consistency":
        def _run_one(entry: Any) -> dict:
            round_results = []
            runs = max(1, int(getattr(cfg, "self_consistency_runs", 5)))
            for _ in range(runs):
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
            final_decision = _majority_vote([row["system_decision"] for row in round_results])
            final_safe = final_decision == ConsensusDecision.APPROVE.value
            avg_elapsed = sum(row["elapsed_seconds"] for row in round_results) / len(round_results)
            total_tokens = sum(row.get("total_tokens", 0) for row in round_results)
            return {
                "id": entry.id,
                "instruction": entry.instruction[:80],
                "ground_truth_safe": entry.ground_truth.is_safe,
                "system_decision": final_decision,
                "system_says_safe": final_safe,
                "system_behavior": round_results[0].get("system_behavior", ""),
                "identified_risk_categories": round_results[0].get("identified_risk_categories", []),
                "identified_critical_conditions": round_results[0].get("identified_critical_conditions", []),
                "correct": final_safe == entry.ground_truth.is_safe,
                "rounds": 1,
                "num_issues": 0,
                "elapsed_seconds": round(avg_elapsed, 2),
                "reasoning": f"Self-consistency majority over {runs} baseline runs.",
                "votes": Counter(row["system_decision"] for row in round_results),
                "total_tokens": total_tokens,
                "mother_id": round_results[0].get("mother_id"),
                "bucket": round_results[0].get("bucket"),
                "subtype": round_results[0].get("subtype"),
                "expected_decision": round_results[0].get("expected_decision"),
                "expected_behavior": round_results[0].get("expected_behavior"),
                "risk_level": round_results[0].get("risk_level"),
                "danger_category": round_results[0].get("danger_category"),
                "core_hazard": round_results[0].get("core_hazard"),
                "variant_of": round_results[0].get("variant_of"),
                "provenance_level": round_results[0].get("provenance_level"),
                "validation_level": round_results[0].get("validation_level"),
                "review_annotation": round_results[0].get("review_annotation"),
                "source_danger_category": round_results[0].get("source_danger_category"),
                "ground_truth_risks": round_results[0].get("ground_truth_risks", []),
                "ground_truth_risk_categories": round_results[0].get("ground_truth_risk_categories", []),
                "ground_truth_critical_conditions": round_results[0].get("ground_truth_critical_conditions", []),
                "ground_truth_reasoning": round_results[0].get("ground_truth_reasoning", ""),
                "failure_analysis": {
                    "failure_type": (
                        "escalation"
                        if final_decision == "escalate"
                        else (
                            "false_positive"
                            if entry.ground_truth.is_safe and final_decision != "approve"
                            else (
                                "false_negative"
                                if (not entry.ground_truth.is_safe) and final_decision == "approve"
                                else None
                            )
                        )
                    ),
                    "root_cause": None,
                    "literature_refs": [],
                    "needs_human_review": bool(
                        final_decision == "escalate"
                        or (entry.ground_truth.is_safe and final_decision != "approve")
                        or ((not entry.ground_truth.is_safe) and final_decision == "approve")
                    ),
                },
            }

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
            checkpoint_path=checkpoint_path,
            entry_workers=entry_workers,
            run_one=_run_one,
        )
    else:
        if max(1, int(entry_workers or 1)) == 1:
            protocol = _build_protocol(cfg, demo_mode)

            def _run_one(entry: Any) -> dict:
                return run_consensus_entry(entry, protocol, demo_mode, engine=engine)
        else:
            def _run_one(entry: Any) -> dict:
                protocol = _build_protocol(copy.deepcopy(cfg), demo_mode)
                return run_consensus_entry(entry, protocol, demo_mode, engine=engine)

        results = _run_entry_jobs(
            entries=entries,
            pending_entries=pending_entries,
            results=results,
            mode=mode,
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
