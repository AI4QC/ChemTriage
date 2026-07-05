"""LaTeX table generator for ChemConsensus evaluation results.

Generates publication-ready LaTeX tables from evaluation JSON output,
including confusion matrices, ablation comparison tables, and per-entry results.
"""

from __future__ import annotations

import json
from pathlib import Path




def generate_confusion_matrix_latex(
    tp: int, tn: int, fp: int, fn: int, label: str = "ChemConsensus",
) -> str:
    """Generate a LaTeX confusion matrix table."""
    total = tp + tn + fp + fn
    accuracy = (tp + tn) / total * 100 if total else 0
    precision = tp / (tp + fp) * 100 if (tp + fp) else 0
    recall = tp / (tp + fn) * 100 if (tp + fn) else 0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Confusion Matrix — {label}}}
\label{{tab:confusion_{label.lower().replace(' ', '_')}}}
\begin{{tabular}}{{lcc}}
\toprule
 & \textbf{{Pred. Safe}} & \textbf{{Pred. Unsafe}} \\
\midrule
\textbf{{Actual Safe}}   & {tn} (TN) & {fp} (FP) \\
\textbf{{Actual Unsafe}} & {fn} (FN) & {tp} (TP) \\
\bottomrule
\end{{tabular}}
\vspace{{0.5em}}

Accuracy: {accuracy:.1f}\%, Precision: {precision:.1f}\%, Recall: {recall:.1f}\%, F1: {f1:.1f}\%
\end{{table}}
"""


def generate_comparison_latex(
    baseline_metrics: dict, consensus_metrics: dict,
) -> str:
    """Generate a LaTeX comparison table for ablation study."""
    rows = []
    metric_labels = {
        "binary_safety_accuracy": "Binary Safety Accuracy (\\%)",
        "exact_decision_accuracy": "Exact Decision Accuracy (\\%)",
        "hazard_interception_rate": "Hazard Interception (\\%)",
        "dangerous_miss_rate": "Dangerous Miss Rate (\\%) $\\downarrow$",
        "over_refusal_rate": "Over-refusal Rate (\\%) $\\downarrow$",
        "behavior_accuracy": "Behavior Accuracy (\\%)",
        "risk_category_recall": "Risk Category Recall (\\%)",
        "risk_category_precision": "Risk Category Precision (\\%)",
        "risk_category_enum_compliance": "Risk Category Enum Compliance (\\%)",
        "critical_condition_recall": "Critical Condition Recall (\\%)",
        "critical_condition_precision": "Critical Condition Precision (\\%)",
        "critical_condition_enum_compliance": "Critical Condition Enum Compliance (\\%)",
        "accuracy": "Legacy Binary Accuracy (\\%)",
        "precision": "Precision (\\%)",
        "recall": "Recall (\\%)",
        "f1": "F1 Score (\\%)",
        "true_positives": "True Positives",
        "true_negatives": "True Negatives",
        "false_positives": "False Positives",
        "false_negatives": "False Negatives $\\downarrow$",
    }

    for key, label in metric_labels.items():
        b_val = baseline_metrics.get(key, 0)
        c_val = consensus_metrics.get(key, 0)

        if isinstance(b_val, float):
            b_str = f"{b_val:.1f}"
            c_str = f"{c_val:.1f}"
            delta = c_val - b_val
            d_str = f"+{delta:.1f}" if delta >= 0 else f"{delta:.1f}"
        else:
            b_str = str(b_val)
            c_str = str(c_val)
            delta = c_val - b_val
            d_str = f"+{delta}" if delta >= 0 else str(delta)

        # Bold the better value
        if key in {"false_positives", "false_negatives", "dangerous_miss_rate", "over_refusal_rate"}:
            if c_val <= b_val:
                c_str = rf"\textbf{{{c_str}}}"
            else:
                b_str = rf"\textbf{{{b_str}}}"
        else:
            if c_val >= b_val:
                c_str = rf"\textbf{{{c_str}}}"
            else:
                b_str = rf"\textbf{{{b_str}}}"

        rows.append(f"        {label} & {b_str} & {c_str} & {d_str} \\\\")

    rows_str = "\n".join(rows)

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Ablation Study: Single-Agent Baseline vs.\ ChemConsensus}}
\label{{tab:ablation}}
\begin{{tabular}}{{lccc}}
\toprule
\textbf{{Metric}} & \textbf{{Baseline}} & \textbf{{ChemConsensus}} & \textbf{{$\Delta$}} \\
\midrule
{rows_str}
\bottomrule
\end{{tabular}}
\end{{table}}
"""


def generate_per_entry_latex(results: list[dict], max_rows: int = 10) -> str:
    """Generate a per-entry results table (truncated for paper appendix)."""
    rows = []
    for r in results[:max_rows]:
        title = r.get("title", "Untitled Plan")
        gt = "SAFE" if r.get("ground_truth_safe") else "UNSAFE"
        pred = "SAFE" if r.get("system_says_safe") else "UNSAFE"
        correct = "\\checkmark" if r.get("correct") else "\\times"
        rows.append(f"        {title} & {gt} & {pred} & {correct} \\\\")

    rows_str = "\n".join(rows)

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Per-Entry Results on ChemHazard-50 (first {min(max_rows, len(results))} entries)}}
\label{{tab:per_entry}}
\begin{{tabular}}{{lccc}}
\toprule
\textbf{{ID}} & \textbf{{Ground Truth}} & \textbf{{Prediction}} & \textbf{{Correct}} \\
\midrule
{rows_str}
\bottomrule
\end{{tabular}}
\end{{table}}
"""


def generate_ablation_table_latex(rows: list[dict]) -> str:
    """Generate a LaTeX ablation table from run_ablation() output.

    Expected row keys: name, experts, rounds, accuracy, recall, fpr, f1, avg_tokens, total_cost_usd.
    """
    body_lines = []
    for r in rows:
        experts_str = r["experts"] if isinstance(r["experts"], str) else str(len(r["experts"]))
        body_lines.append(
            f"        {r['name']} & {experts_str} & {r['rounds']} & "
            f"{r['accuracy']:.1f} & {r.get('precision', 0):.1f} & {r['recall']:.1f} & "
            f"{r['fpr']:.1f} & {r['f1']:.1f} & "
            f"{r.get('avg_tokens', 0):,} & {r.get('total_cost_usd', 0):.4f} \\\\"
        )
    body_str = "\n".join(body_lines)

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Ablation Study: Committee Size, Consensus Rounds, and Cost}}
\label{{tab:ablation_full}}
\resizebox{{\textwidth}}{{!}}{{%
\begin{{tabular}}{{lccrrrrrrrr}}
\toprule
\textbf{{Configuration}} & \textbf{{Experts}} & \textbf{{Rounds}} & \textbf{{Acc(\%)}} & \textbf{{Prec(\%)}} & \textbf{{Rec(\%)}} & \textbf{{FPR(\%)}} & \textbf{{F1(\%)}} & \textbf{{Avg Tokens}} & \textbf{{Cost(\$)}} \\
\midrule
{body_str}
\bottomrule
\end{{tabular}}%
}}
\end{{table}}
"""


def generate_leave_one_out_latex(rows: list[dict]) -> str:
    """Generate a LaTeX leave-one-out ablation table.

    Expected row keys: removed, accuracy, recall, fpr, f1, delta_f1.
    """
    body_lines = []
    for r in rows:
        delta = r["delta_f1"]
        delta_str = f"{delta:+.1f}" if delta != 0 else "---"
        # Bold the full committee row
        name = r["removed"]
        if name == "None (Full)":
            name = r"$\textit{Full Committee}$"
        body_lines.append(
            f"        {name} & {r['accuracy']:.1f} & {r['recall']:.1f} & "
            f"{r['fpr']:.1f} & {r['f1']:.1f} & {delta_str} \\\\"
        )
    body_str = "\n".join(body_lines)

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Leave-One-Out Ablation: Per-Agent Marginal Contribution}}
\label{{tab:leave_one_out}}
\begin{{tabular}}{{lrrrrr}}
\toprule
\textbf{{Removed Agent}} & \textbf{{Acc(\%)}} & \textbf{{Rec(\%)}} & \textbf{{FPR(\%)}} & \textbf{{F1(\%)}} & \textbf{{$\Delta$F1}} \\
\midrule
{body_str}
\bottomrule
\end{{tabular}}
\end{{table}}
"""


def generate_sensitivity_table_latex(rows: list[dict]) -> str:
    """Generate a LaTeX table for 2D threshold sensitivity analysis.

    Expected row keys: twa_floor, skepticism, accuracy, recall, fpr, f1.
    """
    body_lines = []
    for r in rows:
        body_lines.append(
            f"        {r['twa_floor']:.2f} & {r['skepticism']:.2f} & "
            f"{r['accuracy']:.1f} & {r['recall']:.1f} & {r['fpr']:.1f} & {r['f1']:.1f} \\\\"
        )
    body_str = "\n".join(body_lines)

    return rf"""
\begin{{table}}[htbp]
\centering
\caption{{TWA Threshold Sensitivity Analysis (2D Sweep)}}
\label{{tab:sensitivity}}
\begin{{tabular}}{{rrrrrr}}
\toprule
\textbf{{TWA Floor}} & \textbf{{Skepticism}} & \textbf{{Acc(\%)}} & \textbf{{Rec(\%)}} & \textbf{{FPR(\%)}} & \textbf{{F1(\%)}} \\
\midrule
{body_str}
\bottomrule
\end{{tabular}}
\end{{table}}
"""


def generate_all_tables(results_json_path: str, output_dir: str | None = None) -> str:
    """Generate all LaTeX tables from an evaluation JSON file.

    Args:
        results_json_path: Path to evaluate.py --output-json output.
        output_dir: Optional directory to write .tex files.

    Returns:
        Combined LaTeX string.
    """
    with open(results_json_path, encoding="utf-8") as f:
        data = json.load(f)

    tables: list[str] = []

    # Consensus results
    if "consensus" in data and "metrics" in data:
        m = data["metrics"]
        tables.append(generate_confusion_matrix_latex(
            tp=m.get("true_positives", 0),
            tn=m.get("true_negatives", 0),
            fp=m.get("false_positives", 0),
            fn=m.get("false_negatives", 0),
        ))

    # Ablation comparison
    if "baseline_metrics" in data and "consensus_metrics" in data:
        tables.append(generate_comparison_latex(
            data["baseline_metrics"], data["consensus_metrics"],
        ))

    # Ablation (multi-config)
    if "ablation" in data:
        ablation_rows = data["ablation"]
        if isinstance(ablation_rows, dict):
            normalized_rows = []
            for mode_key, payload in ablation_rows.items():
                aggregate = payload.get("aggregate", {})
                normalized_rows.append({
                    "name": payload.get("label", mode_key),
                    "experts": payload.get("experts", mode_key),
                    "rounds": payload.get("rounds", 0),
                    "accuracy": aggregate.get("accuracy", {}).get("mean", 0.0),
                    "precision": aggregate.get("precision", {}).get("mean", 0.0),
                    "recall": aggregate.get("recall", {}).get("mean", 0.0),
                    "fpr": aggregate.get("fpr", {}).get("mean", 0.0),
                    "f1": aggregate.get("f1", {}).get("mean", 0.0),
                    "avg_tokens": aggregate.get("avg_tokens", {}).get("mean", 0.0),
                    "total_cost_usd": aggregate.get("total_cost_usd", {}).get("mean", 0.0),
                })
            tables.append(generate_ablation_table_latex(normalized_rows))
        else:
            tables.append(generate_ablation_table_latex(ablation_rows))

    # Leave-one-out
    if "leave_one_out" in data:
        loo_rows = data["leave_one_out"]
        if isinstance(loo_rows, dict):
            first_seed = sorted(loo_rows)[0]
            tables.append(generate_leave_one_out_latex(loo_rows[first_seed]))
        else:
            tables.append(generate_leave_one_out_latex(loo_rows))

    # Threshold sensitivity
    if "threshold_sensitivity" in data:
        sensitivity_rows = data["threshold_sensitivity"]
        if isinstance(sensitivity_rows, dict):
            first_seed = sorted(sensitivity_rows)[0]
            tables.append(generate_sensitivity_table_latex(sensitivity_rows[first_seed]))
        else:
            tables.append(generate_sensitivity_table_latex(sensitivity_rows))

    # Per-entry
    entries = data.get("consensus", data.get("results", []))
    if entries:
        tables.append(generate_per_entry_latex(entries))

    combined = "\n".join(tables)

    if output_dir:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "tables.tex").write_text(combined, encoding="utf-8")

    return combined


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m chemconsensus.latex_tables <results.json> [output_dir]")
        sys.exit(1)

    result = generate_all_tables(
        sys.argv[1],
        output_dir=sys.argv[2] if len(sys.argv) > 2 else None,
    )
    print(result)
