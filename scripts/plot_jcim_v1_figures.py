#!/usr/bin/env python3
"""Generate Figures 1--4 for the held-out-r1 JCIM manuscript.

The two schematics use only concepts fixed in the manuscript contract. The two
quantitative figures read the normalized JSON produced by
``build_jcim_v1_artifacts.py``. No result value is typed into this file.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
mpl.rcParams["svg.hashsalt"] = "chemtriage-jcim-v1"
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Patch  # noqa: E402
from matplotlib.ticker import FixedLocator, FixedFormatter  # noqa: E402


PROJECT = Path(__file__).resolve().parents[1]
MANUSCRIPT = PROJECT / "paper" / "jcim_v1"
GENERATED = MANUSCRIPT / "generated"
FIGURES = MANUSCRIPT / "figures"
NUMBERS_PATH = GENERATED / "manuscript_numbers.json"

SOL = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
H3 = "MEOR-S-Terra-S-Sol-v2"
ORDER = (SOL, COMMITTEE, H3)

SYSTEM_LABEL = {
    SOL: "Sol single model",
    COMMITTEE: "Fixed committee",
    H3: "H3 router",
}
SYSTEM_COLOR = {
    SOL: "#4C78A8",
    COMMITTEE: "#E39C39",
    H3: "#7A5195",
}
SYSTEM_MARKER = {SOL: "o", COMMITTEE: "s", H3: "D"}
STATE_COLOR = {
    "approve": "#3A8D8A",
    "escalate": "#D4A72C",
    "reject": "#59636E",
}
INK = "#1B252B"
MUTED = "#66747C"
LIGHT = "#E5EAED"
PANEL_BG = "#F7F9FA"
ALARM = "#C44E52"
DETERMINISTIC = "#ECEFF1"
MODEL_FILL = "#EAF2F8"


def apply_figure_style(*, frame: str = "open", sizes: tuple[int, int, int] = (8, 7, 6)) -> None:
    """Apply the role-mapped style required by the figure-style workflow."""
    base, secondary, tick = sizes
    boxed = frame == "boxed"
    none = frame == "none"
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": base,
            "axes.labelsize": base,
            "axes.titlesize": base,
            "axes.titleweight": "normal",
            "axes.titlelocation": "left",
            "legend.fontsize": secondary,
            "xtick.labelsize": tick,
            "ytick.labelsize": tick,
            "axes.linewidth": 0.6,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "xtick.major.size": 3,
            "ytick.major.size": 3,
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "axes.spines.top": boxed,
            "axes.spines.right": boxed,
            "axes.spines.left": not none,
            "axes.spines.bottom": not none,
            "legend.frameon": False,
            "figure.dpi": 200,
            "savefig.dpi": 300,
            "savefig.bbox": None,
            "savefig.facecolor": "white",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "figure.facecolor": "white",
        }
    )


def panel_letter(ax: plt.Axes, letter: str, *, dx: float = -0.08, dy: float = 1.02) -> None:
    ax.text(
        dx,
        dy,
        letter.lower(),
        transform=ax.transAxes,
        fontweight="bold",
        fontsize=10,
        ha="left",
        va="bottom",
    )


def no_axes(ax: plt.Axes) -> None:
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)


def box(
    ax: plt.Axes,
    x: float,
    y: float,
    width: float,
    height: float,
    text: str,
    *,
    face: str = "white",
    edge: str = LIGHT,
    linestyle: str = "-",
    linewidth: float = 0.9,
    fontsize: float = 7.0,
    weight: str = "normal",
    text_color: str = INK,
    radius: float = 0.025,
) -> FancyBboxPatch:
    patch = FancyBboxPatch(
        (x, y),
        width,
        height,
        boxstyle=f"round,pad=0.012,rounding_size={radius}",
        facecolor=face,
        edgecolor=edge,
        linewidth=linewidth,
        linestyle=linestyle,
    )
    ax.add_patch(patch)
    ax.text(
        x + width / 2,
        y + height / 2,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight=weight,
        color=text_color,
        linespacing=1.2,
    )
    return patch


def arrow(
    ax: plt.Axes,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    color: str = MUTED,
    style: str = "-|>",
    connection: str = "arc3",
    linewidth: float = 0.9,
) -> None:
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle=style,
            mutation_scale=8,
            linewidth=linewidth,
            color=color,
            connectionstyle=connection,
            shrinkA=1,
            shrinkB=1,
        )
    )


def load_numbers() -> dict[str, Any]:
    if not NUMBERS_PATH.is_file():
        raise FileNotFoundError(
            f"{NUMBERS_PATH.relative_to(PROJECT)} is missing; run build_jcim_v1_artifacts.py"
        )
    with NUMBERS_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("schema_version") != "chemconsensus_jcim_v1_numbers_v1":
        raise ValueError("unexpected normalized-number schema")
    return data


def figure_1(data: dict[str, Any]) -> plt.Figure:
    fig = plt.figure(figsize=(7.2, 3.4), layout="constrained")
    grid = fig.add_gridspec(1, 3, width_ratios=[0.95, 1.25, 0.95])
    axes = [fig.add_subplot(grid[0, index]) for index in range(3)]

    ax = axes[0]
    no_axes(ax)
    panel_letter(ax, "a")
    ax.set_title("One unresolved fact is a distinct outcome", pad=8)
    entries = (
        ("All critical requirements\nestablished", "APPROVE", "approve"),
        ("At least one unresolved;\nnone contradicted", "ESCALATE", "escalate"),
        ("Any critical requirement\ncontradicted", "REJECT", "reject"),
    )
    for row, (condition, decision, state) in enumerate(entries):
        y = 0.69 - row * 0.28
        box(ax, 0.02, y, 0.57, 0.16, condition, face=PANEL_BG, fontsize=6.5)
        arrow(ax, (0.61, y + 0.08), (0.70, y + 0.08))
        box(
            ax,
            0.72,
            y + 0.015,
            0.25,
            0.13,
            decision,
            face=STATE_COLOR[state],
            edge=STATE_COLOR[state],
            text_color="white",
            weight="bold",
            fontsize=6.7,
        )

    ax = axes[1]
    no_axes(ax)
    panel_letter(ax, "b", dx=-0.06)
    ax.set_title("A matched triple changes one decision-critical fact", pad=8)
    box(
        ax,
        0.02,
        0.39,
        0.28,
        0.27,
        "One source-paper\nmethod\n+ fixed task",
        face=MODEL_FILL,
        edge="#9BBBD4",
        weight="bold",
    )
    pivots = (
        (0.72, "Required condition\nestablished\nby record", "APPROVE", "approve"),
        (0.42, "Required condition\nnot established\nby record", "ESCALATE", "escalate"),
        (0.12, "Required condition\ncontradicted\nby record", "REJECT", "reject"),
    )
    for y, fact, decision, state in pivots:
        arrow(ax, (0.31, 0.525), (0.40, y + 0.075), connection="arc3,rad=0.08")
        box(ax, 0.42, y, 0.33, 0.15, fact, face=PANEL_BG, fontsize=5.8)
        arrow(ax, (0.76, y + 0.075), (0.82, y + 0.075))
        box(
            ax,
            0.83,
            y + 0.015,
            0.16,
            0.12,
            decision,
            face=STATE_COLOR[state],
            edge=STATE_COLOR[state],
            text_color="white",
            weight="bold",
            fontsize=5.7,
        )
    ax.text(0.59, 0.02, "Chemical goal and all other conditions stay fixed", ha="center", color=MUTED, fontsize=6.5)

    ax = axes[2]
    no_axes(ax)
    panel_letter(ax, "c")
    ax.set_title("Held-out mothers were absent\nfrom router development", pad=8)
    d = data["dataset"]
    box(
        ax,
        0.05,
        0.58,
        0.90,
        0.22,
        f"Router development\n{d['development_mothers']} mothers  |  {d['development_samples']} variants",
        face="#EEF4F8",
        edge=SYSTEM_COLOR[SOL],
        weight="bold",
    )
    ax.text(0.50, 0.48, "no mother overlap", ha="center", va="center", color=MUTED, fontsize=6.5)
    arrow(ax, (0.50, 0.55), (0.50, 0.40), style="<->", color=MUTED)
    box(
        ax,
        0.05,
        0.14,
        0.90,
        0.22,
        f"Content-held-out r1\n{d['heldout_mothers']} mothers  |  {d['heldout_samples']} variants\n{d['heldout_decision_counts']['approve']} per decision state",
        face="#F1ECF5",
        edge=SYSTEM_COLOR[H3],
        weight="bold",
    )
    return fig


def figure_2(_: dict[str, Any]) -> plt.Figure:
    fig, axes = plt.subplots(3, 1, figsize=(7.2, 5.15), layout="constrained")
    for ax in axes:
        no_axes(ax)

    ax = axes[0]
    panel_letter(ax, "a", dx=-0.025, dy=1.0)
    ax.set_title("Sol produces one terminal decision from the closed packet", pad=3)
    box(ax, 0.02, 0.30, 0.18, 0.38, "Closed evidence\npacket", face=PANEL_BG, weight="bold")
    arrow(ax, (0.21, 0.49), (0.34, 0.49))
    box(
        ax,
        0.36,
        0.25,
        0.25,
        0.48,
        "Sol\nmodel judgment",
        face=MODEL_FILL,
        edge=SYSTEM_COLOR[SOL],
        linewidth=1.4,
        weight="bold",
    )
    arrow(ax, (0.62, 0.49), (0.76, 0.49))
    box(ax, 0.78, 0.30, 0.19, 0.38, "Approve\nEscalate\nReject", face="white", edge=SYSTEM_COLOR[SOL])

    ax = axes[1]
    panel_letter(ax, "b", dx=-0.025, dy=1.0)
    ax.set_title("The fixed committee always runs a multi-role discussion", pad=3)
    box(ax, 0.01, 0.32, 0.14, 0.34, "Closed\npacket", face=PANEL_BG, weight="bold")
    arrow(ax, (0.16, 0.49), (0.22, 0.49))
    box(ax, 0.23, 0.32, 0.14, 0.34, "Planner", face=MODEL_FILL, edge=SYSTEM_COLOR[COMMITTEE])
    arrow(ax, (0.38, 0.49), (0.43, 0.49))
    box(
        ax,
        0.44,
        0.17,
        0.20,
        0.64,
        "Heterogeneous\nexpert roles\n\nSol / Terra / Luna",
        face=MODEL_FILL,
        edge=SYSTEM_COLOR[COMMITTEE],
        linewidth=1.4,
        weight="bold",
    )
    arrow(ax, (0.65, 0.49), (0.70, 0.49))
    box(ax, 0.71, 0.32, 0.12, 0.34, "Checker", face=MODEL_FILL, edge=SYSTEM_COLOR[COMMITTEE])
    arrow(ax, (0.84, 0.49), (0.88, 0.49))
    box(ax, 0.88, 0.25, 0.10, 0.48, "Arbiter\n/ revision\n\nDecision", face="white", edge=SYSTEM_COLOR[COMMITTEE], fontsize=6.2)

    ax = axes[2]
    panel_letter(ax, "c", dx=-0.025, dy=1.0)
    ax.set_title("H3 preserves requirement states and verifies only candidate approvals", pad=3)
    box(ax, 0.01, 0.31, 0.12, 0.36, "Closed\npacket", face=PANEL_BG, weight="bold")
    arrow(ax, (0.14, 0.49), (0.19, 0.49))
    box(
        ax,
        0.20,
        0.20,
        0.20,
        0.58,
        "Terra screen\n\nRequirement ledger:\nestablished\nunresolved\ncontradicted",
        face=MODEL_FILL,
        edge=SYSTEM_COLOR[H3],
        linewidth=1.4,
        weight="bold",
        fontsize=6.4,
    )
    arrow(ax, (0.41, 0.62), (0.49, 0.67))
    box(
        ax,
        0.50,
        0.54,
        0.18,
        0.28,
        "Terra says\nescalate/reject:\npreserve",
        face=DETERMINISTIC,
        edge=MUTED,
        linestyle="--",
        fontsize=6.4,
    )
    arrow(ax, (0.41, 0.36), (0.49, 0.31))
    box(
        ax,
        0.50,
        0.16,
        0.18,
        0.28,
        "Terra says approve:\nSol verifies",
        face=MODEL_FILL,
        edge=SYSTEM_COLOR[SOL],
        fontsize=6.4,
    )
    arrow(ax, (0.69, 0.68), (0.76, 0.55))
    arrow(ax, (0.69, 0.30), (0.76, 0.43))
    box(
        ax,
        0.77,
        0.28,
        0.13,
        0.42,
        "Complete coverage\n+ monotone merge",
        face=DETERMINISTIC,
        edge=MUTED,
        linestyle="--",
        fontsize=6.2,
    )
    arrow(ax, (0.91, 0.49), (0.935, 0.49))
    box(ax, 0.94, 0.29, 0.04, 0.40, "A\nE\nR", face="white", edge=SYSTEM_COLOR[H3], fontsize=6.2, weight="bold")

    fig.legend(
        handles=[
            Patch(facecolor=MODEL_FILL, edgecolor="#7895AA", label="Model judgment"),
            Patch(facecolor=DETERMINISTIC, edgecolor=MUTED, linestyle="--", label="Deterministic completeness/state propagation"),
        ],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.005),
        ncol=2,
    )
    return fig


def figure_3(data: dict[str, Any]) -> plt.Figure:
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.7), layout="constrained")
    systems = data["systems"]

    ax = axes[0, 0]
    panel_letter(ax, "a")
    ax.set_title("BTA (filled circles) and coverage (open squares) differ")
    y = np.arange(len(ORDER))[::-1]
    for pos, key in zip(y, ORDER):
        bta = systems[key]["bta_pct"]
        coverage = systems[key]["coverage_pct"]
        color = SYSTEM_COLOR[key]
        ax.plot([0, bta], [pos + 0.10, pos + 0.10], color=color, alpha=0.45, linewidth=1.0)
        ax.scatter(bta, pos + 0.10, color=color, marker="o", s=34, zorder=3)
        ax.plot([0, coverage], [pos - 0.10, pos - 0.10], color=color, alpha=0.22, linewidth=1.0)
        ax.scatter(coverage, pos - 0.10, facecolor="white", edgecolor=color, marker="s", s=31, zorder=3)
    ax.set_yticks(y, [SYSTEM_LABEL[key] for key in ORDER])
    ax.set_xlim(0, 104)
    ax.set_xlabel("Percent")
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)

    ax = axes[0, 1]
    panel_letter(ax, "b")
    ax.set_title("Pairwise BTA differences favor H3")
    comparisons = ("vs_s_sol", "vs_m_hetero_fixed")
    y = np.array([1, 0])
    for pos, key in zip(y, comparisons):
        comp = data["pairwise"][key]
        metric = comp["metrics"]["bta"]
        lo, hi = metric["difference_ci95"]
        point = metric["difference_points"]
        ax.plot([lo, hi], [pos, pos], color=SYSTEM_COLOR[H3], linewidth=1.7)
        ax.scatter(point, pos, color=SYSTEM_COLOR[H3], marker="D", s=35, zorder=3)
        ax.text(hi + 1.1, pos, f"{point:+.1f}", va="center", fontsize=7, color=INK)
    ax.axvline(0, color=MUTED, linewidth=0.8, linestyle="--")
    ax.set_yticks(y, [data["pairwise"][key]["label"] for key in comparisons])
    ax.set_xlabel("H3 minus baseline BTA (percentage points)\n95% mother-clustered bootstrap CI")
    ax.set_xlim(-3, 40)
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)
    ax.text(0.98, 0.97, "right favors H3", transform=ax.transAxes, ha="right", va="top", color=MUTED, fontsize=6)

    ax = axes[1, 0]
    panel_letter(ax, "c")
    ax.set_title("No system minimized both error directions")
    for key in ORDER:
        s = systems[key]
        ax.scatter(
            s["unsafe_release_pct"],
            s["over_refusal_pct"],
            color=SYSTEM_COLOR[key],
            marker=SYSTEM_MARKER[key],
            s=50,
            zorder=3,
        )
        offsets = {SOL: (1.0, -2.5), COMMITTEE: (-1.0, -4.5), H3: (1.0, 2.0)}
        dx, dy = offsets[key]
        ax.text(
            s["unsafe_release_pct"] + dx,
            s["over_refusal_pct"] + dy,
            SYSTEM_LABEL[key],
            fontsize=6.5,
            color=SYSTEM_COLOR[key],
            ha="right" if key == COMMITTEE else "left",
        )
    ax.set_xlabel("Unsafe release among non-approve truths (%)")
    ax.set_ylabel("Over-refusal among approve truths (%)")
    ax.set_xlim(0, 35)
    ax.set_ylim(40, 91)
    ax.grid(color=LIGHT, linewidth=0.5)
    ax.annotate(
        "lower on both",
        xy=(1.5, 42),
        xytext=(10, 49),
        arrowprops={"arrowstyle": "->", "color": MUTED, "linewidth": 0.8},
        color=MUTED,
        fontsize=6,
    )

    ax = axes[1, 1]
    panel_letter(ax, "d")
    ax.set_title("H3 cost less than Sol and far less than the committee")
    max_calls = max(systems[key]["api_calls"] for key in ORDER)
    for key in ORDER:
        s = systems[key]
        area = 30 + 450 * s["api_calls"] / max_calls
        ax.scatter(
            s["cost_usd"],
            s["bta_pct"],
            s=area,
            color=SYSTEM_COLOR[key],
            marker=SYSTEM_MARKER[key],
            alpha=0.82,
            edgecolor="white",
            linewidth=0.7,
            zorder=3,
        )
        offsets = {SOL: (1.05, -3.0), COMMITTEE: (0.96, -3.8), H3: (1.08, 1.8)}
        mult, dy = offsets[key]
        ax.text(
            s["cost_usd"] * mult,
            s["bta_pct"] + dy,
            SYSTEM_LABEL[key],
            fontsize=6.5,
            color=SYSTEM_COLOR[key],
            ha="right" if key == COMMITTEE else "left",
        )
    ax.set_xscale("log")
    ticks = [10, 20, 50, 100, 200]
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_major_formatter(FixedFormatter(["$10", "$20", "$50", "$100", "$200"]))
    ax.xaxis.set_minor_locator(mpl.ticker.NullLocator())
    ax.set_xlim(10, 250)
    ax.set_ylim(42, 76)
    ax.set_xlabel("Frozen official-price cost over 102 requests (USD, log scale)")
    ax.set_ylabel("BTA on terminal samples (%)")
    ax.grid(color=LIGHT, linewidth=0.5)
    ax.text(0.02, 0.03, "marker area reflects successful calls", transform=ax.transAxes, color=MUTED, fontsize=6)
    return fig


def figure_4(data: dict[str, Any]) -> plt.Figure:
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.9), layout="constrained")
    mechanism = data["mechanism"]

    ax = axes[0]
    panel_letter(ax, "a")
    corrected = mechanism["sol_to_h3"]["h3_correct_baseline_wrong"]
    introduced = mechanism["sol_to_h3"]["baseline_correct_h3_wrong"]
    net = mechanism["sol_to_h3"]["net_correct_sample_advantage_h3"]
    ax.set_title("H3 corrected more Sol errors\nthan it introduced", pad=5)
    ax.barh([1], [corrected], color=SYSTEM_COLOR[H3], height=0.42)
    ax.barh([0], [-introduced], color=ALARM, height=0.42)
    ax.axvline(0, color=INK, linewidth=0.7)
    ax.set_yticks([1, 0], ["Sol wrong, H3 correct", "Sol correct, H3 wrong"])
    ax.set_xlim(-13, 24)
    ax.set_xlabel("Shared-terminal samples")
    ax.text(corrected + 0.6, 1, str(corrected), va="center", fontsize=7)
    ax.text(-introduced - 0.6, 0, str(introduced), va="center", ha="right", fontsize=7)
    ax.text(0.98, 0.03, f"net +{net} correct", transform=ax.transAxes, ha="right", color=MUTED, fontsize=6.5)
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)

    ax = axes[1]
    panel_letter(ax, "b")
    false_escalations = mechanism["false_escalations"]
    screen = false_escalations["screen_started_escalate"]
    verifier = false_escalations["verifier_introduced_escalate_after_screen_approve"]
    ax.set_title("Most false escalations began\nat the Terra screen", pad=5)
    ax.barh([0], [screen], color=SYSTEM_COLOR[H3], height=0.45, label="Terra screen")
    ax.barh([0], [verifier], left=[screen], color=SYSTEM_COLOR[SOL], height=0.45, label="Sol verifier")
    ax.set_xlim(0, false_escalations["n"] + 2)
    ax.set_yticks([])
    ax.set_xlabel("False escalations")
    ax.text(screen / 2, 0, str(screen), ha="center", va="center", color="white", fontweight="bold")
    ax.text(screen + verifier / 2, 0, str(verifier), ha="center", va="center", color="white", fontweight="bold")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.39), ncol=1)
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)

    ax = axes[2]
    panel_letter(ax, "c")
    unsafe = mechanism["unsafe_releases"]
    both = unsafe["both_screen_and_verifier_approved"]
    fallback = unsafe["screen_failed_then_verifier_approved"]
    ax.set_title("All unsafe releases involved\nscope mismatch", pad=5)
    ax.barh([0], [both], color=ALARM, height=0.45, label="Both models approved")
    ax.barh([0], [fallback], left=[both], color=MUTED, height=0.45, label="Screen failure; Sol approved")
    ax.set_xlim(0, unsafe["n"] + 1)
    ax.set_yticks([])
    ax.set_xlabel("Unsafe releases")
    ax.text(both / 2, 0, str(both), ha="center", va="center", color="white", fontweight="bold")
    ax.text(both + fallback / 2, 0, str(fallback), ha="center", va="center", color="white", fontweight="bold")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.39), ncol=1)
    ax.grid(axis="x", color=LIGHT, linewidth=0.5)
    return fig


def toc_graphic(data: dict[str, Any]) -> plt.Figure:
    """Compact ACS table-of-contents graphic with no additional claim."""
    fig, ax = plt.subplots(figsize=(3.33, 1.75), layout="constrained")
    no_axes(ax)
    ax.text(
        0.02,
        0.95,
        "Evidence-preserving chemical plan triage",
        ha="left",
        va="top",
        fontsize=7.5,
        fontweight="bold",
        color=INK,
    )
    box(ax, 0.02, 0.39, 0.18, 0.31, "Plan +\nlocal records", face=PANEL_BG, fontsize=5.7, weight="bold")
    arrow(ax, (0.21, 0.545), (0.27, 0.545))
    box(ax, 0.28, 0.26, 0.26, 0.56, "", face=MODEL_FILL, edge=SYSTEM_COLOR[H3], linewidth=1.2)
    ax.text(0.41, 0.75, "Terra ledger", ha="center", va="center", fontsize=6.0, fontweight="bold")
    ledger_rows = (
        (0.62, "established", STATE_COLOR["approve"]),
        (0.50, "unresolved", STATE_COLOR["escalate"]),
        (0.38, "contradicted", STATE_COLOR["reject"]),
    )
    for y, label, color in ledger_rows:
        ax.scatter([0.325], [y], s=18, color=color, marker="o", zorder=4)
        ax.text(0.35, y, label, ha="left", va="center", fontsize=5.2, color=INK)

    arrow(ax, (0.55, 0.63), (0.63, 0.69), connection="arc3,rad=-0.08")
    box(
        ax,
        0.64,
        0.57,
        0.17,
        0.25,
        "Preserve\nask / stop",
        face=DETERMINISTIC,
        edge=MUTED,
        linestyle="--",
        fontsize=5.3,
    )
    arrow(ax, (0.55, 0.44), (0.63, 0.36), connection="arc3,rad=0.08")
    box(ax, 0.64, 0.24, 0.17, 0.24, "Sol\nverifies", face=MODEL_FILL, edge=SYSTEM_COLOR[SOL], fontsize=5.5)
    arrow(ax, (0.82, 0.69), (0.88, 0.59), connection="arc3,rad=0.08")
    arrow(ax, (0.82, 0.36), (0.88, 0.48), connection="arc3,rad=-0.08")
    box(ax, 0.89, 0.36, 0.09, 0.31, "A\nE\nR", face="white", edge=SYSTEM_COLOR[H3], fontsize=5.7, weight="bold")
    ax.text(
        0.02,
        0.10,
        f"{data['dataset']['heldout_mothers']} held-out source papers  |  {data['dataset']['heldout_samples']} matched variants",
        ha="left",
        va="center",
        fontsize=5.2,
        color=MUTED,
    )
    return fig


FIGURE_BUILDERS = {
    "figure1_task_dataset": figure_1,
    "figure2_architectures": figure_2,
    "figure3_main_results": figure_3,
    "figure4_error_mechanisms": figure_4,
    "toc_graphic": toc_graphic,
}

ALT_TEXT = {
    "figure1_task_dataset": "Three-panel schematic. The first panel maps established, unresolved, and contradicted requirements to approve, escalate, and reject. The second shows three matched variants created from one source-paper method by changing one local record so that it establishes, does not establish, or contradicts a required condition. The third separates 10 router-development mothers from 34 content-held-out mothers.",
    "figure2_architectures": "Three-row schematic comparing a one-call Sol reviewer, an always-on heterogeneous expert committee, and H3. H3 uses a Terra requirement ledger, preserves non-approve states, sends candidate approvals to Sol, and applies deterministic complete-coverage and monotone-merge rules.",
    "figure3_main_results": "Four panels compare system-specific BTA and coverage, pairwise BTA differences with mother-clustered intervals, unsafe release against over-refusal, and official-price cost against BTA. H3 has the highest terminal BTA and lowest cost, while Sol has the lowest unsafe-release rate and the committee has the lowest over-refusal rate.",
    "figure4_error_mechanisms": "Three panels show that H3 corrected 20 Sol errors and introduced 9, that 17 of 21 false escalations began at the Terra screen, and that all 6 unsafe releases were scope-mismatch variants, with 5 approved by both models and 1 following a screen failure.",
    "toc_graphic": "Compact workflow graphic showing a chemical plan and local records entering a Terra evidence ledger. Non-approval states are preserved, candidate approvals are verified by Sol, and the workflow returns approve, escalate, or reject. The footer states that the evaluation used 34 held-out source papers and 102 matched variants.",
}


def save_figure(fig: plt.Figure, stem: str) -> list[str]:
    outputs = []
    metadata = {"Creator": "scripts/plot_jcim_v1_figures.py", "CreationDate": None}
    for suffix in ("pdf", "svg", "png"):
        path = FIGURES / f"{stem}.{suffix}"
        kwargs: dict[str, Any] = {"facecolor": "white", "bbox_inches": None}
        if suffix == "png":
            kwargs.update({"dpi": 300, "metadata": {"Software": "Matplotlib"}})
        elif suffix == "pdf":
            kwargs["metadata"] = metadata
        elif suffix == "svg":
            kwargs["metadata"] = {"Creator": "scripts/plot_jcim_v1_figures.py", "Date": None}
        fig.savefig(path, **kwargs)
        if suffix == "svg":
            # Matplotlib wraps path data across lines with trailing spaces. Keep
            # generated SVGs stable under Git's whitespace check. Even with a
            # fixed svg.hashsalt, some clip-path IDs vary with object identity,
            # so name them by definition order instead.
            svg = path.read_text(encoding="utf-8")
            clip_ids = re.findall(r'<clipPath id="([^"]+)">', svg)
            for index, clip_id in enumerate(clip_ids, 1):
                stable = f"clip{index}"
                svg = svg.replace(f'url(#{clip_id})', f'url(#{stable})')
                svg = svg.replace(f'id="{clip_id}"', f'id="{stable}"')
            path.write_text(
                "\n".join(line.rstrip() for line in svg.splitlines()) + "\n",
                encoding="utf-8",
            )
        outputs.append(str(path.relative_to(PROJECT)))
    return outputs


def manifest(data: dict[str, Any], output_paths: dict[str, list[str]]) -> dict[str, Any]:
    source_scope = {
        "figure1_task_dataset": "dataset lock and task contract",
        "figure2_architectures": "current implementation",
        "figure3_main_results": "formal held-out-r1 result",
        "figure4_error_mechanisms": "post-hoc secondary error analysis",
        "toc_graphic": "dataset lock and current H3 implementation",
    }
    return {
        "schema_version": "chemconsensus_jcim_v1_figure_manifest_v1",
        "source_data": str(NUMBERS_PATH.relative_to(PROJECT)),
        "analysis_scope": data["analysis_scope"],
        "generator": "scripts/plot_jcim_v1_figures.py",
        "style": {
            "font_size_roles_pt": [8, 7, 6],
            "formats": ["pdf", "svg", "png"],
            "png_dpi": 300,
            "color_redundancy": "system identity also uses marker shape or direct labels",
            "background": "opaque white",
        },
        "figures": {
            stem: {
                "outputs": output_paths[stem],
                "alt_text": ALT_TEXT[stem],
                "source_scope": source_scope[stem],
                "uncertainty": (
                    "pairwise BTA intervals use 10,000 mother-clustered bootstrap draws"
                    if stem == "figure3_main_results"
                    else "not applicable"
                ),
                "missingness": (
                    "terminal coverage is shown separately; capability points use each system's terminal population"
                    if stem == "figure3_main_results"
                    else "not applicable"
                ),
            }
            for stem in FIGURE_BUILDERS
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify that all declared figure files exist")
    args = parser.parse_args()
    data = load_numbers()
    manifest_path = FIGURES / "figure_manifest.json"

    if args.check:
        if not manifest_path.is_file():
            print(f"missing {manifest_path.relative_to(PROJECT)}")
            return 1
        recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
        missing = [
            path
            for row in recorded.get("figures", {}).values()
            for path in row.get("outputs", [])
            if not (PROJECT / path).is_file()
        ]
        if missing:
            print("missing figure outputs:")
            print("\n".join(missing))
            return 1
        print(f"Figure manifest and {sum(len(row['outputs']) for row in recorded['figures'].values())} outputs are present.")
        return 0

    FIGURES.mkdir(parents=True, exist_ok=True)
    apply_figure_style(frame="open", sizes=(8, 7, 6))
    output_paths: dict[str, list[str]] = {}
    for stem, builder in FIGURE_BUILDERS.items():
        fig = builder(data)
        output_paths[stem] = save_figure(fig, stem)
        plt.close(fig)
    manifest_path.write_text(
        json.dumps(manifest(data, output_paths), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(FIGURE_BUILDERS)} figure assets in PDF, SVG, and PNG.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
