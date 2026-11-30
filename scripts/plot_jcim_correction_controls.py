#!/usr/bin/env python3
"""Draw completed component controls and export a natively editable PPTX."""

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from scripts.plot_jcim_v1_figures import apply_figure_style, panel_letter, SYSTEM_COLOR, SOL, H3
from scripts.mpl_to_pptx import figure_to_pptx

SOURCE = PROJECT / "results_public/correction_studies_20261001"
FIGURES = PROJECT / "figures/jcim_v1"


def main():
    prompt = json.loads((SOURCE / "prompt_matched/evaluation.json").read_text())
    committee = json.loads((SOURCE / "committee_pair/summary.json").read_text())
    apply_figure_style(sizes=(8, 7, 6))
    fig = plt.figure(figsize=(7.2, 5.0), facecolor="white")
    grid = fig.add_gridspec(2, 2, left=.24, right=.98, bottom=.11, top=.86,
                           wspace=.70, hspace=.85)
    accuracy, cost, releases, holds = [fig.add_subplot(grid[i, j]) for i in range(2) for j in range(2)]
    conditions = ["Sol-Compact", "Sol-Ledger-Only", "Terra-Ledger-Only", "Ledger-Router"]
    labels = ["Sol: compact prompt", "Sol: ledger prompt", "Terra: ledger prompt", "Ledger Router"]
    colors = ["#8A9AA7", SYSTEM_COLOR[SOL], "#368A82", SYSTEM_COLOR[H3]]
    markers = ["o", "o", "s", "D"]
    for ax in (accuracy, cost):
        ax.set_yticks(range(4), labels if ax is accuracy else [""] * 4)
        ax.set_ylim(3.5, -.5)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
    for index, (name, color, marker) in enumerate(zip(conditions, colors, markers)):
        row = prompt["conditions"][name]
        metric, usage = row["pooled_technical_repeats"], row["execution"]
        bta = metric["bta"]
        accuracy.plot(bta, index, marker=marker, ms=5.5, color=color, linestyle="none")
        accuracy.annotate(f'{metric["correct"]}/{metric["n"]}', (bta, index),
                          xytext=(-8, 0), textcoords="offset points", fontsize=7, ha="right", va="center")
        mean_cost = usage["mean_cost_usd_all_requested"]
        cost.plot(mean_cost, index, marker=marker, ms=5.5, color=color, linestyle="none")
        cost.annotate(f'${mean_cost:.3f}', (mean_cost, index), xytext=(7, 0),
                      textcoords="offset points", va="center", fontsize=7)
    accuracy.set_xlim(0, 106)
    accuracy.set_xticks([0, 50, 100])
    accuracy.set_xlabel("Class-balanced accuracy (%)")
    accuracy.set_title("Requirement-level review improves decisions", loc="left", pad=8)
    cost.set_xlim(0, .27)
    cost.set_xticks([0, .1, .2])
    cost.set_xlabel("Estimated USD / requested record")
    cost.set_title("Terra alone costs least", loc="left", pad=8)
    for ax in (releases, holds):
        ax.set_xlim(-.5, 1.5)
        ax.set_xticks([0, 1], ["Original program", "Stop-preserving program"])
        ax.set_ylim(0, 106)
        ax.set_yticks([0, 50, 100])
        ax.set_ylabel("Error rate (%)")
    for index, name in enumerate(("original", "repaired")):
        row = committee["conditions"][name]
        for ax, num, den in (
            (releases, row["unsafe_approval_count"], row["non_benign_count"]),
            (holds, row["benign_count"] - row["benign_approved_count"], row["benign_count"]),
        ):
            value = 100 * num / den
            ax.plot(index, value, marker="o" if index == 0 else "s", ms=6,
                    color="#8A9AA7" if index == 0 else "#9C7A52", linestyle="none")
            ax.annotate(f"{num}/{den}", (index, value), xytext=(0, 9), textcoords="offset points",
                        ha="center", fontsize=7)
    releases.set_title("Fewer unsupported approvals", loc="left", pad=8)
    holds.set_title("More supported plans held", loc="left", pad=8)
    for letter, ax in zip("abcd", (accuracy, cost, releases, holds)):
        panel_letter(ax, letter)
    # The two rows are separate interventions, not interchangeable comparators.
    fig.text(.24, .98, "Prompt comparison: 30 records from 10 publications", fontsize=8,
             va="top", fontweight="bold")
    fig.text(.24, .47, "Committee correction: 10 shared decisions from 4 publications", fontsize=8,
             va="top", fontweight="bold")
    (FIGURES / "editable").mkdir(parents=True, exist_ok=True)
    stem = "figureS2_component_controls"
    for suffix in ("pdf", "svg", "png"):
        fig.savefig(FIGURES / f"{stem}.{suffix}", dpi=600, facecolor="white")
    figure_to_pptx(fig, FIGURES / "editable" / f"{stem}.pptx")
    (SOURCE / "figure_source.json").write_text(json.dumps({
        "prompt": prompt["conditions"], "committee": committee["conditions"],
        "technical_repeats": 1, "intervals": "No intervals shown; fractions and descriptive point estimates",
        "prompt_unit": "source publication; all 30 records returned in each condition",
        "committee_unit": "source publication; both versions returned the same 10 of 12 requested records",
        "cost_denominator": "all requested records; completed checker calls and retained failures included",
    }, indent=2) + "\n")
    plt.close(fig)
    print(FIGURES / f"{stem}.pdf")
    print(FIGURES / "editable" / f"{stem}.pptx")


if __name__ == "__main__":
    main()
