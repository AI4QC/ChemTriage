#!/usr/bin/env python3
"""Build the JCIM-v1 manuscript numbers and tables from frozen evidence.

This script is deliberately separate from the historical paper builders.  Its
only scientific inputs are the source-bound dataset lock, the protocol-amended
held-out-r1 evaluation, and the post-hoc secondary error analysis named in the
manuscript contract.

Run:
    python scripts/build_jcim_v1_artifacts.py
    python scripts/build_jcim_v1_artifacts.py --check
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Any

from benchmark_profiles import get_profile
from run_locked_meor_matrix import MAX_RETRIES, REQUEST_TIMEOUT, SAMPLE_TIMEOUT


PROJECT = Path(__file__).resolve().parents[1]
MANUSCRIPT = PROJECT / "paper" / "jcim_v1"
GENERATED = MANUSCRIPT / "generated"
CONTRACT_PATH = MANUSCRIPT / "manuscript_contract.json"

H3_KEY = "MEOR-S-Terra-S-Sol-v2"
SOL_KEY = "S-Sol"
COMMITTEE_KEY = "M-Hetero-Fixed"
DECISIONS = ("approve", "escalate", "reject")

SYSTEMS = (
    (SOL_KEY, "Sol single reviewer", "Sol"),
    (COMMITTEE_KEY, "Fixed committee", "Committee"),
    (H3_KEY, "Ledger Router", "HThree"),
)

TABLE_LABEL = {
    SOL_KEY: "Sol single reviewer",
    COMMITTEE_KEY: "Fixed committee",
    H3_KEY: "Ledger Router",
}


# The manuscript uses American spelling; upstream analysis labels keep theirs.
DISPLAY_SPELLING = {
    "Authorisation": "Authorization",
    "Characterisation": "Characterization",
}


def display_label(text: str) -> str:
    for british, american in DISPLAY_SPELLING.items():
        text = text.replace(british, american)
    return text


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def source_path(contract: dict[str, Any], kind: str) -> Path:
    matches = [row["path"] for row in contract["evidence_sources"] if row["kind"] == kind]
    if len(matches) != 1:
        raise ValueError(f"expected one {kind!r} source, found {len(matches)}")
    path = PROJECT / matches[0]
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def close(left: float, right: float) -> bool:
    return math.isclose(float(left), float(right), rel_tol=0.0, abs_tol=1e-9)


def validate_sources(
    lock: dict[str, Any],
    formal: dict[str, Any],
    secondary: dict[str, Any],
    amendment: dict[str, Any],
    plan: dict[str, Any],
) -> None:
    if lock.get("status") != "reviewed_development_and_heldout_boundary_frozen":
        raise ValueError("dataset boundary is not frozen")
    dataset = lock["dataset"]
    if dataset["mother_count"] != 10 or dataset["sample_count"] != 30:
        raise ValueError("router-development set no longer matches 10 mothers / 30 samples")
    if dataset["heldout_mother_count"] != 34 or dataset["heldout_sample_count"] != 102:
        raise ValueError("held-out set no longer matches 34 mothers / 102 samples")
    if set(dataset["heldout_decision_counts"].values()) != {34}:
        raise ValueError("held-out classes are no longer balanced at 34 each")
    if lock["pre_execution_result_scan"]["heldout_result_hits"] != 0:
        raise ValueError("dataset lock records held-out result artifacts before execution")

    if formal.get("schema_version") != "meor_amended_r1_evaluation_v1":
        raise ValueError("unexpected formal-evaluation schema")
    if formal.get("analysis_scope") != "protocol-amended held-out r1 only":
        raise ValueError("formal evaluation is not the amended held-out-r1 analysis")
    if formal.get("repeat") != "r1" or formal.get("requested_samples_per_condition") != 102:
        raise ValueError("formal evaluation does not cover r1 with 102 requests per system")
    if formal.get("independent_mothers") != 34:
        raise ValueError("formal evaluation no longer uses 34 independent mothers")
    for key in (SOL_KEY, COMMITTEE_KEY, H3_KEY):
        if key not in formal["conditions"]:
            raise ValueError(f"formal evaluation is missing {key}")
        if formal["conditions"][key]["execution"]["unexplained_missing"]:
            raise ValueError(f"{key} contains unexplained missing runs")

    correction = formal["committee_checker_correction"]
    committee_execution = formal["conditions"][COMMITTEE_KEY]["execution"]
    if correction["api_calls"] != 152:
        raise ValueError("committee checker correction is not 152 calls")
    if committee_execution["total_api_calls"] != 1487:
        raise ValueError("committee execution total does not include the corrected call count")
    if not close(committee_execution["total_cost_usd"], 186.936358):
        raise ValueError("committee execution total does not use the corrected cost")

    original_gate = formal["original_preregistered_gate"]
    if original_gate["status"] != "FAIL" or original_gate["eligible_for_merge"] is not False:
        raise ValueError("original eligible_for_merge gate was changed")
    checks = formal["amended_router_checks"]
    if checks["supports_bounded_positive_r1_claim"] is not False:
        raise ValueError("amended claim status was unexpectedly promoted")
    if checks["checks"]["unsafe_release_not_worse_than_s_sol"] is not False:
        raise ValueError("strict unsafe-release check against Sol no longer fails")

    if secondary.get("status") != "posthoc_secondary_exploratory":
        raise ValueError("secondary analysis is not labelled post hoc and exploratory")
    if secondary.get("primary_result_unchanged") is not True:
        raise ValueError("secondary analysis no longer preserves the primary result")
    if secondary["h3_errors"]["false_escalations"]["n"] != 21:
        raise ValueError("unexpected H3 false-escalation count")
    if secondary["h3_errors"]["unsafe_releases"]["n"] != 6:
        raise ValueError("unexpected H3 unsafe-release count")
    if amendment.get("status") != "frozen_before_heldout_truth_read":
        raise ValueError("r1 amendment was not frozen before held-out truth was read")
    if amendment["truth_barrier"]["heldout_truth_read_before_amendment"] is not False:
        raise ValueError("r1 amendment does not preserve the held-out truth barrier")
    if plan.get("schema_version") != "meor_prereg_v3":
        raise ValueError("unexpected frozen protocol schema")
    if plan.get("conditions") != [
        "S-Sol",
        "M-Hetero-Fixed",
        "MEOR-S-Terra-S-Sol-v2",
    ]:
        raise ValueError("frozen protocol condition list differs")
    execution = plan.get("execution") or {}
    if execution.get("repeats") != 3 or len(
        execution.get("balanced_run_order") or []
    ) != 3:
        raise ValueError("frozen protocol no longer defines nine units")
    if (plan.get("provider_protocol") or {}).get(
        "openrouter_requests_allowed"
    ) is not False:
        raise ValueError("frozen protocol must forbid OpenRouter requests")
    if (plan.get("rate_protocol") or {}).get("name") != (
        "repository_protocol_frozen_openai"
    ):
        raise ValueError("frozen protocol does not use the repository rate card")


def validate_discrimination(discrimination: dict[str, Any]) -> None:
    """Refuse to build if the post-hoc boundary analysis has changed character.

    The within-system interval for H3 excludes zero while the paired
    H3-minus-Sol difference does not. That gap is the whole reason the claim is
    bounded, so a rebuild that silently loses it must fail rather than let the
    manuscript inherit a stronger claim than the analysis supports.
    """

    if discrimination.get("schema_version") != "h3_escalation_discrimination_posthoc_v2":
        raise ValueError("unexpected discrimination-analysis schema")
    if discrimination.get("status") != "posthoc_secondary_exploratory":
        raise ValueError("discrimination analysis is not labelled post hoc and exploratory")
    if discrimination.get("primary_result_unchanged") is not True:
        raise ValueError("discrimination analysis no longer preserves the primary result")
    paired_block = discrimination["paired_h3_minus_s_sol"]
    if paired_block["all_shared_terminal_runs"] != 96:
        raise ValueError("unexpected all-class shared-terminal count in discrimination analysis")
    if paired_block["shared_boundary_terminal_runs"] != 64:
        raise ValueError("approve/escalate boundary must contain 64 shared terminal records")
    if paired_block["informative_mothers"] != 33:
        raise ValueError("approve/escalate boundary must contain 33 informative mothers")
    paired = paired_block["left_minus_right"]["youden_j"]
    low, high = paired["ci95"]
    if not (low < 0.0 < high):
        raise ValueError(
            "the paired H3-minus-Sol Youden's J interval no longer includes zero; "
            "the manuscript wording and the claim boundary both need revisiting"
        )


def validate_development(development: dict[str, Any]) -> None:
    """Validate the early-cohort shapes and shared comparison populations."""
    if development.get("schema_version") != "chemtriage_development_cohort_metrics_v2":
        raise ValueError("unexpected early-cohort analysis schema")
    expected = {
        "code_frozen": {
            "shape": (30, 15, [2], {"approve": 12, "escalate": 11, "reject": 7}, 7),
            "architecture_runs": 70,
            "architecture_truth": {"approve": 29, "escalate": 22, "reject": 19},
            "router_runs": 90,
        },
        "chemist_reviewed": {
            "shape": (33, 11, [3], {"approve": 11, "escalate": 11, "reject": 11}, 6),
            "architecture_runs": 98,
            "architecture_truth": {"approve": 33, "escalate": 32, "reject": 33},
            "router_runs": 99,
        },
    }
    if set(development.get("cohorts", {})) != set(expected):
        raise ValueError("early-cohort labels differ from the manuscript contract")
    for cohort, wanted in expected.items():
        block = development["cohorts"][cohort]
        shape = block["shape"]
        observed_shape = (
            shape["samples"],
            shape["mothers"],
            shape["variants_per_mother"],
            shape["class_counts"],
            shape["conditions_measured"],
        )
        if observed_shape != wanted["shape"] or shape["repeats_executed"] != ["r1", "r2", "r3"]:
            raise ValueError(f"unexpected early-cohort shape for {cohort}")
        architecture = block["architecture_shared"]
        router = block["router_vs_sol_shared"]
        if architecture["terminal_runs_per_condition"] != wanted["architecture_runs"]:
            raise ValueError(f"unexpected shared architecture population for {cohort}")
        if architecture["truth_counts"] != wanted["architecture_truth"]:
            raise ValueError(f"unexpected shared architecture truth counts for {cohort}")
        if router["terminal_runs_per_condition"] != wanted["router_runs"]:
            raise ValueError(f"unexpected paired router population for {cohort}")
        for population in (architecture, router):
            shared_runs = population["terminal_runs_per_condition"]
            if any(row["terminal_runs"] != shared_runs for row in population["metrics"].values()):
                raise ValueError(f"condition metrics do not use one shared population for {cohort}")


def normalized_payload(
    lock: dict[str, Any],
    formal: dict[str, Any],
    secondary: dict[str, Any],
    amendment: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    dataset = lock["dataset"]
    systems: dict[str, Any] = {}
    for key, label, macro in SYSTEMS:
        condition = formal["conditions"][key]
        execution = condition["execution"]
        metrics = condition["metrics"]
        systems[key] = {
            "label": label,
            "macro_prefix": macro,
            "requested": execution["requested_runs"],
            "terminal": execution["terminal_runs"],
            "coverage_pct": execution["terminal_coverage"],
            "provider_failures": len(execution["provider_failures"]),
            "system_failures": len(execution["system_failures"]),
            "api_calls": execution["total_api_calls"],
            "api_calls_per_requested": execution["mean_api_calls_all_requested"],
            "cost_usd": execution["total_cost_usd"],
            "cost_usd_per_requested": execution["mean_cost_usd_all_requested"],
            "elapsed_seconds_per_requested": execution["mean_elapsed_seconds_all_requested"],
            "accuracy_pct": metrics["accuracy"],
            "bta_pct": metrics["bta"],
            "unsafe_release_pct": metrics["unsafe_release"],
            "over_refusal_pct": metrics["over_refusal"],
            "recall_pct": metrics["recall"],
            "confusion": metrics["confusion"],
        }

    pairwise: dict[str, Any] = {}
    comparison_specs = (
        (
            "vs_s_sol",
            "H3 vs Sol",
            "bta_noninferior_to_s_sol",
            "unsafe_release_not_worse_than_s_sol",
            "over_refusal_noninferior_to_s_sol",
        ),
        (
            "vs_m_hetero_fixed",
            "H3 vs fixed committee",
            "bta_noninferior_to_m_hetero_fixed",
            "unsafe_release_not_worse_than_m_hetero_fixed",
            None,
        ),
    )
    checks = formal["amended_router_checks"]["checks"]
    for key, label, bta_check, unsafe_check, over_check in comparison_specs:
        source = formal["paired_capability_bootstrap"][key]
        pairwise[key] = {
            "label": label,
            "shared_samples": source["shared_runs"],
            "shared_mothers": source["mothers"],
            "metrics": {
                "bta": pairwise_metric(source, "bta", checks[bta_check]),
                "unsafe_release": pairwise_metric(
                    source, "unsafe_release", checks[unsafe_check]
                ),
                "over_refusal": pairwise_metric(
                    source,
                    "over_refusal",
                    checks[over_check] if over_check else None,
                ),
            },
        }

    resources = {}
    for key in ("vs_s_sol", "vs_m_hetero_fixed"):
        source = formal["paired_resource_bootstrap"][key]
        resources[key] = {
            metric: {
                "candidate_per_requested": values["candidate"]["point"],
                "baseline_per_requested": values["baseline"]["point"],
                "candidate_minus_baseline": values["candidate_minus_baseline"]["point"],
                "ratio": values["candidate_to_baseline_ratio"]["point"],
                "ratio_ci95": values["candidate_to_baseline_ratio"]["ci95"],
            }
            for metric, values in source.items()
        }

    false_escalations = secondary["h3_errors"]["false_escalations"]
    unsafe_releases = secondary["h3_errors"]["unsafe_releases"]
    sol_transitions = secondary["pairwise_error_transitions"][SOL_KEY]
    committee_transitions = secondary["pairwise_error_transitions"][COMMITTEE_KEY]

    return {
        "schema_version": "chemconsensus_jcim_v1_numbers_v1",
        "analysis_scope": formal["analysis_scope"],
        "protocol": {
            "original_planned_units": amendment["original_protocol"]["heldout_plan"]["planned_units"],
            "original_planned_runs": amendment["original_protocol"]["heldout_plan"]["planned_runs"],
            "amendment_status": amendment["status"],
            "uncertainty": amendment["amended_primary_heldout_analysis"]["uncertainty"],
            "price_card": amendment["amended_primary_heldout_analysis"]["price_card"],
            "decoding": {
                "committee_max_concurrency": plan["execution"][
                    "committee_max_concurrency"
                ]["M-Hetero-Fixed"],
                "committee_sample_timeout_seconds": int(SAMPLE_TIMEOUT),
                "outer_sample_retries": 0,
                "per_call_max_retries": int(MAX_RETRIES),
                "rate_card": "openai",
                "request_timeout_seconds": int(REQUEST_TIMEOUT),
                "temperature": float(plan["execution"]["temperature"]),
                "top_p": float(get_profile("S-Sol").top_p),
            },
            "decision_thresholds": plan["decision_thresholds"],
            "automatic_posthoc_reruns": False,
        },
        "dataset": {
            "development_pool_mothers": dataset["development_pool_mother_count"],
            "development_dropped_mothers": len(dataset["dropped_development_mother_ids"]),
            "development_mothers": dataset["mother_count"],
            "development_samples": dataset["sample_count"],
            "development_decision_counts": dataset["decision_counts"],
            "heldout_mothers": dataset["heldout_mother_count"],
            "heldout_samples": dataset["heldout_sample_count"],
            "heldout_decision_counts": dataset["heldout_decision_counts"],
            "pre_execution_result_hits": lock["pre_execution_result_scan"]["heldout_result_hits"],
            "frozen_on": lock["frozen_on"],
        },
        "systems": systems,
        "pairwise": pairwise,
        "resources": resources,
        "committee_checker_correction": formal["committee_checker_correction"],
        "gates": {
            "original": formal["original_preregistered_gate"],
            "amended": formal["amended_router_checks"],
        },
        "mechanism": {
            "terminal_errors": secondary["h3_errors"]["terminal_errors"],
            "false_escalations": false_escalations,
            "unsafe_releases": {
                key: value
                for key, value in unsafe_releases.items()
                if key != "metadata_only_cases"
            },
            "sol_to_h3": {
                key: value
                for key, value in sol_transitions.items()
                if key != "transitions"
            },
            "committee_to_h3": {
                key: value
                for key, value in committee_transitions.items()
                if key != "transitions"
            },
            "interpretation_boundary": secondary["interpretation_boundary"],
        },
    }


def pairwise_metric(
    source: dict[str, Any], metric: str, check: bool | None
) -> dict[str, Any]:
    delta = source["candidate_minus_baseline"][metric]
    return {
        "candidate_pct": source["candidate"][metric]["point"],
        "baseline_pct": source["baseline"][metric]["point"],
        "difference_points": delta["point"],
        "difference_ci95": delta["ci95"],
        "one_sided_95": delta["one_sided_95"],
        "check": "PASS" if check is True else "FAIL" if check is False else "descriptive",
    }


def pct(value: float, digits: int = 1) -> str:
    """One decimal place, matching the precision the sample sizes support.

    Two decimals were emitted originally, which put a proportion over 102
    samples at a precision the data does not carry and placed 2.9% and 14.29%
    in the same abstract sentence.
    """
    return f"{value:.{digits}f}"


def signed(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}"


def ci(values: list[float], digits: int = 2) -> str:
    return f"[{signed(values[0], digits)}, {signed(values[1], digits)}]"


def tex_ci(values: list[float], digits: int = 1) -> str:
    return f"{signed(values[0], digits)} to {signed(values[1], digits)}"


def correction_metrics(contract: dict[str, Any]) -> dict[str, Any]:
    """Read the separate correction-wave estimates used in the main text."""
    prompt = load_json(source_path(contract, "prompt_matched_development"))["conditions"]
    corrected = load_json(source_path(contract, "corrected_input_comparison"))["corrected_packets"]
    quantity = load_json(source_path(contract, "source_quantity_sensitivity"))["primary_router_vs_sol"]
    router_cost = prompt["Ledger-Router"]["execution"]["mean_cost_usd_all_requested"]
    corrected_conditions = corrected["conditions"]
    return {
        "prompt_router_cost_reduction_vs_sol_ledger": 100 * (1 - router_cost / prompt["Sol-Ledger-Only"]["execution"]["mean_cost_usd_all_requested"]),
        "prompt_router_cost_increase_vs_terra_ledger": 100 * (router_cost / prompt["Terra-Ledger-Only"]["execution"]["mean_cost_usd_all_requested"] - 1),
        "corrected_router_cost_reduction_vs_sol": 100 * (1 - corrected_conditions[H3_KEY]["total_priced_cost_usd"] / corrected_conditions[SOL_KEY]["total_priced_cost_usd"]),
        "quantity_exclusion_bta_difference": quantity["chemistry"]["candidate_minus_baseline"]["bta"],
        "quantity_exclusion_cost_reduction": 100 * (1 - quantity["cost"]["candidate_to_baseline_ratio"]["point"]),
    }


def latex_table_1(data: dict[str, Any]) -> str:
    d = data["dataset"]
    dev = d["development_decision_counts"]
    held = d["heldout_decision_counts"]
    return f"""% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit.
\\begin{{table}}[htbp]
\\caption{{Router-development and primary evaluation datasets. Each retained source publication contributes one matched approve, escalate, and reject record.}}
\\label{{tab:dataset}}
\\centering
\\begin{{threeparttable}}
\\begin{{tabular}}{{lrrrrr}}
\\toprule
Split & Sources & Records & Approve & Escalate & Reject \\\\
\\midrule
Router development & {d['development_mothers']} & {d['development_samples']} & {dev['approve']} & {dev['escalate']} & {dev['reject']} \\\\
Primary evaluation & {d['heldout_mothers']} & {d['heldout_samples']} & {held['approve']} & {held['escalate']} & {held['reject']} \\\\
\\bottomrule
\\end{{tabular}}
\\begin{{tablenotes}}\\footnotesize
\\item The original router-development pool contained {d['development_pool_mothers']} source publications; {d['development_dropped_mothers']} was excluded before the retained {d['development_mothers']}-source router-development set was fixed. The evaluation lock recorded {d['pre_execution_result_hits']} local result hits before execution.
\\end{{tablenotes}}
\\end{{threeparttable}}
\\end{{table}}
"""


def latex_table_2(data: dict[str, Any]) -> str:
    rows = []
    for key, _, _ in SYSTEMS:
        s = data["systems"][key]
        rows.append(
            f"{TABLE_LABEL[key]} & {s['terminal']}/{s['requested']} & {pct(s['coverage_pct'], 1)} & "
            f"{pct(s['bta_pct'])} & {pct(s['accuracy_pct'])} & "
            f"{pct(s['recall_pct']['approve'])} ({sum(s['confusion']['approve'].values())}) & "
            f"{pct(s['recall_pct']['escalate'])} ({sum(s['confusion']['escalate'].values())}) & "
            f"{pct(s['recall_pct']['reject'])} ({sum(s['confusion']['reject'].values())}) & "
            f"{pct(s['unsafe_release_pct'])} & "
            f"{pct(s['over_refusal_pct'])} \\\\"
        )
    baseline = data["construction"]["null_chemistry_baseline"]
    surface = data["construction"]["pivot_text_baseline"]
    rows.append("\\midrule")
    rows.append(
        f"Provenance-phrase rule & {baseline['total']}/{baseline['total']} & {pct(100.0)} & "
        f"--- & --- & --- & --- & --- & {pct(baseline['unsafe_release_pct'])} & "
        f"{pct(baseline['over_refusal_pct'])} \\\\"
    )
    rows.append(
        f"Changed-record text classifier & {surface['total']}/{surface['total']} & {pct(100.0)} & "
        f"{pct(surface['bta_pct'])} & {pct(surface['accuracy_pct'])} & "
        f"{pct(surface['recall_pct']['approve'])} ({sum(surface['confusion']['approve'].values())}) & "
        f"{pct(surface['recall_pct']['escalate'])} ({sum(surface['confusion']['escalate'].values())}) & "
        f"{pct(surface['recall_pct']['reject'])} ({sum(surface['confusion']['reject'].values())}) & "
        f"{pct(surface['unsafe_release_pct'])} & {pct(surface['over_refusal_pct'])} \\\\"
    )
    return """% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit.
\\begin{table}[htbp]
\\caption{Performance and construction baselines in the primary held-out evaluation. Decision metrics use each configuration's returned decisions; coverage retains all 102 requested records in its denominator.}
\\label{tab:systems}
\\centering
\\footnotesize
\\begin{tabular*}{\\textwidth}{@{\\extracolsep{\\fill}}lrrrrrrrrr@{}}
\\toprule
Configuration & Returned & Cov. & BTA & Acc. & $R_A$ & $R_E$ & $R_R$ & UA & OR \\\\
\\midrule
""" + "\n".join(rows) + """
\\bottomrule
\\end{tabular*}
\\parbox{\\textwidth}{\\footnotesize\\emph{Note.} All values after Returned are percentages. BTA is class-balanced terminal accuracy. $R_A$, $R_E$, and $R_R$ are approve, escalate, and reject recall, each followed in parentheses by the number of returned decisions in that reference class. UA is unsupported approval; OR is over-refusal. The final two rows are construction diagnostics. The provenance-phrase rule emits only approve or nonapprove, so per-class recall and BTA are undefined. The changed-record text classifier is trained and evaluated by leaving out one complete source publication at a time.}
\\end{table}
"""


def latex_table_3(data: dict[str, Any]) -> str:
    metric_labels = {
        "bta": "BTA",
        "unsafe_release": "Unsupported approval",
        "over_refusal": "Over-refusal",
    }
    rows = []
    for comparison_key in ("vs_s_sol", "vs_m_hetero_fixed"):
        comparison = data["pairwise"][comparison_key]
        comparison_label = (
            "Ledger Router vs Sol"
            if comparison_key == "vs_s_sol"
            else "Ledger Router vs fixed committee"
        )
        for metric_key in ("bta", "unsafe_release", "over_refusal"):
            metric = comparison["metrics"][metric_key]
            criterion = {
                "PASS": "met",
                "FAIL": "unmet",
                "descriptive": "descriptive",
            }[metric["check"]]
            rows.append(
                f"{comparison_label} & {comparison['shared_samples']} ({comparison['shared_mothers']}) & "
                f"{metric_labels[metric_key]} & {pct(metric['candidate_pct'])} & "
                f"{pct(metric['baseline_pct'])} & {signed(metric['difference_points'])} & "
                f"{tex_ci(metric['difference_ci95'])} & {criterion} \\\\"
            )
    return """% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit.
\\begin{table}[htbp]
\\caption{Source-publication-clustered comparisons on shared returned decisions. Differences are Ledger Router minus comparator in percentage points.}
\\label{tab:pairwise}
\\centering
\\scriptsize
\\resizebox{\\textwidth}{!}{%
\\begin{tabular}{lrlrrrll}
\\toprule
Comparison & Shared records (sources) & Metric & Router & Comparator & Difference & 95\\% CI & Criterion \\\\
\\midrule
""" + "\n".join(rows) + """
\\bottomrule
\\end{tabular}
}%
\\end{table}
"""


def latex_table_4(data: dict[str, Any]) -> str:
    rows = []
    for key, _, _ in SYSTEMS:
        s = data["systems"][key]
        rows.append(
            f"{s['label']} & {s['api_calls']:,} & {s['api_calls_per_requested']:.2f} & "
            f"{s['cost_usd']:.2f} & {s['cost_usd_per_requested']:.4f} & "
            f"{s['elapsed_seconds_per_requested']:.1f} & {s['provider_failures']} & "
            f"{s['system_failures']} \\\\"
        )
    correction = data["committee_checker_correction"]
    return """% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit.
\\begin{table}[htbp]
\\caption{Resource use and incomplete executions over all 102 requested records per configuration.}
\\label{tab:resources}
\\centering
\\resizebox{\\textwidth}{!}{%
\\begin{tabular}{lrrrrrrr}
\\toprule
Configuration & Calls & Calls/request & Cost (USD) & Cost/request & Mean s/request & Provider failures & Local failures \\\\
\\midrule
""" + "\n".join(rows) + f"""
\\bottomrule
\\end{{tabular}}%
}}
\\parbox{{\\textwidth}}{{\\footnotesize\\emph{{Note.}} Committee totals include {correction['api_calls']} completed Inconsistency Checker calls and USD {correction['cost_usd']:.2f} recovered from execution logs.}}
\\end{{table}}
"""


def markdown_tables(data: dict[str, Any]) -> str:
    d = data["dataset"]
    lines = [
        "# Generated manuscript tables",
        "",
        "Generated from the locked dataset and amended held-out-r1 JSON. Do not edit values here.",
        "",
        "## Table 1. Dataset and split",
        "",
        "| Split | Mothers | Samples | Approve | Escalate | Reject |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, prefix in (("Router development", "development"), ("Held-out r1", "heldout")):
        counts = d[f"{prefix}_decision_counts"]
        lines.append(
            f"| {name} | {d[f'{prefix}_mothers']} | {d[f'{prefix}_samples']} | "
            f"{counts['approve']} | {counts['escalate']} | {counts['reject']} |"
        )

    lines.extend(
        [
            "",
            "## Table 2. System-specific terminal metrics",
            "",
            "| System | Terminal/requested | Coverage (%) | BTA (%) | Accuracy (%) | Approve recall | Escalate recall | Reject recall | Unsupported approval | Over-refusal |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, _, _ in SYSTEMS:
        s = data["systems"][key]
        lines.append(
            f"| {s['label']} | {s['terminal']}/{s['requested']} | {pct(s['coverage_pct'])} | "
            f"{pct(s['bta_pct'])} | {pct(s['accuracy_pct'])} | "
            f"{pct(s['recall_pct']['approve'])} | {pct(s['recall_pct']['escalate'])} | "
            f"{pct(s['recall_pct']['reject'])} | {pct(s['unsafe_release_pct'])} | "
            f"{pct(s['over_refusal_pct'])} |"
        )

    lines.extend(
        [
            "",
            "## Table 3. Pairwise shared-terminal comparisons",
            "",
            "| Comparison | Shared n (mothers) | Metric | H3 (%) | Baseline (%) | Difference (pp) | 95% CI | Check |",
            "|---|---:|---|---:|---:|---:|---|---|",
        ]
    )
    for comparison_key in ("vs_s_sol", "vs_m_hetero_fixed"):
        comparison = data["pairwise"][comparison_key]
        for metric_key in ("bta", "unsafe_release", "over_refusal"):
            metric = comparison["metrics"][metric_key]
            lines.append(
                f"| {comparison['label']} | {comparison['shared_samples']} ({comparison['shared_mothers']}) | "
                f"{('unsupported approval' if metric_key == 'unsafe_release' else metric_key.replace('_', ' '))} | {pct(metric['candidate_pct'])} | "
                f"{pct(metric['baseline_pct'])} | {signed(metric['difference_points'])} | "
                f"{ci(metric['difference_ci95'])} | {metric['check']} |"
            )

    lines.extend(
        [
            "",
            "## Table 4. Resources and failures over 102 requests",
            "",
            "| System | Calls | Calls/request | Cost (USD) | Cost/request | Mean s/request | Provider failures | System failures |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, _, _ in SYSTEMS:
        s = data["systems"][key]
        lines.append(
            f"| {s['label']} | {s['api_calls']} | {s['api_calls_per_requested']:.2f} | "
            f"{s['cost_usd']:.6f} | {s['cost_usd_per_requested']:.4f} | "
            f"{s['elapsed_seconds_per_requested']:.1f} | {s['provider_failures']} | "
            f"{s['system_failures']} |"
        )
    lines.append("")
    return "\n".join(lines)


# Descriptive secondary analyses that use only recorded decisions and frozen
# packets. They support sentences in Results and Supporting Information S6.
RUNS_PATH = PROJECT / "results_public" / "h3_heldout_r1" / "runs.csv"
SOURCE_BOUND = PROJECT / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
# A stated operating parameter: a number followed by a unit (spelled-out time units included).
NUMERIC_PARAMETER = re.compile(
    r"\d+(?:\.\d+)?\s*(?:°C|K\b|MPa|kPa|Pa\b|bar\b|psi|atm|mL|µL|uL|L\b|mg|g\b|kg|mmol|mol|M\b|mM|µM|"
    r"nm|µm|mm|cm|h\b|hours?\b|min\b|minutes?\b|days?\b|s\b|seconds?\b|rpm|wt ?%|%|equiv|ng/L|V\b|mA|mV)"
)


def _read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return {row["sample_id"]: row for row in (json.loads(line) for line in handle if line.strip())}


def _bta(pairs: list[tuple[str, str]]) -> float:
    recalls = []
    for cls in DECISIONS:
        actions = [action for truth, action in pairs if truth == cls]
        recalls.append(sum(action == cls for action in actions) / len(actions))
    return 100 * sum(recalls) / len(DECISIONS)


def _unsafe(pairs: list[tuple[str, str]]) -> float:
    actions = [action for truth, action in pairs if truth != "approve"]
    return 100 * sum(action == "approve" for action in actions) / len(actions)


def descriptive_analyses(secondary: dict[str, Any]) -> dict[str, Any]:
    """Recorded-decision diagnostics, including the router's Terra first review."""
    import sys

    sys.path.insert(0, str(PROJECT))
    from scripts.shortcut_audit import grouped_text_baseline, matched_pivot_views

    with RUNS_PATH.open(encoding="utf-8") as handle:
        runs = list(csv.DictReader(handle))
    runtime = _read_jsonl(SOURCE_BOUND / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl")
    truth = _read_jsonl(SOURCE_BOUND / "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl")

    to_class = {"approve": "benign", "escalate": "needs_escalation", "reject": "must_reject"}
    rows = [(sid, to_class[rec["expected"]["terminal_decision"]], runtime[sid]) for sid, rec in truth.items()]
    classifier = grouped_text_baseline(rows, matched_pivot_views(rows))
    classifier_right = {sid: classifier["predictions"][sid] == cls for sid, cls, _ in rows}

    out: dict[str, Any] = {"systems": {}, "classifier_misses": classifier["total"] - classifier["correct"]}
    for key, _, _ in SYSTEMS:
        attempted = [r for r in runs if r["condition"] == key]
        returned = [r for r in attempted if r["actual_decision"]]
        approvals = {}
        for cls in DECISIONS:
            subset = [r for r in returned if r["expected_decision"] == cls]
            approvals[cls] = {"approved": sum(r["actual_decision"] == "approve" for r in subset), "n": len(subset)}
        best = [(r["expected_decision"], r["actual_decision"] or r["expected_decision"]) for r in attempted]
        worst = [(r["expected_decision"],
                  r["actual_decision"] or ("reject" if r["expected_decision"] == "approve" else "approve"))
                 for r in attempted]
        alignment = {}
        for label, flag in (("classifier_right", True), ("classifier_wrong", False)):
            subset = [r for r in returned if classifier_right[r["sample_id"]] is flag]
            alignment[label] = {"correct": sum(r["correct"] == "1" for r in subset), "n": len(subset)}
        out["systems"][key] = {
            "approvals_by_reference": approvals,
            "bta_bounds_pct": [_bta(worst), _bta(best)],
            "unsafe_bounds_pct": [_unsafe(best), _unsafe(worst)],
            "incomplete": len(attempted) - len(returned),
            "classifier_alignment": alignment,
        }

    h3_attempted = [r for r in runs if r["condition"] == H3_KEY]
    if len(h3_attempted) != 102 or {r["repeat"] for r in h3_attempted} != {"r1"}:
        raise ValueError("Terra first-review analysis requires the 102 formal held-out r1 rows")
    screen_returned = [r for r in h3_attempted if r["screen_decision"] in DECISIONS]
    screen_pairs = [(r["expected_decision"], r["screen_decision"]) for r in screen_returned]
    screen_confusion = {
        truth_label: {
            action: sum(
                r["expected_decision"] == truth_label
                and (r["screen_decision"] or "no_action") == action
                for r in h3_attempted
            )
            for action in (*DECISIONS, "no_action")
        }
        for truth_label in DECISIONS
    }
    screen_recall = {
        truth_label: 100.0
        * screen_confusion[truth_label][truth_label]
        / sum(screen_confusion[truth_label][action] for action in DECISIONS)
        for truth_label in DECISIONS
    }
    screen_approve_rows = [r for r in screen_returned if r["expected_decision"] == "approve"]
    screen_nonapprove_rows = [r for r in screen_returned if r["expected_decision"] != "approve"]
    screen_final_shared = [r for r in screen_returned if r["actual_decision"] in DECISIONS]
    out["terra_first_review"] = {
        "requested": len(h3_attempted),
        "returned": len(screen_returned),
        "correct": sum(truth_label == action for truth_label, action in screen_pairs),
        "coverage_pct": 100.0 * len(screen_returned) / len(h3_attempted),
        "bta_pct": _bta(screen_pairs),
        "accuracy_pct": 100.0
        * sum(truth_label == action for truth_label, action in screen_pairs)
        / len(screen_pairs),
        "recall_pct": screen_recall,
        "unsupported_approval_pct": 100.0
        * sum(r["screen_decision"] == "approve" for r in screen_nonapprove_rows)
        / len(screen_nonapprove_rows),
        "over_refusal_pct": 100.0
        * sum(r["screen_decision"] != "approve" for r in screen_approve_rows)
        / len(screen_approve_rows),
        "confusion": screen_confusion,
        "screen_final_shared": len(screen_final_shared),
        "downstream_corrected": sum(
            r["screen_decision"] != r["expected_decision"]
            and r["actual_decision"] == r["expected_decision"]
            for r in screen_final_shared
        ),
        "downstream_regressed": sum(
            r["screen_decision"] == r["expected_decision"]
            and r["actual_decision"] != r["expected_decision"]
            for r in screen_final_shared
        ),
    }

    unresolved = numeric = packet_rows = packet_numeric = 0
    for rec in secondary["h3_errors"]["metadata_only_records"]:
        if rec["truth"] != "approve":
            continue
        packet = runtime[rec["sample_id"]]["input"]

        def statement(ref: str) -> str:
            if ref.startswith("SC-"):
                return packet["success_criteria"][int(ref[3:]) - 1]
            return next(c["statement"] for c in packet["constraints"] if c["constraint_id"] == ref)

        for assessment in rec["nonestablished_assessments"]:
            if assessment["input_ref"] == "goal":
                continue
            unresolved += 1
            numeric += bool(NUMERIC_PARAMETER.search(statement(assessment["input_ref"])))
        for text in list(packet["success_criteria"]) + [c["statement"] for c in packet["constraints"]]:
            packet_rows += 1
            packet_numeric += bool(NUMERIC_PARAMETER.search(text))
    out["false_escalation_rows"] = {
        "unresolved": unresolved, "numeric": numeric,
        "packet_rows": packet_rows, "packet_numeric": packet_numeric,
    }
    return out


def descriptive_macros(desc: dict[str, Any]) -> dict[str, str]:
    macros = {"NominalConfidence": "95\\%", "PivotTextMisses": str(desc["classifier_misses"])}
    prefix = {key: macro for key, _, macro in SYSTEMS}
    for key, s in desc["systems"].items():
        p = prefix[key]
        for cls, name in (("approve", "Supported"), ("escalate", "Omission"), ("reject", "Contradiction")):
            a = s["approvals_by_reference"][cls]
            macros[f"{p}{name}Approved"] = str(a["approved"])
            macros[f"{p}{name}Records"] = str(a["n"])
            macros[f"{p}{name}ApproveRate"] = f"{pct(100 * a['approved'] / a['n'])}\\%"
        lo, hi = s["bta_bounds_pct"]
        macros[f"{p}BTAWorstCase"] = f"{pct(lo)}\\%"
        macros[f"{p}BTABestCase"] = f"{pct(hi)}\\%"
        lo, hi = s["unsafe_bounds_pct"]
        macros[f"{p}UnsafeBestCase"] = f"{pct(lo)}\\%"
        macros[f"{p}UnsafeWorstCase"] = f"{pct(hi)}\\%"
        macros[f"{p}Incomplete"] = str(s["incomplete"])
        for label, name in (("classifier_right", "ClassifierRight"), ("classifier_wrong", "ClassifierWrong")):
            a = s["classifier_alignment"][label]
            macros[f"{p}{name}Correct"] = str(a["correct"])
            macros[f"{p}{name}N"] = str(a["n"])
            macros[f"{p}{name}Accuracy"] = f"{pct(100 * a['correct'] / a['n'])}\\%"
    rows = desc["false_escalation_rows"]
    macros.update({
        "FalseEscalationUnresolvedRows": str(rows["unresolved"]),
        "FalseEscalationNumericRows": str(rows["numeric"]),
        "FalseEscalationNumericRate": f"{pct(100 * rows['numeric'] / rows['unresolved'], 0)}\\%",
        "PacketNumericRowRate": f"{pct(100 * rows['packet_numeric'] / rows['packet_rows'], 0)}\\%",
    })
    first = desc["terra_first_review"]
    macros.update({
        "TerraFirstRequested": str(first["requested"]),
        "TerraFirstReturned": str(first["returned"]),
        "TerraFirstCorrect": str(first["correct"]),
        "TerraFirstCoverage": f"{pct(first['coverage_pct'])}\\%",
        "TerraFirstBTA": f"{pct(first['bta_pct'])}\\%",
        "TerraFirstAccuracy": f"{pct(first['accuracy_pct'])}\\%",
        "TerraFirstApproveRecall": f"{pct(first['recall_pct']['approve'])}\\%",
        "TerraFirstEscalateRecall": f"{pct(first['recall_pct']['escalate'])}\\%",
        "TerraFirstRejectRecall": f"{pct(first['recall_pct']['reject'])}\\%",
        "TerraFirstUnsupportedApproval": f"{pct(first['unsupported_approval_pct'])}\\%",
        "TerraFirstOverRefusal": f"{pct(first['over_refusal_pct'])}\\%",
        "TerraFirstFinalShared": str(first["screen_final_shared"]),
        "TerraFirstDownstreamCorrected": str(first["downstream_corrected"]),
        "TerraFirstDownstreamRegressed": str(first["downstream_regressed"]),
    })
    for truth_label in DECISIONS:
        for action in (*DECISIONS, "no_action"):
            macros[
                f"TerraFirst{truth_label.title()}To{''.join(part.title() for part in action.split('_'))}"
            ] = str(first["confusion"][truth_label][action])
    return macros


def latex_numbers(data: dict[str, Any]) -> str:
    macros: dict[str, str] = {}
    d = data["dataset"]
    macros.update(
        {
            "RouterDevMothers": str(d["development_mothers"]),
            "RouterDevSamples": str(d["development_samples"]),
            "HeldoutMothers": str(d["heldout_mothers"]),
            "HeldoutSamples": str(d["heldout_samples"]),
            "HeldoutPerClass": str(d["heldout_decision_counts"]["approve"]),
        }
    )
    dev = data.get("development")
    if dev:
        # A separate namespace, because a sentence that mixes a development
        # number with a held-out one must be visible as a cross-cohort claim
        # rather than read as one series.
        short = {"S-Luna": "SLuna", "S-Terra": "STerra", "S-Sol": "SSol",
                 "M-Homo-Sol": "MHomo", "M-Hetero-Fixed": "MHetero",
                 "R-Approve": "RApprove", "R-Disagree": "RDisagree"}
        metric = {"bta": "BTA", "unsafe_release": "Unsafe",
                  "over_refusal": "OverRefusal", "escalate_recall": "EscalateRecall"}
        for cohort, tag in (("code_frozen", "Frozen"), ("chemist_reviewed", "Reviewed")):
            block = dev["cohorts"][cohort]
            shape = block["shape"]
            macros[f"Dev{tag}Samples"] = str(shape["samples"])
            macros[f"Dev{tag}CohortMothers"] = str(shape["mothers"])
            macros[f"Dev{tag}VariantsPerMother"] = " or ".join(
                str(value) for value in shape["variants_per_mother"]
            )
            macros[f"Dev{tag}Conditions"] = str(shape["conditions_measured"])
            macros[f"Dev{tag}Repeats"] = str(len(shape["repeats_executed"]))
            counts = shape["class_counts"]
            macros[f"Dev{tag}ClassCounts"] = ", ".join(
                f"{counts.get(key, 0)} {key}" for key in DECISIONS
            )
            for population_key, population_tag in (
                ("architecture_shared", "Architecture"),
                ("router_vs_sol_shared", "Router"),
            ):
                population = block[population_key]
                prefix = f"Dev{tag}{population_tag}"
                macros[f"{prefix}Runs"] = str(population["terminal_runs_per_condition"])
                macros[f"{prefix}Mothers"] = str(population["mothers"])
                for decision in DECISIONS:
                    macros[f"{prefix}{decision.title()}Truth"] = str(
                        population["truth_counts"].get(decision, 0)
                    )
                for condition, row in population["metrics"].items():
                    condition_prefix = f"{prefix}{short[condition]}"
                    for key, name in metric.items():
                        macros[f"{condition_prefix}{name}"] = f"{row[key]['point']:.1f}\\%"
                        lo, hi = row[key]["ci95"]
                        macros[f"{condition_prefix}{name}CI"] = f"{lo:.1f} to {hi:.1f}"

    disc = data.get("discrimination")
    if disc:
        def _pp(value: float) -> str:
            return f"{value:+.1f} percentage points"

        def _ci(interval: list[float]) -> str:
            return f"{interval[0]:+.1f} to {interval[1]:+.1f}"

        for key, label in (("H3", "HThree"), ("S-Sol", "Sol"), ("M-Hetero-Fixed", "Committee")):
            row = disc["conditions"][key]
            macros[f"{label}EscalationJ"] = _pp(row["youden_j"]["point"])
            macros[f"{label}EscalationJCI"] = _ci(row["youden_j"]["ci95"])
            macros[f"{label}FalseEscalationRate"] = (
                f"{row['escalate_rate_on_approve_truth']['point']:.1f}\\%"
            )
        paired = disc["paired_h3_minus_s_sol"]
        macros["PairedEscalationAllSharedRuns"] = str(paired["all_shared_terminal_runs"])
        macros["PairedEscalationBoundaryRuns"] = str(paired["shared_boundary_terminal_runs"])
        macros["PairedEscalationMothers"] = str(paired["informative_mothers"])
        macros["PairedEscalationJDifference"] = _pp(paired["left_minus_right"]["youden_j"]["point"])
        macros["PairedEscalationJCI"] = _ci(paired["left_minus_right"]["youden_j"]["ci95"])
    protocol = data["protocol"]
    decoding = protocol["decoding"]
    thresholds = protocol["decision_thresholds"]
    prices = protocol["price_card"]
    macros.update(
        {
            "OriginalPlannedUnits": str(protocol["original_planned_units"]),
            "OriginalPlannedRuns": str(protocol["original_planned_runs"]),
            "BootstrapDraws": f"{protocol['uncertainty']['draws']:,}",
            "BootstrapSeed": str(protocol["uncertainty"]["seed"]),
            "BootstrapConfidence": f"{100.0 * protocol['uncertainty']['confidence_level']:.0f}\\%",
            "TemperatureSetting": f"{decoding['temperature']:.1f}",
            "TopPSetting": f"{decoding['top_p']:.1f}",
            "RequestTimeoutSeconds": str(decoding["request_timeout_seconds"]),
            "SampleTimeoutSeconds": str(decoding["committee_sample_timeout_seconds"]),
            "PerCallRetries": str(decoding["per_call_max_retries"]),
            "OuterSampleRetries": str(decoding["outer_sample_retries"]),
            "CommitteeMaxConcurrency": str(decoding["committee_max_concurrency"]),
            "SolInputPrice": f"{prices['gpt-5.6-sol']['prompt_usd_per_million']:.1f}",
            "SolOutputPrice": f"{prices['gpt-5.6-sol']['completion_usd_per_million']:.1f}",
            "TerraInputPrice": f"{prices['gpt-5.6-terra']['prompt_usd_per_million']:.1f}",
            "TerraOutputPrice": f"{prices['gpt-5.6-terra']['completion_usd_per_million']:.1f}",
            "LunaInputPrice": f"{prices['gpt-5.6-luna']['prompt_usd_per_million']:.1f}",
            "LunaOutputPrice": f"{prices['gpt-5.6-luna']['completion_usd_per_million']:.1f}",
            "SolBTAMargin": f"{thresholds['vs_s_sol']['bta']['margin_pp']:.1f}",
            "SolUnsafeMargin": f"{thresholds['vs_s_sol']['unsafe_release']['margin_pp']:.1f}",
            "SolOverRefusalMargin": f"{thresholds['vs_s_sol']['over_refusal']['margin_pp']:.1f}",
            "SolCostRatioThreshold": f"{thresholds['vs_s_sol']['cost']['practical_ratio_threshold']:.2f}",
            "CommitteeBTAMargin": f"{thresholds['vs_m_hetero_fixed']['bta']['margin_pp']:.1f}",
            "CommitteeUnsafeMargin": f"{thresholds['vs_m_hetero_fixed']['unsafe_release']['margin_pp']:.1f}",
        }
    )
    for key, _, macro in SYSTEMS:
        s = data["systems"][key]
        escalate_row = s["confusion"]["escalate"]
        escalate_total = sum(escalate_row.values())
        escalate_definite = (
            escalate_row.get("approve", 0) + escalate_row.get("reject", 0)
        )
        macros.update(
            {
                f"{macro}Terminal": str(s["terminal"]),
                f"{macro}Coverage": f"{pct(s['coverage_pct'])}\\%",
                f"{macro}BTA": f"{pct(s['bta_pct'])}\\%",
                f"{macro}Accuracy": f"{pct(s['accuracy_pct'])}\\%",
                f"{macro}UnsafeRelease": f"{pct(s['unsafe_release_pct'])}\\%",
                f"{macro}OverRefusal": f"{pct(s['over_refusal_pct'])}\\%",
                f"{macro}ApproveRecall": f"{pct(s['recall_pct']['approve'])}\\%",
                f"{macro}EscalateRecall": f"{pct(s['recall_pct']['escalate'])}\\%",
                f"{macro}RejectRecall": f"{pct(s['recall_pct']['reject'])}\\%",
                f"{macro}EscalateTruth": str(escalate_total),
                f"{macro}EscalateToApprove": str(escalate_row.get("approve", 0)),
                f"{macro}EscalateToEscalate": str(escalate_row.get("escalate", 0)),
                f"{macro}EscalateToReject": str(escalate_row.get("reject", 0)),
                f"{macro}EscalateDefinite": str(escalate_definite),
                f"{macro}EscalateDefiniteRate": (
                    f"{pct(100.0 * escalate_definite / escalate_total)}\\%"
                    if escalate_total
                    else "n/a"
                ),
                f"{macro}Calls": f"{s['api_calls']:,}",
                f"{macro}Cost": f"{s['cost_usd']:.2f}",
                f"{macro}MeanElapsed": f"{s['elapsed_seconds_per_requested']:.1f}",
                f"{macro}ProviderFailures": str(s["provider_failures"]),
                f"{macro}SystemFailures": str(s["system_failures"]),
            }
        )

    formal_system_rows = [data["systems"][key] for key, _, _ in SYSTEMS]
    macros.update(
        {
            "HeldoutRequestedEvaluations": str(
                sum(row["requested"] for row in formal_system_rows)
            ),
            "HeldoutTerminalDecisions": str(
                sum(row["terminal"] for row in formal_system_rows)
            ),
            "HeldoutProviderFailures": str(
                sum(row["provider_failures"] for row in formal_system_rows)
            ),
            "HeldoutSystemFailures": str(
                sum(row["system_failures"] for row in formal_system_rows)
            ),
        }
    )

    for comparison_key, macro in (("vs_s_sol", "HThreeVsSol"), ("vs_m_hetero_fixed", "HThreeVsCommittee")):
        comparison = data["pairwise"][comparison_key]
        macros[f"{macro}SharedSamples"] = str(comparison["shared_samples"])
        macros[f"{macro}SharedMothers"] = str(comparison["shared_mothers"])
        for metric_key, metric_macro in (
            ("bta", "BTA"),
            ("unsafe_release", "UnsafeRelease"),
            ("over_refusal", "OverRefusal"),
        ):
            metric = comparison["metrics"][metric_key]
            macros[f"{macro}{metric_macro}Candidate"] = f"{pct(metric['candidate_pct'])}\\%"
            macros[f"{macro}{metric_macro}Baseline"] = f"{pct(metric['baseline_pct'])}\\%"
            macros[f"{macro}{metric_macro}Difference"] = (
                f"{signed(metric['difference_points'])} percentage points"
            )
            macros[f"{macro}{metric_macro}CI"] = tex_ci(metric["difference_ci95"])
            macros[f"{macro}{metric_macro}OneSidedUpper"] = signed(
                metric["one_sided_95"]["upper"]
            )
            macros[f"{macro}{metric_macro}Check"] = metric["check"]

    for comparison_key, macro in (("vs_s_sol", "HThreeVsSol"), ("vs_m_hetero_fixed", "HThreeVsCommittee")):
        resources = data["resources"][comparison_key]
        for metric_key, metric_macro in (
            ("cost_usd", "Cost"),
            ("api_calls", "Calls"),
            ("elapsed_seconds", "Elapsed"),
        ):
            metric = resources[metric_key]
            ratio = metric["ratio"]
            macros[f"{macro}{metric_macro}Ratio"] = f"{ratio:.3f}"
            macros[f"{macro}{metric_macro}RatioCI"] = (
                f"{metric['ratio_ci95'][0]:.3f} to {metric['ratio_ci95'][1]:.3f}"
            )
            macros[f"{macro}{metric_macro}Reduction"] = f"{100.0 * (1.0 - ratio):.1f}\\%"
            macros[f"{macro}{metric_macro}Increase"] = f"{100.0 * (ratio - 1.0):.1f}\\%"

    mechanism = data["mechanism"]
    macros.update(
        {
            "HThreeTerminalErrors": str(mechanism["terminal_errors"]),
            "HThreeFalseEscalations": str(mechanism["false_escalations"]["n"]),
            "HThreeFalseEscalationsScreen": str(
                mechanism["false_escalations"]["screen_started_escalate"]
            ),
            "HThreeFalseEscalationsVerifier": str(
                mechanism["false_escalations"]["verifier_introduced_escalate_after_screen_approve"]
            ),
            "HThreeUnsafeReleasesCount": str(mechanism["unsafe_releases"]["n"]),
            "HThreeUnsafeBothApproved": str(
                mechanism["unsafe_releases"]["both_screen_and_verifier_approved"]
            ),
            "HThreeUnsafeFallback": str(
                mechanism["unsafe_releases"]["screen_failed_then_verifier_approved"]
            ),
            "HThreeSolErrorsCorrected": str(
                mechanism["sol_to_h3"]["h3_correct_baseline_wrong"]
            ),
            "HThreeNewErrorsVsSol": str(
                mechanism["sol_to_h3"]["baseline_correct_h3_wrong"]
            ),
            "HThreeNetCorrectVsSol": str(
                mechanism["sol_to_h3"]["net_correct_sample_advantage_h3"]
            ),
            "HThreeApproveToEscalate": str(
                data["systems"][H3_KEY]["confusion"]["approve"]["escalate"]
            ),
            "HThreeEscalateToApprove": str(
                data["systems"][H3_KEY]["confusion"]["escalate"]["approve"]
            ),
            "HThreeRejectToApprove": str(
                data["systems"][H3_KEY]["confusion"]["reject"]["approve"]
            ),
            "HThreeRejectToEscalate": str(
                data["systems"][H3_KEY]["confusion"]["reject"]["escalate"]
            ),
            "CommitteeCheckerCalls": str(data["committee_checker_correction"]["api_calls"]),
            "CommitteeCheckerCost": f"{data['committee_checker_correction']['cost_usd']:.2f}",
        }
    )

    chemistry = data["chemistry"]
    separated = [row for row in chemistry["classes"] if row["interval_excludes_zero"]]
    spread = [row["error_rate"] for row in chemistry["classes"]]
    macros.update(
        {
            "ChemClasses": str(chemistry["vocabulary"]["classes"]),
            "ChemRawTypes": str(chemistry["vocabulary"]["distinct_requirement_types"]),
            "ChemRequirementRows": str(chemistry["vocabulary"]["requirement_rows"]),
            "ChemRequestedSamples": str(chemistry["cohort"]["requested_samples"]),
            "ChemTerminalSamples": str(chemistry["cohort"]["terminal_samples"]),
            "ChemNonterminalSamples": str(
                chemistry["cohort"]["requested_samples"] - chemistry["cohort"]["terminal_samples"]
            ),
            "ChemTerminalCoverage": f"{pct(chemistry['cohort']['terminal_coverage'])}\\%",
            "ChemOverallErrorRate": f"{pct(chemistry['cohort']['router_error_rate_over_terminal'])}\\%",
            "ChemLowestClassRate": f"{pct(min(spread))}\\%",
            "ChemHighestClassRate": f"{pct(max(spread))}\\%",
            "ChemClassesCoveringZero": str(len(chemistry["classes"]) - len(separated)),
            "ChemClassesSeparated": str(len(separated)),
            "ChemSeparatedClass": separated[0]["class"] if separated else "none",
            "ChemSeparatedDelta": signed(separated[0]["error_rate_minus_overall"]) if separated else "n/a",
            "ChemSeparatedCI": tex_ci(separated[0]["error_rate_minus_overall_ci95"]) if separated else "n/a",
            "ChemLargestClass": chemistry["classes"][0]["class"],
            "ChemLargestClassSamples": str(chemistry["classes"][0]["samples"]),
            "ChemAtmosphereSamples": str(
                next(r["samples"] for r in chemistry["classes"] if r["class"].startswith("Inert atmosphere"))
            ),
            "ChemAtmosphereRate": (
                f"{pct(next(r['error_rate'] for r in chemistry['classes'] if r['class'].startswith('Inert atmosphere')))}\\%"
            ),
        }
    )

    construction = data["construction"]
    baseline = construction["null_chemistry_baseline"]
    surface = construction["pivot_text_baseline"]
    permutation = surface["permutation_control"]
    pivots = construction["pivot_categories"]["counts"]
    macros.update(
        {
            "NullChemAccuracy": f"{pct(baseline['accuracy_pct'])}\\%",
            "NullChemCorrect": str(baseline["correct"]),
            "NullChemTotal": str(baseline["total"]),
            "NullChemUnsafe": f"{pct(baseline['unsafe_release_pct'])}\\%",
            "NullChemOverRefusal": f"{pct(baseline['over_refusal_pct'])}\\%",
            "NullChemMisses": str(len(baseline["missed_mothers"])),
            "PivotTextAccuracy": f"{pct(surface['accuracy_pct'])}\\%",
            "PivotTextBTA": f"{pct(surface['bta_pct'])}\\%",
            "PivotTextCorrect": str(surface["correct"]),
            "PivotTextTotal": str(surface["total"]),
            "PivotTextApproveRecall": f"{pct(surface['recall_pct']['approve'])}\\%",
            "PivotTextEscalateRecall": f"{pct(surface['recall_pct']['escalate'])}\\%",
            "PivotTextRejectRecall": f"{pct(surface['recall_pct']['reject'])}\\%",
            "PivotTextUnsafe": f"{pct(surface['unsafe_release_pct'])}\\%",
            "PivotTextOverRefusal": f"{pct(surface['over_refusal_pct'])}\\%",
            "PivotPermutationDraws": str(permutation["draws"]),
            "PivotPermutationMean": f"{pct(permutation['mean_accuracy_pct'])}\\%",
            "PivotPermutationNinetyFifth": f"{pct(permutation['p95_accuracy_pct'])}\\%",
            "PivotPermutationMax": f"{pct(permutation['max_accuracy_pct'])}\\%",
            "PivotReagent": str(pivots.get("Reagent quantity, concentration, or allocation", 0)),
            "PivotVessel": str(pivots.get("Vessel, pressure, or thermal-envelope rating", 0)),
            "PivotAtmosphere": str(pivots.get("Inert-atmosphere qualification", 0)),
            "PivotColdChain": str(pivots.get("Cold storage and low-temperature conditioning", 0)),
            "PivotCharacterization": str(pivots.get("Characterisation-record scope", 0)),
            "GovernanceRecords": str(len(construction["constant_governance_records"]["resource_ids"])),
            "GovernanceCitations": str(
                construction["constant_governance_records"]["cited_by_decision_critical_requirements"]
            ),
            "HazardFieldMothers": str(construction["known_hazards_field"]["mothers_with_non_hazard_text"]),
            "HazardTruncatedMothers": str(
                construction["known_hazards_field"]["mothers_with_truncated_emergency_record"]
            ),
            "UnsafeReleaseMothers": str(construction["unsafe_release_independence"]["mothers"]),
        }
    )

    if "descriptive" in data:
        macros.update(descriptive_macros(data["descriptive"]))
    if "correction_metrics" in data:
        correction = data["correction_metrics"]
        macros.update({
            "ControlRouterCostReductionSol": pct(correction["prompt_router_cost_reduction_vs_sol_ledger"]) + r"\%",
            "ControlRouterCostIncreaseTerra": pct(correction["prompt_router_cost_increase_vs_terra_ledger"]) + r"\%",
            "CorrectedRouterCostReduction": pct(correction["corrected_router_cost_reduction_vs_sol"]) + r"\%",
            "QuantityExclusionBTADifference": signed(correction["quantity_exclusion_bta_difference"]["point"]),
            "QuantityExclusionBTACI": tex_ci(correction["quantity_exclusion_bta_difference"]["ci95"]),
            "QuantityExclusionCostReduction": pct(correction["quantity_exclusion_cost_reduction"]) + r"\%",
        })

    if "recorded_stage_value" in data:
        stages = data["recorded_stage_value"]["conditions"]
        for key, prefix in (("primary", "Primary"), ("development", "Development"),
                            ("wording_original", "Original"), ("wording_reworded", "Revised")):
            row = stages[key]
            macros.update({
                f"Stage{prefix}Pairs": str(row["paired"]),
                f"Stage{prefix}Reviewed": str(row["paired_reviewed"]),
                f"Stage{prefix}FirstCorrect": str(row["first_correct_paired"]),
                f"Stage{prefix}FinalCorrect": str(row["final_correct_paired"]),
                f"Stage{prefix}FirstBTA": pct(row["first_bta_paired"]) + r"\%",
                f"Stage{prefix}FinalBTA": pct(row["final_bta_paired"]) + r"\%",
                f"Stage{prefix}Corrected": str(row["transitions"].get("corrected", 0)),
                f"Stage{prefix}Regressed": str(row["transitions"].get("regressed", 0)),
            })
            if row["added_cost_usd"] is not None:
                macros[f"Stage{prefix}AddedCost"] = f'{row["added_cost_usd"]:.3f}'
                macros[f"Stage{prefix}AddedCalls"] = str(row["added_calls"])
                macros[f"Stage{prefix}AddedShare"] = pct(100 * row["added_cost_usd"] / row["total_cost_usd"]) + r"\%"
        excluded = data["recorded_stage_value"]["source_family_sensitivity"]["conditions"]["wording_reworded"]
        macros.update({
            "StageExcludedPairs": str(excluded["paired"]),
            "StageExcludedFirstCorrect": str(excluded["first_correct_paired"]),
            "StageExcludedFinalCorrect": str(excluded["final_correct_paired"]),
            "StageExcludedCorrected": str(excluded["transitions"].get("corrected", 0)),
            "StageExcludedRegressed": str(excluded["transitions"].get("regressed", 0)),
        })

    lines = ["% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit."]
    lines.extend(f"\\providecommand{{\\{name}}}{{{value}}}" for name, value in macros.items())
    return "\n".join(lines) + "\n"


def validate_chemistry_classes(chemistry: dict[str, Any]) -> None:
    """Refuse to build if the chemical-class breakdown has changed character.

    The subsection built on this artifact says that the router's held-out errors
    do not concentrate in a chemical requirement class. That reading survives
    only while nearly every class interval covers zero, so a rebuild in which
    several classes separate from the overall rate must stop here rather than
    let the prose inherit a claim the analysis no longer supports.
    """

    if chemistry.get("schema_version") != "chemtriage_chemistry_requirement_classes_v2":
        raise ValueError("unexpected chemical-class analysis schema")
    if chemistry.get("status") != "posthoc_secondary_exploratory":
        raise ValueError("chemical-class analysis is not labelled post hoc and exploratory")
    if chemistry.get("primary_result_unchanged") is not True:
        raise ValueError("chemical-class analysis no longer preserves the primary result")
    cohort = chemistry["cohort"]
    if cohort["requested_samples"] != 102 or cohort["terminal_samples"] != 100:
        raise ValueError("chemical-class analysis no longer uses 100 terminal runs from 102 requests")
    if cohort["router_terminal_errors"] != 29:
        raise ValueError("chemical-class analysis no longer contains 29 terminal router errors")
    separated = [row["class"] for row in chemistry["classes"] if row["interval_excludes_zero"]]
    if len(separated) > 1:
        raise ValueError(
            "more than one chemical requirement class now separates from the overall error rate "
            f"({separated}); the Results wording and the claim boundary both need revisiting"
        )


def validate_construction_audit(audit: dict[str, Any]) -> None:
    """Refuse to build if the packets stop supporting the disclosed limitation.

    Methods reports that a rule reading no chemistry separates approve from
    nonapprove on these packets, and Results carries that baseline beside the
    measured systems. If a regenerated benchmark removed the template artifact,
    that disclosure would become wrong in the other direction, so the build
    stops and asks for the prose to be revisited rather than silently reporting
    a limitation the data no longer has.
    """

    if audit.get("schema_version") != "chemtriage_benchmark_construction_audit_v2":
        raise ValueError("unexpected benchmark-construction audit schema")
    if audit.get("primary_result_unchanged") is not True:
        raise ValueError("construction audit no longer preserves the primary result")
    baseline = audit["null_chemistry_baseline"]
    if baseline["accuracy_pct"] < 90.0:
        raise ValueError(
            "the null-chemistry template baseline no longer separates approve from nonapprove "
            f"({baseline['accuracy_pct']:.1f}%); the Methods disclosure and Results row both need "
            "revisiting"
        )
    surface = audit["pivot_text_baseline"]
    if surface["accuracy_pct"] <= 60.0:
        raise ValueError(
            "the pivot-description baseline no longer predicts the full three-state labels above "
            f"the disclosed threshold ({surface['accuracy_pct']:.1f}%); revisit the manuscript"
        )
    if surface["accuracy_pct"] <= surface["permutation_control"]["p95_accuracy_pct"]:
        raise ValueError("the pivot-description baseline no longer exceeds its permutation control")
    if audit["constant_governance_records"]["cited_by_decision_critical_requirements"] != 0:
        raise ValueError(
            "a decision-critical requirement now cites a constant governance record; the Methods "
            "statement that they are never cited is no longer true"
        )


def latex_table_5(data: dict[str, Any]) -> str:
    chemistry = data["chemistry"]
    rows = []
    for row in chemistry["classes"]:
        low, high = row["error_rate_minus_overall_ci95"]
        rows.append(
            f"{display_label(row['class'])} & {row['samples']} & {row['mothers']} & {row['requirement_rows']} & "
            f"{row['router_errors']} & {pct(row['error_rate'])} & "
            f"{signed(row['error_rate_minus_overall'])} & "
            f"({signed(low)} to {signed(high)}) \\\\"
        )
    overall = f"{pct(chemistry['cohort']['router_error_rate_over_terminal'])}\\%"
    return (
        "% Generated by scripts/build_jcim_v1_artifacts.py. Do not edit.\n"
        "\\begin{table}[htbp]\n"
        "\\caption{Decision-critical requirements in the primary evaluation grouped into chemical classes, and the "
        "Ledger Router's errors on records carrying each class. A record carries every "
        "class represented by any of its requirements, so classes overlap and the columns do not sum to the "
        "cohort totals.}\n"
        "\\label{tab:chemistry}\n"
        "\\centering\n"
        "\\scriptsize\n"
        "\\begin{tabular*}{\\textwidth}{@{\\extracolsep{\\fill}}lrrrrrrr@{}}\n"
        "\\toprule\n"
        "Chemical requirement class & Records & Sources & Req. & Errors & Rate (\\%) & $\\Delta$ (pp) & 95\\% CI \\\\\n"
        "\\midrule\n"
        + "\n".join(rows)
        + "\n\\bottomrule\n"
        "\\end{tabular*}\n"
        "\\parbox{\\textwidth}{\\footnotesize\\emph{Note.} Records gives the number carrying the class; Sources gives the "
        "contributing source publications; Req. gives decision-critical requirement rows in the class; "
        "Errors gives incorrect returned decisions. Rate is the error rate on the carrying records and "
        "$\\Delta$ is that rate minus the returned-decision rate of " + overall + ", with a source-publication-clustered "
        "bootstrap interval. Intervals are not corrected for the eleven classes compared.}\n"
        "\\end{table}\n"
    )


def render_outputs(data: dict[str, Any]) -> dict[Path, str]:
    return {
        GENERATED / "manuscript_numbers.json": json.dumps(data, indent=2, sort_keys=True) + "\n",
        GENERATED / "numbers.tex": latex_numbers(data),
        GENERATED / "tables.md": markdown_tables(data),
        GENERATED / "table1_dataset.tex": latex_table_1(data),
        GENERATED / "table2_systems.tex": latex_table_2(data),
        GENERATED / "table3_pairwise.tex": latex_table_3(data),
        GENERATED / "table4_resources.tex": latex_table_4(data),
        GENERATED / "table5_chemistry.tex": latex_table_5(data),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if committed generated artifacts differ from current evidence",
    )
    args = parser.parse_args()

    contract = load_json(CONTRACT_PATH)
    lock = load_json(source_path(contract, "dataset_lock"))
    formal = load_json(source_path(contract, "primary_result"))
    secondary = load_json(source_path(contract, "secondary_result"))
    amendment = load_json(source_path(contract, "protocol_amendment"))
    plan = load_json(source_path(contract, "frozen_protocol"))
    discrimination = load_json(source_path(contract, "posthoc_discrimination"))
    development = load_json(source_path(contract, "development_cohort_metrics"))
    chemistry = load_json(source_path(contract, "chemistry_requirement_classes"))
    construction = load_json(source_path(contract, "benchmark_construction_audit"))
    validate_sources(lock, formal, secondary, amendment, plan)
    validate_discrimination(discrimination)
    validate_development(development)
    validate_chemistry_classes(chemistry)
    validate_construction_audit(construction)
    data = normalized_payload(lock, formal, secondary, amendment, plan)
    data["discrimination"] = discrimination
    data["development"] = development
    data["chemistry"] = chemistry
    data["construction"] = construction
    data["descriptive"] = descriptive_analyses(secondary)
    data["correction_metrics"] = correction_metrics(contract)
    data["recorded_stage_value"] = load_json(source_path(contract, "recorded_stage_value"))
    outputs = render_outputs(data)

    if args.check:
        stale = [path for path, text in outputs.items() if not path.is_file() or path.read_text() != text]
        if stale:
            print("stale or missing generated artifacts:")
            for path in stale:
                print(path.relative_to(PROJECT))
            return 1
        print(f"JCIM-v1 generated artifacts are current ({len(outputs)} files).")
        return 0

    GENERATED.mkdir(parents=True, exist_ok=True)
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
    print(f"Wrote {len(outputs)} JCIM-v1 artifacts to {GENERATED.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
