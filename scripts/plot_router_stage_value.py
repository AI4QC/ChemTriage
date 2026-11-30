#!/usr/bin/env python3
"""Plot recorded review changes and cost shares with a native PPTX master."""

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.plot_jcim_v1_figures import apply_figure_style, panel_letter, SYSTEM_COLOR, SOL
from scripts.mpl_to_pptx import figure_to_pptx

SOURCE = ROOT / "results_public/router_stage_value_20261002"
FIGURES = ROOT / "figures/jcim_v1"
COHORTS = ("primary", "development", "wording_original", "wording_reworded")
NAMES = ("Primary evaluation", "Development control", "Original wording", "Revised wording")


def main():
    data = json.loads((SOURCE / "summary.json").read_text())["conditions"]
    apply_figure_style(sizes=(8, 7, 6))
    fig = plt.figure(figsize=(7.2, 3.2), facecolor="white")
    grid = fig.add_gridspec(1, 2, left=.24, right=.99, top=.78, bottom=.22, wspace=.23)
    actions, cost = [fig.add_subplot(grid[0, i]) for i in range(2)]
    colors = ("#368A82", "#D9DFE3", "#B37957")
    labels = []
    for index, (cohort, name) in enumerate(zip(COHORTS, NAMES)):
        row = data[cohort]
        count = row["paired_reviewed"]
        labels.append(f"{name}\n{count} paired reviews")
        changes = row["reviewed_transitions"]
        counts = (changes.get("corrected", 0),
                  changes.get("unchanged_correct", 0) + changes.get("unchanged_wrong", 0),
                  changes.get("regressed", 0))
        assert sum(counts) == count
        left = 0
        for value, color in zip(counts, colors):
            width = 100 * value / count
            actions.barh(index, width, left=left, height=.52, color=color, edgecolor="white", linewidth=.5)
            if value:
                actions.text(left + width / 2, index, str(value), ha="center", va="center", fontsize=7,
                             color="#111111")
            left += width
        if row["added_cost_usd"] is None:
            cost.barh(index, 100, height=.52, facecolor="white", edgecolor="#9AA6AF", hatch="///", linewidth=.5)
            cost.text(50, index, "Stage split not retained", ha="center", va="center", fontsize=7,
                      bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5})
        else:
            added = 100 * row["added_cost_usd"] / row["total_cost_usd"]
            first = 100 - added
            cost.barh(index, first, height=.52, color="#D9DFE3", edgecolor="white", linewidth=.5)
            cost.barh(index, added, left=first, height=.52, color=SYSTEM_COLOR[SOL], edgecolor="white", linewidth=.5)
            cost.text(first + added / 2, index, f"{added:.0f}%", ha="center", va="center", fontsize=7, color="white")
    for ax in (actions, cost):
        ax.set_xlim(0, 100)
        ax.set_xticks([0, 50, 100], ["0", "50", "100"])
        ax.set_ylim(3.65, -.65)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
        for boundary in (.5, 1.5):
            ax.axhline(boundary, color="#E4E8EB", lw=.5, zorder=0)
    actions.set_yticks(range(4), labels)
    cost.set_yticks(range(4), [""] * 4)
    actions.set_title("Most reviewed actions were unchanged", loc="left", pad=10)
    cost.set_title("Cost after the first review", loc="left", pad=10)
    actions.set_xlabel("Paired reviewed records (%)")
    cost.set_xlabel("Estimated token cost (%)")
    actions.legend([Patch(facecolor=color) for color in colors],
                   ["Corrected", "Unchanged", "Made incorrect"], ncol=3, loc="upper left",
                   bbox_to_anchor=(-.01, 1.28), columnspacing=.8, handlelength=1.2)
    cost.legend([Patch(facecolor="#D9DFE3"), Patch(facecolor=SYSTEM_COLOR[SOL])],
                ["First review", "Later calls"], ncol=2, loc="upper left",
                bbox_to_anchor=(-.01, 1.28), columnspacing=.8, handlelength=1.2)
    panel_letter(actions, "a", dx=-.1, dy=1.02)
    panel_letter(cost, "b", dx=-.1, dy=1.02)
    fig.text(.24, .055, "Counts describe retained actions. Cost includes every requested record in each wave.", fontsize=7)
    (FIGURES / "editable").mkdir(parents=True, exist_ok=True)
    stem = "figureS3_review_value"
    for suffix in ("pdf", "svg", "png"):
        fig.savefig(FIGURES / f"{stem}.{suffix}", dpi=300, facecolor="white")
    figure_to_pptx(fig, FIGURES / "editable" / f"{stem}.pptx")
    plt.close(fig)
    print(FIGURES / f"{stem}.png")


if __name__ == "__main__":
    main()
