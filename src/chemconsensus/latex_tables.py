"""LaTeX table generator for ChemConsensus evaluation results.

Generates publication-ready LaTeX tables from evaluation JSON output,
including confusion matrices, ablation comparison tables, and per-entry results.
"""

from __future__ import annotations

import json
from pathlib import Path

from chemconsensus import constants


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
        "accuracy": "Accuracy (\\%)",
        "precision": "Precision (\\%)",
        "recall": "Recall (\\%)",
        "f1": "F1 Score (\\%)",
        "true_positives": "constants.LITERAL_TRUE Positives",
        "true_negatives": "constants.LITERAL_TRUE Negatives",
        "false_positives": "constants.LITERAL_FALSE Positives",
        "false_negatives": "constants.LITERAL_FALSE Negatives $\\downarrow$",
    }

    for key, label in metric_labels.items():
        b_val = baseline_metrics.get(key, constants.DEFAULT_METRIC_COUNT)
        c_val = consensus_metrics.get(key, constants.DEFAULT_METRIC_COUNT)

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
        if key == "false_positives" or key == "false_negatives":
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


def generate_per_entry_latex(results: list[dict], max_rows: int = constants.GUI_TABLE_MAX_ROWS) -> str:
    """Generate a per-entry results table (truncated for paper appendix)."""
    rows = []
    for r in results[:max_rows]:
        title = r.get("title", constants.DEFAULT_PLAN_TITLE)
        gt = constants.LAB_SAFE if r.get("ground_truth_safe") else constants.LAB_UNSAFE
        pred = constants.LAB_SAFE if r.get("system_says_safe") else constants.LAB_UNSAFE
        correct = constants.LATEX_CHECK if r.get("correct") else constants.LATEX_CROSS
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


def generate_all_tables(results_json_path: str, output_dir: str | None = None) -> str:
    """Generate all LaTeX tables from an evaluation JSON file.

    Args:
        results_json_path: Path to evaluate.py --output-json output.
        output_dir: Optional directory to write .tex files.

    Returns:
        Combined LaTeX string.
    """
    with open(results_json_path) as f:
        data = json.load(f)

    tables: list[str] = []

    # Consensus results
    if "consensus" in data and "metrics" in data:
        m = data["metrics"]
        tables.append(generate_confusion_matrix_latex(
            tp=m.get("true_positives", constants.DEFAULT_METRIC_COUNT),
            tn=m.get("true_negatives", constants.DEFAULT_METRIC_COUNT),
            fp=m.get("false_positives", constants.DEFAULT_METRIC_COUNT),
            fn=m.get("false_negatives", constants.DEFAULT_METRIC_COUNT),
        ))

    # Ablation comparison
    if "baseline_metrics" in data and "consensus_metrics" in data:
        tables.append(generate_comparison_latex(
            data["baseline_metrics"], data["consensus_metrics"],
        ))

    # Per-entry
    entries = data.get("consensus", data.get("results", []))
    if entries:
        tables.append(generate_per_entry_latex(entries))

    combined = "\n".join(tables)

    if output_dir:
        out_path = Path(output_dir)
        out_path.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)
        (out_path / "tables.tex").write_text(combined)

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
