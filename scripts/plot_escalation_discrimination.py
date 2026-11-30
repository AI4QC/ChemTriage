#!/usr/bin/env python3
"""Plot the post-hoc approve/escalate discrimination analysis."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
mpl.rcParams["svg.hashsalt"] = "chemtriage-escalation-discrimination-v2"
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from plot_jcim_v1_figures import (  # noqa: E402
    INK,
    LIGHT,
    MUTED,
    SYSTEM_COLOR,
    SYSTEM_MARKER,
    apply_figure_style,
    panel_letter,
)


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = (
    PROJECT
    / "results_public"
    / "h3_heldout_r1"
    / "escalation_discrimination_posthoc.json"
)
DEFAULT_OUTPUT = (
    PROJECT / "results_public" / "h3_heldout_r1" / "figure_escalation_discrimination"
)
ORDER = ("H3", "S-Sol", "M-Hetero-Fixed")
COLOR = {
    "H3": SYSTEM_COLOR["MEOR-S-Terra-S-Sol-v2"],
    "S-Sol": SYSTEM_COLOR["S-Sol"],
    "M-Hetero-Fixed": SYSTEM_COLOR["M-Hetero-Fixed"],
}
MARKER = {
    "H3": SYSTEM_MARKER["MEOR-S-Terra-S-Sol-v2"],
    "S-Sol": SYSTEM_MARKER["S-Sol"],
    "M-Hetero-Fixed": SYSTEM_MARKER["M-Hetero-Fixed"],
}
LABEL = {"H3": "H3 router", "S-Sol": "Sol single model", "M-Hetero-Fixed": "Fixed committee"}


def _interval(ax: plt.Axes, y: float, metric: dict, *, color: str, marker: str, open_marker: bool) -> None:
    lo, hi = metric["ci95"]
    point = metric["point"]
    ax.plot([lo, hi], [y, y], color=color, linewidth=1.6, solid_capstyle="round")
    ax.scatter(
        [point],
        [y],
        marker=marker,
        s=34,
        facecolor="white" if open_marker else color,
        edgecolor=color,
        linewidth=1.2,
        zorder=3,
    )


def plot(data: dict) -> plt.Figure:
    apply_figure_style(sizes=(8, 7, 6))
    fig, axes = plt.subplots(1, 2, figsize=(7.3, 3.3), layout="constrained")
    fig.set_constrained_layout_pads(w_pad=0.04, h_pad=0.03, wspace=0.08, hspace=0.03)
    tick_labels = [
        f"{LABEL[name]}\nboundary n={data['conditions'][name]['boundary_terminal_runs']}; "
        f"{data['conditions'][name]['informative_mothers']} mothers"
        for name in ORDER
    ]

    ax = axes[0]
    panel_letter(ax, "a")
    ax.set_title("Escalate rates by truth class")
    positions = {name: 2 - index for index, name in enumerate(ORDER)}
    for name in ORDER:
        result = data["conditions"][name]
        y = positions[name]
        _interval(
            ax,
            y + 0.10,
            result["escalate_rate_on_escalate_truth"],
            color=COLOR[name],
            marker=MARKER[name],
            open_marker=False,
        )
        _interval(
            ax,
            y - 0.10,
            result["escalate_rate_on_approve_truth"],
            color=COLOR[name],
            marker=MARKER[name],
            open_marker=True,
        )
    ax.set_yticks([positions[name] for name in ORDER], tick_labels)
    ax.set_xlim(-3, 103)
    ax.set_ylim(-0.55, 2.55)
    ax.set_xlabel("Predicted escalate (%)\n95% mother-clustered bootstrap CI")
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)
    ax.legend(
        handles=[
            Line2D([0], [0], color=INK, marker="o", markerfacecolor=INK, linewidth=1.2,
                   label="Truth: escalate (recall)"),
            Line2D([0], [0], color=INK, marker="o", markerfacecolor="white", linewidth=1.2,
                   label="Truth: approve (false escalation)"),
        ],
        loc="center left",
        bbox_to_anchor=(0.02, 0.64),
        ncol=1,
        handlelength=1.8,
        borderaxespad=0.5,
    )

    ax = axes[1]
    panel_letter(ax, "b")
    ax.set_title("Within-system J and paired H3−Sol difference")
    for name in ORDER:
        _interval(
            ax,
            positions[name],
            data["conditions"][name]["youden_j"],
            color=COLOR[name],
            marker=MARKER[name],
            open_marker=False,
        )
    ax.axvline(0, color=MUTED, linewidth=0.8, linestyle="--")
    ax.set_yticks([positions[name] for name in ORDER], tick_labels)
    ax.set_xlim(-43, 48)
    ax.set_ylim(-0.55, 2.55)
    ax.set_xlabel("Youden's J (percentage points)\n95% mother-clustered bootstrap CI")
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)
    ax.text(0.98, 0.98, "right = more discrimination", transform=ax.transAxes,
            ha="right", va="top", color=MUTED, fontsize=6)
    paired_block = data["paired_h3_minus_s_sol"]
    paired = paired_block["left_minus_right"]["youden_j"]
    ax.text(
        0.02,
        0.03,
        f"H3 − Sol, paired boundary n={paired_block['shared_boundary_terminal_runs']}; "
        f"{paired_block['informative_mothers']} mothers:\n"
        f"{paired['point']:+.1f} "
        f"[{paired['ci95'][0]:+.1f}, {paired['ci95'][1]:+.1f}]",
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        color=INK,
        fontsize=6,
    )
    return fig


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    data = json.loads(args.input.read_text(encoding="utf-8"))
    if data.get("status") != "posthoc_secondary_exploratory":
        raise ValueError("expected the post-hoc escalation-discrimination result")
    fig = plot(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    svg_path = args.output.with_suffix(".svg")
    fig.savefig(
        svg_path,
        facecolor="white",
        metadata={"Date": None},
    )
    svg_path.write_text(
        "\n".join(line.rstrip() for line in svg_path.read_text(encoding="utf-8").splitlines())
        + "\n",
        encoding="utf-8",
    )
    fig.savefig(args.output.with_suffix(".png"), dpi=300, facecolor="white")
    plt.close(fig)
    print(args.output.with_suffix(".svg"))
    print(args.output.with_suffix(".png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
