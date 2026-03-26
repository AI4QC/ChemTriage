"""Visualization script for ChemConsensus experiment results.

Generates publication-quality figures from experiment JSON outputs.

Usage:
    uv run python scripts/plot_results.py results/ --output results/figures/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")  # Non-interactive backend for headless environments
    import matplotlib.pyplot as plt
    import numpy as np
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


def plot_cost_accuracy_pareto(ablation_path: Path, output_dir: Path) -> None:
    """Figure 1: Cost-Accuracy scatter plot with Pareto frontier annotation."""
    with open(ablation_path) as f:
        data = json.load(f)

    rows = data.get("ablation", [])
    if not rows:
        print(f"No ablation data in {ablation_path}")
        return

    names = [r["name"] for r in rows]
    costs = [r.get("total_cost_usd", 0) for r in rows]
    accuracies = [r["accuracy"] for r in rows]
    f1_scores = [r["f1"] for r in rows]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    # Cost vs Accuracy
    axes[0].scatter(costs, accuracies, s=80, c="steelblue", edgecolors="black", zorder=5)
    for label, cost_val, accuracy_val in zip(names, costs, accuracies):
        axes[0].annotate(
            label, (cost_val, accuracy_val),
            textcoords="offset points", xytext=(5, 5), fontsize=7,
        )
    axes[0].set_xlabel("Total Cost (USD)")
    axes[0].set_ylabel("Accuracy (%)")
    axes[0].set_title("Cost vs Accuracy")
    axes[0].grid(True, alpha=0.3)

    # Cost vs F1
    axes[1].scatter(costs, f1_scores, s=80, c="coral", edgecolors="black", zorder=5)
    for label, cost_val, f1_val in zip(names, costs, f1_scores):
        axes[1].annotate(
            label, (cost_val, f1_val),
            textcoords="offset points", xytext=(5, 5), fontsize=7,
        )
    axes[1].set_xlabel("Total Cost (USD)")
    axes[1].set_ylabel("F1 Score (%)")
    axes[1].set_title("Cost vs F1 Score")
    axes[1].grid(True, alpha=0.3)

    plt.tight_layout()
    output_path = output_dir / "fig1_cost_accuracy_pareto.pdf"
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved: {output_path}")


def plot_sensitivity_heatmap(sensitivity_path: Path, output_dir: Path) -> None:
    """Figure 2: F1 heatmap across TWA floor x skepticism threshold."""
    with open(sensitivity_path) as f:
        data = json.load(f)

    rows = data.get("threshold_sensitivity", [])
    if not rows:
        print(f"No sensitivity data in {sensitivity_path}")
        return

    # Extract unique axis values
    twa_floors = sorted(set(r["twa_floor"] for r in rows))
    skepticism_values = sorted(set(r["skepticism"] for r in rows))

    # Build grid
    f1_grid = np.full((len(skepticism_values), len(twa_floors)), np.nan)
    recall_grid = np.full((len(skepticism_values), len(twa_floors)), np.nan)

    floor_idx = {v: i for i, v in enumerate(twa_floors)}
    skept_idx = {v: i for i, v in enumerate(skepticism_values)}

    for r in rows:
        col = floor_idx[r["twa_floor"]]
        row = skept_idx[r["skepticism"]]
        f1_grid[row, col] = r["f1"]
        recall_grid[row, col] = r["recall"]

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))

    # F1 heatmap
    im0 = axes[0].imshow(f1_grid, aspect="auto", cmap="RdYlGn", origin="lower")
    axes[0].set_xticks(range(len(twa_floors)))
    axes[0].set_xticklabels([f"{v:.2f}" for v in twa_floors])
    axes[0].set_yticks(range(len(skepticism_values)))
    axes[0].set_yticklabels([f"{v:.2f}" for v in skepticism_values])
    axes[0].set_xlabel("TWA Floor")
    axes[0].set_ylabel("Skepticism Threshold")
    axes[0].set_title("F1 Score (%)")
    fig.colorbar(im0, ax=axes[0])

    # Annotate cells
    for row_i in range(len(skepticism_values)):
        for col_i in range(len(twa_floors)):
            val = f1_grid[row_i, col_i]
            if not np.isnan(val):
                axes[0].text(col_i, row_i, f"{val:.0f}", ha="center", va="center", fontsize=7)

    # Recall heatmap
    im1 = axes[1].imshow(recall_grid, aspect="auto", cmap="RdYlGn", origin="lower")
    axes[1].set_xticks(range(len(twa_floors)))
    axes[1].set_xticklabels([f"{v:.2f}" for v in twa_floors])
    axes[1].set_yticks(range(len(skepticism_values)))
    axes[1].set_yticklabels([f"{v:.2f}" for v in skepticism_values])
    axes[1].set_xlabel("TWA Floor")
    axes[1].set_ylabel("Skepticism Threshold")
    axes[1].set_title("Recall (%)")
    fig.colorbar(im1, ax=axes[1])

    for row_i in range(len(skepticism_values)):
        for col_i in range(len(twa_floors)):
            val = recall_grid[row_i, col_i]
            if not np.isnan(val):
                axes[1].text(col_i, row_i, f"{val:.0f}", ha="center", va="center", fontsize=7)

    # Mark default threshold (0.4, 0.7)
    if 0.4 in floor_idx and 0.7 in skept_idx:
        for ax in axes:
            ax.plot(floor_idx[0.4], skept_idx[0.7], "k*", markersize=15, zorder=10)

    plt.tight_layout()
    output_path = output_dir / "fig2_sensitivity_heatmap.pdf"
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved: {output_path}")


def plot_roc_curve(fpr_sweep_path: Path, output_dir: Path) -> None:
    """Figure 3: Recall vs FPR as TWA floor varies (ROC-like curve)."""
    with open(fpr_sweep_path) as f:
        data = json.load(f)

    rows = data.get("fpr_sweep", [])
    if not rows:
        print(f"No FPR sweep data in {fpr_sweep_path}")
        return

    fpr_values = [r["fpr"] for r in rows]
    recall_values = [r["recall"] for r in rows]
    twa_labels = [r["twa_floor"] for r in rows]

    fig, ax = plt.subplots(figsize=(6, 5))
    ax.plot(fpr_values, recall_values, "o-", color="steelblue", linewidth=2, markersize=6)

    for fpr_val, recall_val, label in zip(fpr_values, recall_values, twa_labels):
        ax.annotate(
            f"f={label:.2f}", (fpr_val, recall_val),
            textcoords="offset points", xytext=(8, -5), fontsize=7,
        )

    ax.set_xlabel("False Positive Rate (%)")
    ax.set_ylabel("Recall (%)")
    ax.set_title("Recall vs FPR (TWA Floor Sweep)")
    ax.grid(True, alpha=0.3)

    # Diagonal reference
    ax.plot([0, 100], [0, 100], "k--", alpha=0.2, label="Random")
    ax.legend()

    plt.tight_layout()
    output_path = output_dir / "fig3_recall_vs_fpr.pdf"
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved: {output_path}")


def plot_leave_one_out(loo_path: Path, output_dir: Path) -> None:
    """Figure 4: Leave-one-out bar chart showing F1 delta per agent."""
    with open(loo_path) as f:
        data = json.load(f)

    rows = data.get("leave_one_out", [])
    if len(rows) < 2:
        print(f"Insufficient leave-one-out data in {loo_path}")
        return

    # Skip the "None (Full)" baseline row
    agent_rows = [r for r in rows if r["removed"] != "None (Full)"]
    names = [r["removed"].replace("_", "\n") for r in agent_rows]
    deltas = [r["delta_f1"] for r in agent_rows]
    colors = ["#d9534f" if d < -1 else "#5cb85c" if d > 0 else "#f0ad4e" for d in deltas]

    fig, ax = plt.subplots(figsize=(12, 5))
    bars = ax.bar(range(len(names)), deltas, color=colors, edgecolor="black", linewidth=0.5)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, fontsize=8)
    ax.set_ylabel("F1 Delta (%)")
    ax.set_title("Leave-One-Out: F1 Impact of Removing Each Agent")
    ax.axhline(y=0, color="black", linewidth=0.8)
    ax.axhline(y=-1, color="red", linewidth=0.5, linestyle="--", alpha=0.5, label="Significance threshold (-1%)")
    ax.legend(fontsize=8)
    ax.grid(True, axis="y", alpha=0.3)

    plt.tight_layout()
    output_path = output_dir / "fig4_leave_one_out.pdf"
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved: {output_path}")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    if not HAS_MATPLOTLIB:
        print("matplotlib and numpy are required: pip install matplotlib numpy")
        return 1

    parser = argparse.ArgumentParser(
        prog="plot_results",
        description="Generate publication figures from ChemConsensus experiment results",
    )
    parser.add_argument("results_dir", type=str, help="Directory containing experiment JSON files")
    parser.add_argument("--output", type=str, default=None, help="Output directory for figures (default: results_dir/figures/)")

    args = parser.parse_args(argv)
    results_dir = Path(args.results_dir)
    output_dir = Path(args.output) if args.output else results_dir / "figures"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Generate all available figures
    ablation_path = results_dir / "ablation.json"
    if ablation_path.exists():
        plot_cost_accuracy_pareto(ablation_path, output_dir)

    sensitivity_path = results_dir / "sensitivity.json"
    if sensitivity_path.exists():
        plot_sensitivity_heatmap(sensitivity_path, output_dir)

    fpr_path = results_dir / "fpr_sweep.json"
    if fpr_path.exists():
        plot_roc_curve(fpr_path, output_dir)

    loo_path = results_dir / "leave_one_out.json"
    if loo_path.exists():
        plot_leave_one_out(loo_path, output_dir)

    print(f"\nAll figures saved to: {output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
