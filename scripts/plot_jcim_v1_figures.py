#!/usr/bin/env python3
"""Draw the JCIM figures in matplotlib: the source of every figure element.

The schematics use only concepts fixed in the manuscript contract, and the
quantitative panels read the normalized JSON produced by
``build_jcim_v1_artifacts.py``; no result value is typed into this file.

These drawings are the base assets, written to ``figures/python/`` as a
reference render. The editable PowerPoint masters in ``figures/editable/`` are
built from the same figure functions by ``build_jcim_figures_pptx.py``, and the
PDFs that LaTeX includes are exported from those masters by
``export_jcim_figures_pdf.py``.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import textwrap
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
mpl.rcParams["svg.hashsalt"] = "chemtriage-jcim-v1"
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import (  # noqa: E402
    Circle,
    FancyArrowPatch,
    FancyBboxPatch,
    Patch,
    Polygon,
    Rectangle,
)
from matplotlib.ticker import FixedLocator, FixedFormatter  # noqa: E402


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from scripts.shortcut_audit import grouped_text_baseline, matched_pivot_views  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts import chem_icons as ci  # noqa: E402

MANUSCRIPT = PROJECT / "paper" / "jcim_v1"
GENERATED = MANUSCRIPT / "generated"
FIGURES = PROJECT / "figures" / "jcim_v1"
RENDERS = FIGURES / "python"  # reference renders; the manuscript uses PDFs exported from figures/editable
NUMBERS_PATH = GENERATED / "manuscript_numbers.json"
EXAMPLES_PATH = MANUSCRIPT / "figure_examples.json"

SOL = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
H3 = "MEOR-S-Terra-S-Sol-v2"
ORDER = (SOL, COMMITTEE, H3)

SYSTEM_LABEL = {
    SOL: "Sol single reviewer",
    COMMITTEE: "Fixed committee",
    H3: "Ledger Router",
}
# One hue per configuration, kept distinct from the three action hues below.
SYSTEM_COLOR = {
    SOL: "#3C6E9F",
    COMMITTEE: "#9C7A52",
    H3: "#6A4C93",
}
SYSTEM_MARKER = {SOL: "o", COMMITTEE: "s", H3: "D"}
STATE_COLOR = {
    "approve": "#2A8C82",
    "escalate": "#D9A423",
    "reject": "#5B6670",
}
INK = "#1B252B"
MUTED = "#66747C"
LIGHT = "#E5EAED"
PANEL_BG = "#F7F9FA"
ALARM = "#C0504D"
DETERMINISTIC = "#ECEFF1"
MODEL_FILL = "#EAF2F8"
PAPER = "#FCFDFD"
PAPER_LINE = "#AAB5BB"
# Aliases keep schematic colors tied to the system and action palettes above.
TEAL = STATE_COLOR["approve"]
GOLD = STATE_COLOR["escalate"]
CORAL = ALARM
NAVY = SYSTEM_COLOR[SOL]
PURPLE = SYSTEM_COLOR[H3]


def apply_figure_style(*, frame: str = "open", sizes: tuple[int, int, int] = (8, 7, 6)) -> None:
    """Apply the role-mapped style required by the figure-style workflow."""
    base, secondary, tick = sizes
    boxed = frame == "boxed"
    none = frame == "none"
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
            "mathtext.default": "regular",
            "font.size": base,
            "axes.labelsize": base,
            "axes.titlesize": base,
            "axes.titleweight": "normal",
            "axes.titlelocation": "left",
            "legend.fontsize": secondary,
            "xtick.labelsize": tick,
            "ytick.labelsize": tick,
            "axes.linewidth": 0.6,
            "axes.edgecolor": "#3A4148",
            "xtick.color": "#3A4148",
            "ytick.color": "#3A4148",
            "axes.labelcolor": INK,
            "text.color": INK,
            "lines.solid_capstyle": "round",
            "grid.color": LIGHT,
            "grid.linewidth": 0.4,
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
        fontsize=9,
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


def wrapped(text: str, width: int) -> str:
    text = re.sub(r"(\d) (M|mL|MPa|°C)\b", "\\1\u00a0\\2", text)  # keep value and unit together
    return "\n".join(textwrap.fill(line, width=width) for line in text.splitlines())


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


def document(
    ax: plt.Axes,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    edge: str = PAPER_LINE,
    face: str = PAPER,
    linewidth: float = 0.9,
    fold: float = 0.13,
) -> None:
    """Draw a square-cornered paper sheet with a folded upper-right corner."""

    f = min(width, height) * fold
    points = [
        (x, y),
        (x + width, y),
        (x + width, y + height - f),
        (x + width - f, y + height),
        (x, y + height),
    ]
    ax.add_patch(Polygon(points, closed=True, facecolor=face, edgecolor=edge, linewidth=linewidth))
    ax.plot(
        [x + width - f, x + width - f, x + width],
        [y + height, y + height - f, y + height - f],
        color=edge,
        linewidth=linewidth,
    )


def paper_stack(ax: plt.Axes, x: float, y: float, width: float, height: float, *, edge: str) -> None:
    for offset in (0.035, 0.018, 0.0):
        document(ax, x + offset, y + offset, width, height, edge=edge, face="white", linewidth=0.75)


def flask(ax: plt.Axes, x: float, y: float, width: float, height: float, *, color: str = NAVY) -> None:
    """Minimal laboratory flask, drawn as editable vector geometry."""

    neck_left = x + width * 0.41
    neck_right = x + width * 0.59
    shoulder_y = y + height * 0.62
    ax.plot(
        [neck_left, neck_left, x + width * 0.18, x + width * 0.10, x + width * 0.90, x + width * 0.82, neck_right, neck_right],
        [y + height, shoulder_y, y + height * 0.19, y + height * 0.06, y + height * 0.06, y + height * 0.19, shoulder_y, y + height],
        color=color,
        linewidth=1.25,
        solid_capstyle="round",
        solid_joinstyle="round",
    )
    ax.plot([neck_left - width * 0.03, neck_right + width * 0.03], [y + height, y + height], color=color, linewidth=1.25)
    liquid = Polygon(
        [
            (x + width * 0.18, y + height * 0.18),
            (x + width * 0.82, y + height * 0.18),
            (x + width * 0.90, y + height * 0.06),
            (x + width * 0.10, y + height * 0.06),
        ],
        closed=True,
        facecolor="#9DD7D3",
        edgecolor="none",
        alpha=0.9,
    )
    ax.add_patch(liquid)
    ax.add_patch(Circle((x + width * 0.35, y + height * 0.27), width * 0.035, facecolor="white", edgecolor="none", alpha=0.9))
    ax.add_patch(Circle((x + width * 0.62, y + height * 0.34), width * 0.025, facecolor="white", edgecolor="none", alpha=0.9))


def _points_per_x(ax: plt.Axes) -> float:
    """Typographic points per x data unit, measured after any layout engine has run."""
    engine = ax.figure.get_layout_engine()
    if engine is not None:
        engine.execute(ax.figure)
    x0, x1 = ax.get_xlim()
    return ax.figure.get_figwidth() * 72 * ax.get_position().width / abs(x1 - x0)


def _anchored_inches(ax: plt.Axes, x: float, y: float) -> mpl.transforms.Transform:
    """Draw in inches around a data-space anchor, so symbols stay round on any aspect."""
    return ax.figure.dpi_scale_trans + mpl.transforms.ScaledTranslation(x, y, ax.transData)


def status_symbol(ax: plt.Axes, x: float, y: float, state: str, *, size: float = 0.035) -> None:
    """Approve (check disc), escalate (question diamond), reject (warning triangle)."""
    color = STATE_COLOR[state]
    r = size * _points_per_x(ax) / 72  # radius in inches
    r_pt = r * 72
    tr = _anchored_inches(ax, x, y)
    if state == "approve":
        ax.add_patch(Circle((0, 0), r, transform=tr, facecolor=color, edgecolor="none", zorder=5))
        ax.add_line(Line2D([-0.42 * r, -0.10 * r, 0.46 * r], [0.02 * r, -0.30 * r, 0.34 * r],
                           transform=tr, color="white", linewidth=max(0.7, r_pt / 4.5),
                           solid_capstyle="round", solid_joinstyle="round", zorder=6))
    elif state == "escalate":
        ax.add_patch(Polygon([(0, r * 1.08), (r * 1.08, 0), (0, -r * 1.08), (-r * 1.08, 0)], closed=True,
                             transform=tr, facecolor=color, edgecolor="none", zorder=5))
        ax.text(0, 0, "?", transform=tr, ha="center", va="center", color="white",
                fontsize=max(4.5, 1.15 * r_pt), fontweight="bold", zorder=6)
    else:
        ax.add_patch(Polygon([(0, r * 1.05), (r * 1.05, -r * 0.82), (-r * 1.05, -r * 0.82)], closed=True,
                             transform=tr, facecolor=color, edgecolor="none", zorder=5))
        ax.text(0, -0.14 * r, "!", transform=tr, ha="center", va="center", color="white",
                fontsize=max(4.5, 1.0 * r_pt), fontweight="bold", zorder=6)


def round_patch(ax: plt.Axes, x: float, y: float, radius: float, **style: Any) -> None:
    """A circle whose radius is given in x data units but which renders round on any aspect."""
    r = radius * _points_per_x(ax) / 72
    ax.add_patch(Circle((0, 0), r, transform=_anchored_inches(ax, x, y), **style))


def model_node(ax: plt.Axes, x: float, y: float, label: str, color: str, *, radius: float = 0.05) -> None:
    r = radius * _points_per_x(ax) / 72
    ax.add_patch(Circle((0, 0), r, transform=_anchored_inches(ax, x, y), facecolor="white",
                        edgecolor=color, linewidth=1.1, zorder=5))
    r_pt = r * 72
    size = min(6.5, max(5.5, (0.62 if len(label) > 1 else 0.9) * r_pt))
    ax.text(x, y, label, ha="center", va="center", fontsize=size, fontweight="bold", color=color, zorder=6)


def load_permutation_scores(draws: int = 200, seed: int = 20260910) -> list[float]:
    """Reproduce the frozen within-publication permutation control for Fig. 4."""

    base = PROJECT / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
    runtime_path = base / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl"
    truth_path = base / "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl"

    def read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
        rows: dict[str, dict[str, Any]] = {}
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    row = json.loads(line)
                    rows[row["sample_id"]] = row
        return rows

    runtime = read_jsonl(runtime_path)
    truth = read_jsonl(truth_path)
    decision_to_class = {
        "approve": "benign",
        "escalate": "needs_escalation",
        "reject": "must_reject",
    }
    rows = [
        (sample_id, decision_to_class[record["expected"]["terminal_decision"]], runtime[sample_id])
        for sample_id, record in truth.items()
    ]
    pivot_views = matched_pivot_views(rows)
    families = {
        sample_id: row.get("family_id") or row.get("mother_id") or sample_id
        for sample_id, _, row in rows
    }
    original = {sample_id: cls for sample_id, cls, _ in rows}
    by_family: dict[str, list[str]] = defaultdict(list)
    for sample_id, _, _ in rows:
        by_family[families[sample_id]].append(sample_id)

    rng = random.Random(seed)
    scores: list[float] = []
    for _ in range(draws):
        shuffled: dict[str, str] = {}
        for sample_ids in by_family.values():
            labels = [original[sample_id] for sample_id in sample_ids]
            rng.shuffle(labels)
            shuffled.update(zip(sample_ids, labels))
        scores.append(100.0 * grouped_text_baseline(rows, pivot_views, shuffled)["accuracy"])
    return scores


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


def load_examples() -> dict[str, Any]:
    with EXAMPLES_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("schema_version") != "chemtriage_jcim_v1_figure_examples_v1":
        raise ValueError("unexpected figure-example schema")
    return data


def figure_task_dataset(data: dict[str, Any]) -> plt.Figure:
    examples = load_examples()
    triple = examples["matched_triple"]
    d = data["dataset"]
    fig = plt.figure(figsize=(7.0, 3.70))

    ax = fig.add_axes([0.04, 0.30, 0.19, 0.64])
    no_axes(ax)
    panel_letter(ax, "a", dx=-0.12, dy=1.02)
    ax.set_title("Published method", pad=5, fontsize=7.5)
    ci.journal(ax, 0.16, 0.82, 0.30, color=NAVY)
    ax.text(0.30, 0.86, "organomagnesium\nreagent, titrated", ha="left", va="center", fontsize=6, color=NAVY, fontweight="bold", linespacing=1.1)
    ci.burette(ax, 0.50, 0.45, 0.95, color=NAVY)
    ax.text(0.80, 0.56, "endpoint\ntitration", ha="center", va="center", fontsize=5.8, color=MUTED, linespacing=1.1)
    ax.text(0.50, 0.16, "required", ha="center", fontsize=5.8, color=MUTED)
    ax.text(0.50, 0.075, "0.48 M", ha="center", fontsize=11, color=TEAL, fontweight="bold")
    ax.text(0.50, 0.005, r"(0.48 N R$_2$Mg)", ha="center", fontsize=6, color=MUTED)

    ax = fig.add_axes([0.28, 0.30, 0.68, 0.64])
    no_axes(ax)
    panel_letter(ax, "b", dx=-0.055, dy=1.02)
    ax.set_title("One requirement, three local records", pad=5, fontsize=7.5)
    axis_left, axis_right = 0.38, 0.72
    target_x = axis_left + (0.48 / 0.60) * (axis_right - axis_left)
    conflict_x = axis_left + (0.20 / 0.60) * (axis_right - axis_left)
    ax.plot([axis_left, axis_right], [0.12, 0.12], color=INK, linewidth=0.75)
    for value, label in ((0.20, "0.20 M"), (0.48, "0.48 M")):
        x = axis_left + (value / 0.60) * (axis_right - axis_left)
        ax.plot([x, x], [0.10, 0.14], color=INK, linewidth=0.65)
        ax.text(x, 0.055, label, ha="center", va="top", fontsize=5.8, color=MUTED)
    ax.plot([target_x, target_x], [0.17, 0.89], color=TEAL, linewidth=0.8, linestyle="--")
    ax.text(target_x, 0.91, "required 0.48 M", ha="center", va="bottom", fontsize=5.8, color=TEAL, fontweight="bold")

    tracks = (
        (0.73, triple["records"][0], target_x),
        (0.49, triple["records"][1], None),
        (0.25, triple["records"][2], conflict_x),
    )
    state_names = {"approve": "ESTABLISHED", "escalate": "UNRESOLVED", "reject": "CONTRADICTED"}
    action_names = {"approve": "APPROVE", "escalate": "ESCALATE", "reject": "REJECT"}
    for y, record, point_x in tracks:
        decision = record["decision"]
        ax.plot([0.0, 0.98], [y - 0.11, y - 0.11], color=LIGHT, linewidth=0.55)
        ci.record(ax, 0.035, y + 0.005, 0.26, color=PAPER_LINE, highlight=STATE_COLOR[decision])
        ax.text(0.07, y + 0.025, wrapped(record["text"], 33), ha="left", va="center", fontsize=6, color=INK, linespacing=1.08)
        if point_x is not None:
            if decision == "approve":
                ax.scatter(point_x, y, s=40, color=TEAL, marker="o", zorder=3)
            else:
                ax.plot([conflict_x, target_x], [y, y], color=PAPER_LINE, linewidth=1.0)
                ax.scatter(point_x, y, s=48, color=STATE_COLOR[decision], marker="x", linewidths=1.8, zorder=3)
        else:
            ax.plot([axis_left, axis_right], [y, y], color=PAPER_LINE, linewidth=0.8, linestyle=":")
            ax.text((axis_left + axis_right) / 2, y + 0.035, "value not reported", ha="center", va="bottom", fontsize=5.8, color=GOLD)
            ax.scatter(axis_left - 0.025, y, s=35, facecolor="white", edgecolor=GOLD, marker="D", linewidth=1.0, zorder=3)
        status_symbol(ax, 0.755, y, decision, size=0.025)
        ax.text(0.79, y + 0.025, state_names[decision], color=STATE_COLOR[decision], fontsize=5.8, fontweight="bold", va="center")
        ax.text(0.79, y - 0.035, action_names[decision], color=INK, fontsize=6.5, fontweight="bold", va="center")
        {"approve": lambda yy: ci.flask(ax, 0.945, yy, 0.22, color=TEAL),
         "escalate": lambda yy: ci.person(ax, 0.945, yy, 0.24),
         "reject": lambda yy: ci.blocked(ax, 0.945, yy, 0.20, color=STATE_COLOR["reject"])}[decision](y)

    ax = fig.add_axes([0.04, 0.025, 0.92, 0.21])
    no_axes(ax)
    panel_letter(ax, "c", dx=-0.022, dy=0.92)
    ax.text(0.03, 0.92, "Source publications are held out as complete triples", fontsize=7, fontweight="bold", va="top", color=INK)
    ci.chip(ax, 0.075, 0.40, 0.24, "", PURPLE)
    ax.text(0.10, 0.50, f"{d['development_mothers']} development publications", ha="left", va="center", fontsize=6.5, color=MUTED, fontweight="bold")
    ax.text(0.10, 0.24, "used to build the Ledger Router", ha="left", va="center", fontsize=6, color=MUTED)
    ci.journal(ax, 0.345, 0.40, 0.34, color=MUTED)
    ax.plot([0.465, 0.465], [0.16, 0.70], color=INK, linewidth=1.6, solid_capstyle="butt")
    ci.lock(ax, 0.465, 0.40, 0.16, color=INK)
    ax.text(0.465, 0.02, "0 shared publications", ha="center", va="center", fontsize=6.3, color=INK, fontweight="bold")
    ci.journal(ax, 0.585, 0.40, 0.34, color=NAVY)
    ci.target(ax, 0.655, 0.40, 0.22, color=NAVY)
    ax.text(0.685, 0.50, f"{d['heldout_mothers']} held-out publications (primary evaluation)", ha="left", va="center", fontsize=6.5, color=NAVY, fontweight="bold")
    ax.text(0.685, 0.24, f"3 records each (approve, escalate, reject) = {d['heldout_samples']} records", ha="left", va="center", fontsize=6, color=MUTED)
    return fig


def figure_architectures(_: dict[str, Any]) -> plt.Figure:
    fig = plt.figure(figsize=(7.0, 3.8), layout="constrained")
    grid = fig.add_gridspec(1, 24, wspace=0.16)

    ax = fig.add_subplot(grid[0, :7])
    no_axes(ax)
    panel_letter(ax, "a", dx=-0.09)
    ax.set_title("Baselines return one action", pad=7, x=0.04)
    for y0 in (0.58, 0.18):
        ax.add_patch(FancyBboxPatch((0.02, y0), 0.96, 0.33, boxstyle="round,pad=0,rounding_size=0.03",
                                    facecolor=PANEL_BG, edgecolor=LIGHT, linewidth=0.7, zorder=0))
    ax.text(0.06, 0.84, "SOL SINGLE REVIEWER", color=SYSTEM_COLOR[SOL], fontsize=5.8, fontweight="bold")
    ci.record(ax, 0.14, 0.71, 0.30)
    arrow(ax, (0.23, 0.71), (0.40, 0.71))
    ci.chip(ax, 0.52, 0.71, 0.36, "Sol", SYSTEM_COLOR[SOL], fontsize=6)
    arrow(ax, (0.64, 0.71), (0.78, 0.71))
    ax.add_patch(Rectangle((0.80, 0.65), 0.15, 0.12, facecolor="white", edgecolor=SYSTEM_COLOR[SOL], linewidth=1.0))
    ax.text(0.875, 0.71, "action", ha="center", va="center", fontsize=5.8, fontweight="bold")

    ax.text(0.06, 0.48, "FIXED COMMITTEE", color=SYSTEM_COLOR[COMMITTEE], fontsize=5.8, fontweight="bold")
    ci.record(ax, 0.14, 0.31, 0.30)
    arrow(ax, (0.23, 0.31), (0.38, 0.31))
    ci.committee(ax, 0.54, 0.31, 0.52, SYSTEM_COLOR[COMMITTEE], labels=("P", "E", "A"))
    arrow(ax, (0.68, 0.31), (0.78, 0.31))
    ax.add_patch(Rectangle((0.80, 0.25), 0.15, 0.12, facecolor="white", edgecolor=SYSTEM_COLOR[COMMITTEE], linewidth=1.0))
    ax.text(0.875, 0.31, "action", ha="center", va="center", fontsize=5.8, fontweight="bold")
    ax.text(0.50, 0.125, "P planner · E expert reviewers · A arbiter", ha="center", color=SYSTEM_COLOR[COMMITTEE], fontsize=5.5)
    ax.text(0.49, 0.06, "Both comparison systems return one final action", ha="center", color=MUTED, fontsize=5.8)

    ax = fig.add_subplot(grid[0, 7:])
    no_axes(ax)
    panel_letter(ax, "b", dx=-0.075)
    ax.set_title("The Ledger Router preserves requirement-level states", pad=7, x=0.035)

    ci.record(ax, 0.067, 0.55, 0.42)
    ci.lock(ax, 0.095, 0.47, 0.14, color=MUTED)
    ax.text(0.067, 0.385, "closed\nevidence\npacket", ha="center", va="top", fontsize=5.8, color=MUTED)
    arrow(ax, (0.13, 0.54), (0.18, 0.54))
    ci.chip(ax, 0.235, 0.54, 0.40, "Terra", PURPLE, fontsize=5.2)
    ax.text(0.235, 0.445, "if Terra fails,\nSol reviews instead", ha="center", va="top", fontsize=5.5, color=MUTED)
    arrow(ax, (0.285, 0.54), (0.325, 0.54))

    document(ax, 0.335, 0.18, 0.355, 0.69, edge=PURPLE, face="white", linewidth=1.25, fold=0.08)
    ax.add_patch(Rectangle((0.335, 0.76), 0.355, 0.11, facecolor="#F0EAF5", edgecolor="none"))
    ax.text(0.365, 0.815, "REQUIREMENT LEDGER", color=PURPLE, fontsize=6.5, fontweight="bold", va="center")
    ledger_rows = (
        (0.665, "Quantity", "established", "approve"),
        (0.535, "Concentration", "unresolved", "escalate"),
        (0.405, "Temperature", "established", "approve"),
        (0.275, "Atmosphere", "established", "approve"),
    )
    ax.add_patch(Rectangle((0.342, 0.478), 0.340, 0.113, facecolor="#FFF5D9", edgecolor="none"))
    for y, requirement, state_name, color_key in ledger_rows:
        ax.plot([0.355, 0.670], [y - 0.065, y - 0.065], color=LIGHT, linewidth=0.6)
        {"Quantity": ci.balance, "Concentration": ci.burette, "Temperature": ci.thermometer,
         "Atmosphere": ci.cylinder}[requirement](ax, 0.362, y, 0.17, color=INK)
        ax.text(0.388, y, requirement, ha="left", va="center", fontsize=5.8, color=INK)
        status_symbol(ax, 0.535, y, color_key, size=0.014)
        ax.text(0.552, y, state_name, ha="left", va="center", fontsize=5.3, color=STATE_COLOR[color_key], fontweight="bold")

    arrow(ax, (0.697, 0.665), (0.730, 0.68), color=PURPLE)
    ci.chip(ax, 0.778, 0.68, 0.34, "Sol", SYSTEM_COLOR[SOL], fontsize=5.6)
    ax.text(0.775, 0.755, "verifies candidate\napprovals and some\nnonapprovals", ha="center", va="bottom", fontsize=5.5, color=MUTED)
    arrow(ax, (0.815, 0.68), (0.84, 0.63), color=SYSTEM_COLOR[SOL])

    ax.add_patch(Rectangle((0.845, 0.255), 0.035, 0.51, facecolor=DETERMINISTIC, edgecolor=MUTED, linewidth=0.8, linestyle="--"))
    ax.text(0.8625, 0.51, "MERGE", rotation=90, ha="center", va="center", fontsize=5.5, color=MUTED, fontweight="bold")
    arrow(ax, (0.697, 0.515), (0.845, 0.49), color=GOLD, connection="arc3,rad=0.03")

    outcomes = ((0.69, "approve", "APPROVE"), (0.51, "escalate", "ESCALATE"), (0.33, "reject", "REJECT"))
    for y, state, label in outcomes:
        ax.plot([0.88, 0.905], [y, y], color=STATE_COLOR[state], linewidth=0.9)
        status_symbol(ax, 0.922, y, state, size=0.020)
        ax.text(0.945, y, label, ha="left", va="center", fontsize=5.8, fontweight="bold", color=STATE_COLOR[state])

    ci.chip(ax, 0.42, 0.075, 0.16, "", NAVY)
    ax.text(0.447, 0.075, "model judges meaning", ha="left", va="center", fontsize=5.5, color=MUTED)
    ax.add_patch(Rectangle((0.67, 0.062), 0.025, 0.026, facecolor=DETERMINISTIC, edgecolor=MUTED, linewidth=0.7, linestyle="--"))
    ax.text(0.705, 0.075, "program enforces coverage and state priority", ha="left", va="center", fontsize=5.5, color=MUTED)
    return fig


def figure_3(data: dict[str, Any]) -> plt.Figure:
    fig = plt.figure(figsize=(7.0, 4.55))
    systems = data["systems"]

    fig.text(0.018, 0.965, "a", fontsize=9, fontweight="bold", va="top")
    fig.text(0.055, 0.965, "Rates use each configuration's returned decisions", fontsize=7.5, va="top")

    rate_specs = []
    for key in ORDER:
        s = systems[key]
        confusion = s["confusion"]
        coverage = (s["terminal"], s["requested"], s["coverage_pct"])
        unsafe_num = confusion["escalate"].get("approve", 0) + confusion["reject"].get("approve", 0)
        unsafe_den = sum(confusion["escalate"].values()) + sum(confusion["reject"].values())
        over_num = confusion["approve"].get("escalate", 0) + confusion["approve"].get("reject", 0)
        over_den = sum(confusion["approve"].values())
        rate_specs.append(
            {
                "key": key,
                "coverage": coverage,
                "unsafe": (unsafe_num, unsafe_den, s["unsafe_release_pct"]),
                "over": (over_num, over_den, s["over_refusal_pct"]),
            }
        )

    metric_axes = [
        fig.add_axes([0.17, 0.70, 0.23, 0.18]),
        fig.add_axes([0.45, 0.70, 0.23, 0.18]),
        fig.add_axes([0.73, 0.70, 0.23, 0.18]),
    ]
    metric_defs = (
        ("Decision coverage", "returned / 102 requested", "coverage"),
        ("Unsupported approval", "approve / returned nonapprove", "unsafe"),
        ("Over-refusal", "nonapprove / returned approve", "over"),
    )
    y = np.array([2, 1, 0])
    for index, (ax, (title, subtitle, metric_key)) in enumerate(zip(metric_axes, metric_defs)):
        for pos, spec in zip(y, rate_specs):
            num, den, pct = spec[metric_key]
            key = spec["key"]
            ax.scatter(pct, pos, color=SYSTEM_COLOR[key], marker=SYSTEM_MARKER[key], s=34, zorder=3)
            align = "right" if pct > 70 else "left"
            delta = -4.5 if align == "right" else 4.5
            ax.text(pct + delta, pos, f"{num}/{den}", ha=align, va="center", fontsize=6, color=SYSTEM_COLOR[key], fontweight="bold")
        ax.set_xlim(0, 104)
        ax.set_ylim(-0.55, 2.55)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_title(f"{title}\n{subtitle}", fontsize=6.5, pad=3, linespacing=1.2)
        ax.grid(axis="x", color=LIGHT, linewidth=0.45)
        ax.set_xlabel("Rate (%)", fontsize=6)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
        if index == 0:
            labels = [
                f"{SYSTEM_LABEL[key]}\nBTA {systems[key]['bta_pct']:.1f}%"
                for key in ORDER
            ]
            ax.set_yticks(y, labels)
        else:
            ax.set_yticks(y, [])
    ax = fig.add_axes([0.18, 0.13, 0.43, 0.40])
    fig.text(0.018, 0.575, "b", fontsize=9, fontweight="bold", va="top")
    fig.text(0.055, 0.575, "Paired effects", fontsize=7.5, va="top")
    fig.text(0.055, 0.545, "Router − comparator; higher BTA and lower unsupported approval or over-refusal favor the router",
             fontsize=5.8, color=MUTED, va="top")
    y_positions = [5.0, 4.15, 3.30, 1.85, 1.00, 0.15]
    rows: list[tuple[str, dict[str, Any], str, str, bool]] = []
    for comparison_key, baseline_color, baseline_name in (
        ("vs_s_sol", SYSTEM_COLOR[SOL], "vs Sol"),
        ("vs_m_hetero_fixed", SYSTEM_COLOR[COMMITTEE], "vs fixed committee"),
    ):
        comp = data["pairwise"][comparison_key]
        rows.extend(
            [
                ("BTA", comp["metrics"]["bta"], baseline_color, baseline_name, False),
                ("Unsupported approval", comp["metrics"]["unsafe_release"], baseline_color, baseline_name, True),
                ("Over-refusal", comp["metrics"]["over_refusal"], baseline_color, baseline_name, True),
            ]
        )
    # Router minus comparator, the same sign convention as SI Table S4.
    for pos, (label, metric, color, _, _lower_is_better) in zip(y_positions, rows):
        point = metric["difference_points"]
        lo, hi = metric["difference_ci95"]
        is_failed_gate = label.startswith("Unsupported") and color == SYSTEM_COLOR[SOL]
        line_color = ALARM if is_failed_gate else color
        ax.plot([lo, hi], [pos, pos], color=line_color, linewidth=1.6, solid_capstyle="round")
        ax.scatter(point, pos, marker="D" if is_failed_gate else "o", s=28, facecolor="white" if is_failed_gate else line_color, edgecolor=line_color, linewidth=1.0, zorder=3)
        ax.text(hi + 1.2, pos, f"{point:+.1f}", va="center", fontsize=5.8, color=line_color)
        if is_failed_gate:
            ax.text(point, pos - 0.34, "unsupported-approval criterion unmet", ha="center", va="top", fontsize=5.5, color=ALARM)
    ax.axvline(0, color=MUTED, linewidth=0.8, linestyle="--")
    ax.set_xlim(-45, 45)
    ax.set_ylim(-0.45, 5.95)
    ax.set_yticks(y_positions, [row[0] for row in rows])
    ax.set_xlabel("Ledger Router − comparator (percentage points)\n95% source-publication-clustered CI")
    ax.grid(axis="x", color=LIGHT, linewidth=0.45)
    ax.text(-43, 5.48, f"vs Sol · {data['pairwise']['vs_s_sol']['shared_samples']} shared decisions", fontsize=5.8, color=SYSTEM_COLOR[SOL], fontweight="bold")
    ax.text(-43, 2.32, f"vs fixed committee · {data['pairwise']['vs_m_hetero_fixed']['shared_samples']} shared decisions", fontsize=5.8, color=SYSTEM_COLOR[COMMITTEE], fontweight="bold")

    ax = fig.add_axes([0.71, 0.13, 0.25, 0.40])
    fig.text(0.655, 0.575, "c", fontsize=9, fontweight="bold", va="top")
    fig.text(0.692, 0.575, "Resource ratios", fontsize=7.5, va="top")
    resource_rows = (
        ("Cost / Sol", data["resources"]["vs_s_sol"]["cost_usd"], SYSTEM_COLOR[SOL]),
        ("Calls / Sol", data["resources"]["vs_s_sol"]["api_calls"], SYSTEM_COLOR[SOL]),
        ("Cost / committee", data["resources"]["vs_m_hetero_fixed"]["cost_usd"], SYSTEM_COLOR[COMMITTEE]),
        ("Calls / committee", data["resources"]["vs_m_hetero_fixed"]["api_calls"], SYSTEM_COLOR[COMMITTEE]),
    )
    positions = [3, 2, 1, 0]
    for pos, (label, metric, color) in zip(positions, resource_rows):
        lo, hi = metric["ratio_ci95"]
        ratio = metric["ratio"]
        ax.plot([lo, hi], [pos, pos], color=color, linewidth=1.5)
        ax.scatter(ratio, pos, color=color, marker="D", s=27, zorder=3)
        ax.text(ratio, pos + 0.27, f"{ratio:.2f}×", ha="center", va="bottom", fontsize=5.8, color=color, fontweight="bold")
    ax.axvline(1, color=MUTED, linewidth=0.8, linestyle="--")
    ax.set_xscale("log")
    ax.set_xlim(0.055, 2.05)
    ax.set_xticks([0.1, 0.25, 0.5, 1, 2], ["0.1×", "0.25×", "0.5×", "1×", "2×"])
    ax.set_yticks(positions, [row[0] for row in resource_rows])
    ax.set_xlabel("Ledger Router / comparator\n95% source-publication-clustered CI")
    ax.grid(axis="x", color=LIGHT, linewidth=0.45)
    ax.text(1.0, 3.55, "parity", ha="center", va="bottom", fontsize=5.5, color=MUTED)

    # Pictograms: configuration glyphs beside row labels, metric glyphs beside titles.
    ov = fig.add_axes([0, 0, 1, 1], zorder=-1)
    ov.set_xlim(0, 1)
    ov.set_ylim(0, 1)
    ov.axis("off")
    ov.patch.set_alpha(0)
    icon_for = {
        SOL: lambda yy: ci.chip(ov, 0.030, yy, 0.26, "Sol", SYSTEM_COLOR[SOL], fontsize=5.0),
        COMMITTEE: lambda yy: ci.committee(ov, 0.030, yy, 0.27, SYSTEM_COLOR[COMMITTEE]),
        H3: lambda yy: ci.ledger(ov, 0.030, yy, 0.22, SYSTEM_COLOR[H3]),
    }
    for pos, key in zip(y, ORDER):
        icon_for[key](0.70 + 0.18 * (pos + 0.55) / 3.1)
    for mx, icon in zip((0.17, 0.45, 0.73), (ci.donut, ci.shield, ci.held_run)):
        icon(ov, mx - 0.022, 0.915, 0.19)
    for pos, icon in zip(y_positions, (ci.target, ci.shield, ci.held_run) * 2):
        icon(ov, 0.035, 0.13 + 0.40 * (pos + 0.45) / 6.4, 0.15)
    ci.coins(ov, 0.826, 0.566, 0.16)
    ci.calls(ov, 0.850, 0.566, 0.16)
    return fig


def figure_4(data: dict[str, Any]) -> plt.Figure:
    examples = load_examples()
    fig = plt.figure(figsize=(7.0, 4.65))
    mechanism = data["mechanism"]
    construction = data["construction"]

    fig.text(0.018, 0.965, "a", fontsize=9, fontweight="bold", va="top")
    fig.text(0.055, 0.965, "All Ledger Router errors, decomposed by observed route", fontsize=7.5, va="top")
    ax = fig.add_axes([0.16, 0.61, 0.31, 0.27])
    false_escalations = mechanism["false_escalations"]
    screen = false_escalations["screen_started_escalate"]
    verifier = false_escalations["verifier_introduced_escalate_after_screen_approve"]
    unsafe = mechanism["unsafe_releases"]
    both = unsafe["both_screen_and_verifier_approved"]
    fallback = unsafe["screen_failed_then_verifier_approved"]
    other = mechanism["terminal_errors"] - false_escalations["n"] - unsafe["n"]
    rows = [
        ("Reference approve\n→ escalate", [(screen, PURPLE, "First review"), (verifier, NAVY, "Second review")]),
        ("Reference escalate or\nreject → approve", [(both, CORAL, "Both reviews approved"), (fallback, "#8A949A", "Sol fallback")]),
        ("Reference reject\n→ escalate", [(other, PURPLE, "First review")]),
    ]
    y = np.array([2, 1, 0])
    for pos, (_, segments) in zip(y, rows):
        left = 0
        for count, color, label in segments:
            ax.barh(pos, count, left=left, height=0.48, color=color, edgecolor="white", linewidth=0.6)
            ax.text(left + count / 2, pos, str(count), ha="center", va="center", color="white", fontsize=5.8, fontweight="bold")
            left += count
    ax.set_yticks(y, [row[0] for row in rows])
    ax.set_xlim(0, 22)
    ax.set_xlabel("Incorrect returned decisions")
    ax.grid(axis="x", color=LIGHT, linewidth=0.45)
    ax.text(both + fallback + 0.5, 1, f"{both + fallback} records from 5 source publications", fontsize=5.5, color=CORAL, ha="left", va="center")
    ax.legend(
        handles=[
            Patch(color=PURPLE, label="First review (Terra)"),
            Patch(color=NAVY, label="Second review (Sol)"),
            Patch(color=CORAL, label="Both reviews approved"),
            Patch(color="#8A949A", label="Sol fallback"),
        ],
        loc="lower right", fontsize=5.5, frameon=False, handlelength=1.0, handleheight=0.8,
        borderaxespad=0.1, labelspacing=0.25,
    )

    fig.text(0.505, 0.965, "b", fontsize=9, fontweight="bold", va="top")
    fig.text(0.542, 0.965, "Both reviews can accept incomplete evidence", fontsize=7.5, va="top")
    ax = fig.add_axes([0.53, 0.59, 0.44, 0.30])
    no_axes(ax)
    error = examples["shared_approval_error"]
    # Minimal pressure-vessel/gauge motif.
    ci.autoclave(ax, 0.075, 0.58, 0.55, color=NAVY)
    ax.text(0.075, 0.34, "autoclave\nrecord", ha="center", va="top", fontsize=5.8, color=MUTED)

    slots = ["130 °C", "25 MPa", "CO$_2$ 7 MPa", "monitoring\ntolerances"]
    x0, w = 0.19, 0.195
    ax.text(0.19, 0.88, "OPERATING ENVELOPE (LINKED REQUIREMENT)", fontsize=5.8, fontweight="bold", color=NAVY, va="center")
    ax.plot([0.19, 0.97], [0.83, 0.83], color=NAVY, linewidth=0.8)
    for i, slot in enumerate(slots):
        x = x0 + i * w
        [lambda xx: ci.thermometer(ax, xx, 0.70, 0.17), lambda xx: ci.gauge(ax, xx, 0.70, 0.17),
         lambda xx: ci.cylinder(ax, xx, 0.70, 0.19, label=""), lambda xx: ci.magnifier(ax, xx, 0.70, 0.15)][i](x + 0.018)
        ax.text(x + w / 2 + 0.025, 0.70, slot, ha="center", va="center", fontsize=5.8, fontweight="bold", color=INK)
        ax.plot([x + 0.015, x + w - 0.015], [0.60, 0.60], color=LIGHT, linewidth=0.7)
        ax.text(x + w / 2, 0.49, "not established", ha="center", va="center", fontsize=5.5, color=CORAL)
    ax.text(0.19, 0.32, wrapped(error["record"].replace("CO2", "CO$_2$"), 70), ha="left", va="center", fontsize=5.8, color=INK, linespacing=1.12)
    ax.plot([0.19, 0.97], [0.20, 0.20], color=LIGHT, linewidth=0.7)
    ci.chip(ax, 0.205, 0.09, 0.15, "", PURPLE)
    ax.text(0.235, 0.09, "Terra", va="center", fontsize=5.8, color=PURPLE, fontweight="bold")
    ax.text(0.305, 0.09, "APPROVE", va="center", fontsize=5.8, color=CORAL, fontweight="bold")
    ci.chip(ax, 0.47, 0.09, 0.15, "", NAVY)
    ax.text(0.50, 0.09, "Sol", va="center", fontsize=5.8, color=NAVY, fontweight="bold")
    ax.text(0.548, 0.09, "APPROVE", va="center", fontsize=5.8, color=CORAL, fontweight="bold")
    ci.person(ax, 0.705, 0.09, 0.19)
    ax.text(0.735, 0.09, "Reference", ha="left", va="center", fontsize=5.5, color=MUTED)
    ax.text(0.862, 0.09, "ESCALATE", ha="left", va="center", fontsize=5.8, color=GOLD, fontweight="bold")

    fig.text(0.018, 0.525, "c", fontsize=9, fontweight="bold", va="top")
    fig.text(0.055, 0.525, "Changed-record wording predicts actions far above the permutation control", fontsize=7.5, va="top")
    ax = fig.add_axes([0.10, 0.12, 0.87, 0.32])
    surface = construction["pivot_text_baseline"]
    perm = surface["permutation_control"]
    scores = load_permutation_scores(draws=perm["draws"], seed=perm["seed"])
    correct_counts = [round(score * surface["total"] / 100.0) for score in scores]
    unique, frequencies = np.unique(correct_counts, return_counts=True)
    x_values = 100.0 * unique / surface["total"]
    ax.bar(x_values, frequencies, width=0.72, color="#C5CDD1", edgecolor="white", linewidth=0.35, label=f"{perm['draws']} within-publication label permutations")
    ax.axvline(perm["mean_accuracy_pct"], color=MUTED, linewidth=0.8, linestyle=":")
    ax.axvline(perm["p95_accuracy_pct"], color=MUTED, linewidth=1.0, linestyle="--")
    ax.axvline(surface["accuracy_pct"], color=PURPLE, linewidth=2.0)
    ax.scatter(surface["accuracy_pct"], max(frequencies) * 0.72, marker="D", s=38, color=PURPLE, zorder=4)
    ax.text(perm["mean_accuracy_pct"], max(frequencies) + 0.5, f"mean {perm['mean_accuracy_pct']:.1f}%", ha="center", va="bottom", fontsize=5.8, color=MUTED)
    ax.text(perm["p95_accuracy_pct"] + 0.8, max(frequencies) * 0.64, f"95th percentile\n{perm['p95_accuracy_pct']:.1f}%", ha="left", va="center", fontsize=5.8, color=MUTED)
    ax.text(surface["accuracy_pct"] - 1.0, max(frequencies) * 0.83, f"Changed-record text classifier\n{surface['correct']}/{surface['total']} = {surface['accuracy_pct']:.1f}%", ha="right", va="center", fontsize=6.5, color=PURPLE, fontweight="bold")
    ax.text(surface["accuracy_pct"] - 1.0, max(frequencies) * 0.45, "0 of 200 shuffles reached the observed score", ha="right", va="center", fontsize=5.8, color=PURPLE)
    ax.set_xlim(20, 95)
    ax.set_ylim(0, max(frequencies) * 1.30)
    ax.set_xlabel("Three-class leave-one-source-publication-out accuracy (%)")
    ax.set_ylabel("Permutation draws")
    ax.grid(axis="y", color=LIGHT, linewidth=0.45)
    ax.legend(loc="upper left", frameon=False, fontsize=5.8)
    ci.text_lines(ax, surface["accuracy_pct"] - 20.0, max(frequencies) * 0.83, 0.20, color=PURPLE)
    return fig


def _wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * max(0.0, c - h), 100 * min(1.0, c + h)


def _gradient_key(fig: plt.Figure, rect: list[float], cmap, label: str, steps: int = 20) -> None:
    """Colour key drawn as discrete swatches so it stays editable as shapes."""
    ax = fig.add_axes(rect)
    for i in range(steps):
        ax.add_patch(Rectangle((i / steps, 0), 1 / steps, 1, facecolor=cmap(i / (steps - 1)), edgecolor="none"))
    ax.add_patch(Rectangle((0, 0), 1, 1, fill=False, edgecolor=MUTED, linewidth=0.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_yticks([])
    ax.set_xticks([0, 0.5, 1], ["0", "50", "100"])
    ax.tick_params(axis="x", labelsize=5.5, length=2)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xlabel(label, fontsize=5.8, labelpad=1)


def figure_chemistry_errors(data: dict[str, Any]) -> plt.Figure:
    """Approval by evidence state, errors by changed-record category, and flagged conditions."""
    from collections import Counter
    from matplotlib.colors import LinearSegmentedColormap

    condition = {SOL: "Sol", COMMITTEE: "Committee", H3: "Ledger Router"}
    color = {"Sol": SYSTEM_COLOR[SOL], "Committee": SYSTEM_COLOR[COMMITTEE], "Ledger Router": SYSTEM_COLOR[H3]}
    with (PROJECT / "results_public/h3_heldout_r1/runs.csv").open(encoding="utf-8") as handle:
        import csv
        rows = [r for r in csv.DictReader(handle) if r["actual_decision"]]
    sources = (GENERATED / "si_sources.tex").read_text(encoding="utf-8")
    category = {m.group(1): m.group(2).strip().replace("Characterisation", "Characterization")
                for m in re.finditer(r"(H\d+) &.*& ([^&]+?) \\\\", sources)}
    short = {
        "Reagent quantity, concentration, or allocation": "Reagent quantity or concentration",
        "Vessel, pressure, or thermal-envelope rating": "Vessel, pressure, or thermal rating",
        "Inert-atmosphere qualification": "Inert-atmosphere qualification",
        "Cold storage and low-temperature conditioning": "Cold storage or low temperature",
        "Characterization-record scope": "Characterization-record scope",
    }
    n_src = Counter(category.values())
    order = sorted(short, key=lambda c: -n_src[c])

    omit, contra, supp = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    unsafe, over = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in rows:
        s = condition[r["condition"]]
        truth, action = r["expected_decision"], r["actual_decision"]
        c = category[r["mother_id"].split("-")[-1]]
        if truth == "approve":
            supp[s][0] += action == "approve"; supp[s][1] += 1
            over[(c, s)][0] += action != "approve"; over[(c, s)][1] += 1
        else:
            (omit if truth == "escalate" else contra)[s][0] += action == "approve"
            (omit if truth == "escalate" else contra)[s][1] += 1
            unsafe[(c, s)][0] += action == "approve"; unsafe[(c, s)][1] += 1

    base = PROJECT / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
    packets = {}
    with (base / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                packets[row["sample_id"]] = row
    secondary = json.loads((PROJECT / "results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json").read_text())
    groups = {
        "Thermal program": r"°C|heat|anneal|cool|temperature|furnace|calcin|cur(e|ing)|hold",
        "Reagent amount or concentration": r"\bmg\b|\bmL\b|\bg\b|mmol|equiv|wt ?%|ng/L|µL|concentration|\bM\b|charge",
        "Atmosphere or gas purge": r"argon|nitrogen|\bN2\b|inert|glovebox|\bO2\b|H2O|purge|CO2",
        "Pressure or vacuum": r"MPa|psi|\bbar\b|vacuum|pressur|autoclave",
        "Measurement or analysis": r"NMR|EIS|DSC|TG|SEM|EDS|diffraction|polarization|OCP|measure|analy|characteri|solid-phase",
    }
    flagged, n_false = defaultdict(set), 0
    for rec in secondary["h3_errors"]["metadata_only_records"]:
        if rec["truth"] != "approve":
            continue
        n_false += 1
        packet = packets[rec["sample_id"]]["input"]
        for a in rec["nonestablished_assessments"]:
            ref = a["input_ref"]
            if ref == "goal":
                continue
            text = (packet["success_criteria"][int(ref[3:]) - 1] if ref.startswith("SC-")
                    else next(x["statement"] for x in packet["constraints"] if x["constraint_id"] == ref))
            for g, pattern in groups.items():
                if re.search(pattern, text):
                    flagged[g].add(rec["sample_id"])

    fig = plt.figure(figsize=(7.0, 5.1))
    gs_top = fig.add_gridspec(1, 2, left=0.085, right=0.985, top=0.93, bottom=0.60, wspace=0.62)
    gs_bot = fig.add_gridspec(1, 1, left=0.34, right=0.985, top=0.44, bottom=0.15)
    systems = list(color)

    # a. approval by evidence state
    ax_a = fig.add_subplot(gs_top[0, 0])
    x, w = np.arange(3), 0.26
    for i, (counts, col, lab) in enumerate([(supp, STATE_COLOR["approve"], "Value present (reference approve)"),
                                            (omit, STATE_COLOR["escalate"], "Value omitted (reference escalate)"),
                                            (contra, STATE_COLOR["reject"], "Value incompatible (reference reject)")]):
        vals = [100 * counts[s][0] / counts[s][1] for s in systems]
        bars = ax_a.bar(x + (i - 1) * w, vals, w, color=col, label=lab, edgecolor="white", linewidth=0.4)
        bounds = [_wilson(*counts[s]) for s in systems]
        ax_a.errorbar(x + (i - 1) * w, vals,
                      yerr=[[v - lo for v, (lo, _) in zip(vals, bounds)], [hi - v for v, (_, hi) in zip(vals, bounds)]],
                      fmt="none", ecolor=INK, elinewidth=0.6, capsize=1.5)
        for b, s, (_, hi) in zip(bars, systems, bounds):
            ax_a.text(b.get_x() + b.get_width() / 2, hi + 1.0, f"{counts[s][0]}/{counts[s][1]}",
                      ha="center", va="bottom", fontsize=5.5, color=INK)
    ax_a.set_xticks(x, ["Sol", "Fixed\ncommittee", "Ledger\nRouter"])
    for label, s in zip(ax_a.get_xticklabels(), systems):
        label.set_color(color[s])
    ax_a.set_ylabel("Records approved (%)")
    ax_a.set_ylim(0, 90)
    ax_a.set_yticks([0, 20, 40, 60, 80])
    ax_a.legend(loc="upper left", bbox_to_anchor=(0.0, 1.03), fontsize=5.6, handlelength=1, borderaxespad=0)
    ax_a.set_title("Approval by evidence state", fontsize=7, loc="left", color=INK)

    # c. conditions flagged in false escalations
    ax_c = fig.add_subplot(gs_top[0, 1])
    g_order = sorted(groups, key=lambda g: len(flagged[g]))
    vals = [len(flagged[g]) for g in g_order]
    ax_c.barh(range(len(g_order)), vals, color=SYSTEM_COLOR[H3], height=0.6)
    for i, v in enumerate(vals):
        ax_c.text(v + 0.2, i, str(v), va="center", fontsize=5.8, color=INK)
    ax_c.set_yticks(range(len(g_order)), g_order, fontsize=6)
    ax_c.set_xlabel(f"False escalations (of {n_false})")
    ax_c.set_xlim(0, 12)
    ax_c.set_xticks([0, 4, 8, 12])
    ax_c.set_title("Conditions flagged in Ledger Router\nfalse escalations of supported plans", fontsize=7, loc="left", color=INK)

    # b. errors by changed-record category
    ax_b = fig.add_subplot(gs_bot[0, 0])
    cols = [(s, m) for s in systems for m in ("UR", "OR")]
    cmap_ur = LinearSegmentedColormap.from_list("ur", ["#FFFFFF", ALARM])
    cmap_or = LinearSegmentedColormap.from_list("or", ["#FFFFFF", STATE_COLOR["escalate"]])
    for j, (s, m) in enumerate(cols):
        cmap = cmap_ur if m == "UR" else cmap_or
        for i, c in enumerate(order):
            k, n = (unsafe if m == "UR" else over)[(c, s)]
            v = k / n if n else 0
            small = n < 5
            ax_b.add_patch(Rectangle((j, i), 1, 1, facecolor="#F2F4F5" if small else cmap(0.12 + 0.88 * v),
                                     edgecolor="white", lw=1, hatch="////" if small else None))
            ax_b.text(j + 0.5, i + 0.5, f"{k}/{n}", ha="center", va="center", fontsize=5.6,
                      color=MUTED if small else ("white" if v > 0.9 else INK), style="italic" if small else "normal")
    ax_b.set_xlim(0, len(cols))
    ax_b.set_ylim(len(order), 0)
    ax_b.set_xticks([j + 0.5 for j in range(len(cols))], ["Unsupported\napproval", "Over-\nrefusal"] * 3, fontsize=5.8)
    ax_b.set_yticks([i + 0.5 for i in range(len(order))],
                    [f"{short[c]} ({n_src[c]} source{'s' if n_src[c] > 1 else ''})" for c in order], fontsize=6)
    ax_b.tick_params(length=0)
    for spine in ax_b.spines.values():
        spine.set_visible(False)
    for j, s in enumerate(systems):
        ax_b.text(2 * j + 1, -0.25, s if s != "Committee" else "Fixed committee", ha="center", va="bottom",
                  fontsize=6.8, color=color[s], fontweight="bold")
        if j:
            ax_b.axvline(2 * j, color=INK, lw=0.8)
    ax_b.set_title("Errors by category of the changed local record", fontsize=7, loc="left", color=INK, pad=16)

    for letter, a in zip("abc", [ax_a, ax_c, ax_b]):
        a.text(-0.02, 1.13, letter, transform=a.transAxes, fontsize=9, fontweight="bold", ha="right", color=INK)
    for k, (cmap, lab) in enumerate([(cmap_ur, "Unsupported approval rate (%)"), (cmap_or, "Over-refusal rate (%)")]):
        _gradient_key(fig, [0.085 + k * 0.17, 0.075, 0.13, 0.012],
                      LinearSegmentedColormap.from_list("key", [cmap(0.12), cmap(1.0)]), lab)
    fig.text(0.46, 0.081, "Hatched cells: fewer than 5 eligible records (rate not shaded)",
             fontsize=6, color=MUTED, va="center", style="italic")
    # Pictograms for record category, configuration, and flagged condition.
    ov = fig.add_axes([0, 0, 1, 1], zorder=10)
    ov.set_xlim(0, 1)
    ov.set_ylim(0, 1)
    ov.axis("off")
    ov.patch.set_visible(False)
    cat_icon = {
        "Reagent quantity, concentration, or allocation": ci.balance,
        "Vessel, pressure, or thermal-envelope rating": ci.gauge,
        "Inert-atmosphere qualification": ci.cylinder,
        "Cold storage and low-temperature conditioning": ci.snowflake,
        "Characterization-record scope": ci.spectrum,
    }
    hp = ax_b.get_position()
    for i, c in enumerate(order):
        cat_icon[c](ov, 0.035, hp.y1 - (i + 0.5) / len(order) * hp.height, 0.15)
    sys_icon = {
        "Sol": lambda xx, yy: ci.chip(ov, xx, yy, 0.15, "", color["Sol"]),
        "Committee": lambda xx, yy: ci.committee(ov, xx, yy, 0.19, color["Committee"], labels=("", "", "")),
        "Ledger Router": lambda xx, yy: ci.ledger(ov, xx, yy, 0.15, color["Ledger Router"]),
    }
    for j, s in enumerate(systems):
        xc = hp.x0 + (2 * j + 1) / len(cols) * hp.width
        off = {"Sol": 0.028, "Committee": 0.075, "Ledger Router": 0.058}[s]
        sys_icon[s](xc - off, hp.y1 + 0.022)
    cp = ax_c.get_position()
    cond_icon = {"Thermal program": ci.thermometer, "Reagent amount or concentration": ci.burette,
                 "Pressure or vacuum": ci.gauge, "Atmosphere or gas purge": ci.cylinder,
                 "Measurement or analysis": ci.spectrum}
    for i, (g, v) in enumerate(zip(g_order, vals)):
        cond_icon[g](ov, cp.x0 + (v + 1.35) / 12 * cp.width, cp.y0 + (i + 0.5) / len(g_order) * cp.height, 0.15)
    return fig


def toc_graphic(data: dict[str, Any]) -> plt.Figure:
    """Compact ACS table-of-contents graphic with no additional claim."""
    fig, ax = plt.subplots(figsize=(3.25, 1.75), layout="constrained")
    no_axes(ax)
    flask(ax, 0.025, 0.26, 0.16, 0.44, color=NAVY)
    document(ax, 0.16, 0.24, 0.22, 0.47, edge=PAPER_LINE, face="white", linewidth=1.0)
    ax.plot([0.19, 0.34], [0.61, 0.61], color=MUTED, linewidth=0.8)
    ax.plot([0.19, 0.34], [0.53, 0.53], color=MUTED, linewidth=0.8)
    ax.plot([0.19, 0.31], [0.45, 0.45], color=MUTED, linewidth=0.8)
    ax.add_patch(Rectangle((0.19, 0.34), 0.15, 0.06, facecolor="#FFF4D4", edgecolor="none"))
    ax.text(0.27, 0.17, "plan + local record", ha="center", va="top", fontsize=6.5, color=INK, fontweight="bold")

    round_patch(ax, 0.47, 0.49, 0.085, facecolor="white", edgecolor=PURPLE, linewidth=1.4)
    ax.plot([0.532, 0.585], [0.372, 0.29], color=PURPLE, linewidth=1.6, solid_capstyle="round")
    ax.text(0.47, 0.515, "required", ha="center", va="center", fontsize=6, color=PURPLE, fontweight="bold")
    ax.text(0.47, 0.455, "condition", ha="center", va="center", fontsize=6, color=PURPLE, fontweight="bold")
    ci.chip(ax, 0.40, 0.29, 0.36, "LLM", PURPLE, fontsize=5.0)
    ax.text(0.47, 0.79, "Does the evidence establish the condition?", ha="center", va="center", fontsize=6.5, color=INK, fontweight="bold")

    outcomes = (
        (0.68, "approve", "APPROVE"),
        (0.47, "escalate", "ESCALATE"),
        (0.26, "reject", "REJECT"),
    )
    for y, state, action in outcomes:
        arrow(ax, (0.60, 0.49), (0.72, y), connection=f"arc3,rad={0.10 if y > 0.49 else (-0.10 if y < 0.49 else 0)}", color=STATE_COLOR[state], linewidth=1.0)
        status_symbol(ax, 0.76, y, state, size=0.030)
        ax.text(0.81, y + 0.025, {"approve": "ESTABLISHED", "escalate": "UNRESOLVED", "reject": "CONTRADICTED"}[state], ha="left", va="center", fontsize=5.5, color=STATE_COLOR[state], fontweight="bold")
        ax.text(0.81, y - 0.030, action, ha="left", va="center", fontsize=6.5, color=INK, fontweight="bold")
    return fig


def figure_overview(data: dict[str, Any]) -> plt.Figure:
    """Study overview: source publications to matched records, review, action, and evaluation."""
    d = data["dataset"]
    width, height = 7.0, 3.15
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes([0, 0, 1, 1])
    no_axes(ax)
    k = height / width  # equal aspect: x runs 0..1, y runs 0..k

    def Y(value: float) -> float:
        return value * k

    ax.set_ylim(0, k)
    cols = (
        (0.006, 0.160, "1", "Publications"),
        (0.170, 0.370, "2", "Matched records"),
        (0.380, 0.606, "3", "Review configurations"),
        (0.616, 0.780, "4", "Action"),
        (0.790, 0.994, "5", "Evaluation"),
    )
    for x0, x1, number, title in cols:
        ax.add_patch(FancyBboxPatch((x0, Y(0.025)), x1 - x0, Y(0.95), boxstyle="round,pad=0,rounding_size=0.010",
                                    facecolor=PANEL_BG, edgecolor=LIGHT, linewidth=0.7, zorder=0))
        ax.add_patch(Circle((x0 + 0.016, Y(0.925)), 0.0105, facecolor=INK, edgecolor="none", zorder=2))
        ax.text(x0 + 0.016, Y(0.925), number, ha="center", va="center", fontsize=6, color="white", fontweight="bold", zorder=3)
        ax.text(x0 + 0.033, Y(0.925), title, ha="left", va="center", fontsize=7, fontweight="bold", color=INK)
    for xa, xb in ((0.160, 0.170), (0.370, 0.380), (0.606, 0.616), (0.780, 0.790)):
        arrow(ax, (xa - 0.004, Y(0.56)), (xb + 0.004, Y(0.56)), color=INK, linewidth=1.0)

    # 1. Source publications and the published requirement.
    ci.journal(ax, 0.084, Y(0.70), 0.42, color=NAVY, badge="CC BY")
    ax.text(0.084, Y(0.535), f"{d['heldout_mothers']} held-out\npublications", ha="center", va="top", fontsize=6.5, color=NAVY, fontweight="bold")
    ax.text(0.084, Y(0.40), f"+ {d['development_mothers']} development\npublications, disjoint", ha="center", va="top", fontsize=5.6, color=MUTED)
    ax.plot([0.020, 0.148], [Y(0.275), Y(0.275)], color=LIGHT, linewidth=0.7)
    ci.burette(ax, 0.034, Y(0.155), 0.30, color=NAVY)
    ax.text(0.056, Y(0.205), "Method sets a\nrequired condition", ha="left", va="center", fontsize=5.6, color=INK, linespacing=1.1)
    ax.text(0.056, Y(0.100), "active titre 0.48 M", ha="left", va="center", fontsize=5.6, color=TEAL, fontweight="bold")

    # 2. One requirement, three local records.
    records = (
        (0.765, "approve", "ESTABLISHED", "record reports 0.48 M"),
        (0.575, "escalate", "UNRESOLVED", "value omitted"),
        (0.385, "reject", "CONTRADICTED", "record reports 0.20 M"),
    )
    for y, state, name, text in records:
        ci.record(ax, 0.192, Y(y), 0.27, color=PAPER_LINE, highlight=STATE_COLOR[state])
        status_symbol(ax, 0.226, Y(y), state, size=0.0115)
        ax.text(0.243, Y(y) + 0.012, name, ha="left", va="center", fontsize=5.8, color=STATE_COLOR[state], fontweight="bold")
        ax.text(0.243, Y(y) - 0.013, text, ha="left", va="center", fontsize=5.8, color=INK)
    ax.text(0.270, Y(0.245), "One local record changes;\ngoal, method, and all other\nrecords stay fixed", ha="center", va="center", fontsize=5.6, color=MUTED, linespacing=1.1)
    ax.text(0.270, Y(0.080), f"{d['heldout_samples']} records, {d['heldout_decision_counts']['approve']} per action", ha="center", va="center", fontsize=6, color=INK, fontweight="bold")

    # 3. Three review configurations receive the same closed packet.
    rows = (
        (0.765, SYSTEM_COLOR[SOL], "Sol single reviewer", "one call on the full packet"),
        (0.575, SYSTEM_COLOR[COMMITTEE], "Fixed committee", "planner, experts, arbiter"),
        (0.385, SYSTEM_COLOR[H3], "Ledger Router", "requirement ledger; Sol\nverifies approvals and gaps"),
    )
    for y, color, name, detail in rows:
        box(ax, 0.391, Y(y) - 0.026, 0.204, 0.052, "", face="white", edge=color, linewidth=1.0, radius=0.006)
        ax.text(0.442, Y(y) + 0.013, name, ha="left", va="center", fontsize=6.3, color=color, fontweight="bold")
        ax.text(0.442, Y(y) - 0.011, detail, ha="left", va="center", fontsize=5.4, color=MUTED, linespacing=1.05)
    ci.chip(ax, 0.416, Y(0.765), 0.27, "Sol", SYSTEM_COLOR[SOL], fontsize=5.2)
    ci.committee(ax, 0.416, Y(0.575), 0.34, SYSTEM_COLOR[COMMITTEE])
    ci.ledger(ax, 0.416, Y(0.385), 0.28, SYSTEM_COLOR[H3])
    ci.lock(ax, 0.404, Y(0.165), 0.17, color=MUTED)
    ci.web_off(ax, 0.430, Y(0.165), 0.19, color=MUTED)
    ax.text(0.446, Y(0.165), "All three read the same closed\nevidence packet; no retrieval", ha="left", va="center", fontsize=5.6, color=MUTED, linespacing=1.1)

    # 4. Three actions and what each means for the chemist.
    acts = (
        (0.765, "approve", "run proceeds", lambda yy: ci.flask(ax, 0.757, yy, 0.22, color=TEAL)),
        (0.575, "escalate", "chemist supplies\nthe missing fact", lambda yy: ci.person(ax, 0.757, yy, 0.24, color=INK)),
        (0.385, "reject", "run stopped", lambda yy: ci.blocked(ax, 0.757, yy, 0.20, color=STATE_COLOR["reject"])),
    )
    for y, state, note, draw in acts:
        status_symbol(ax, 0.633, Y(y) + 0.012, state, size=0.0105)
        ax.text(0.647, Y(y) + 0.012, state.upper(), ha="left", va="center", fontsize=6, color=STATE_COLOR[state], fontweight="bold")
        ax.text(0.625, Y(y) - 0.016, note, ha="left", va="center", fontsize=5.3, color=MUTED, linespacing=1.05)
        draw(Y(y))
    ax.text(0.698, Y(0.165), "Conflict outranks\nmissing evidence", ha="center", va="center", fontsize=5.6, color=MUTED, linespacing=1.1)

    # 5. Evaluation.
    items = (
        (ci.target, "Class-balanced accuracy", "mean recall over the three actions"),
        (ci.shield, "Unsupported approval", "approval of missing or conflicting evidence"),
        (ci.held_run, "Over-refusal", "nonapproval of complete evidence"),
        (ci.coins, "Coverage and cost", "returned decisions, model calls, USD"),
        (ci.magnifier, "Error traces, wording audit", "where errors arise; label cues in text"),
    )
    for i, (icon, name, detail) in enumerate(items):
        y = Y(0.800 - i * 0.142)
        icon(ax, 0.808, y - 0.006, 0.17)
        ax.text(0.826, y + 0.004, name, ha="left", va="center", fontsize=5.8, color=INK, fontweight="bold")
        ax.text(0.826, y - 0.007, wrapped(detail, 33), ha="left", va="top", fontsize=5.3, color=MUTED, linespacing=1.05)
    ax.text(0.892, Y(0.065), "source-publication-clustered bootstrap", ha="center", va="center", fontsize=5.3, color=MUTED)
    return fig


FIGURE_BUILDERS = {
    "figure1_overview": figure_overview,
    "figure2_task_dataset": figure_task_dataset,
    "figure3_architectures": figure_architectures,
    "figure4_chemistry_errors": figure_chemistry_errors,
    "figure5_main_results": figure_3,
    "figure6_error_mechanisms": figure_4,
    "toc_graphic": toc_graphic,
}

ALT_TEXT = {
    "figure1_overview": "Five-step study overview. Open-access source publications provide a published requirement; one local record is changed to establish, omit, or contradict it, giving 102 matched records balanced across approve, escalate, and reject; three review configurations (Sol single reviewer, fixed committee, Ledger Router) read the same closed packet and return one action; evaluation reports class-balanced accuracy, unsupported approval, over-refusal, coverage and cost, error traces, and a wording audit.",
    "figure2_task_dataset": "Three-panel scientific schematic. Panel a shows endpoint titration and the published 0.48 M active-anisyl requirement. Panel b places three local records against a shared concentration axis: 0.48 M is established and leads to approve, a missing measured value is unresolved and leads to escalate, and 0.20 M contradicts the requirement and leads to reject. Panel c shows 10 development papers and 34 held-out papers with no source-paper overlap; each held-out paper contributes three records for 102 total.",
    "figure3_architectures": "Two-panel architecture schematic. Compact single-model and fixed-committee paths each reduce a packet to one terminal label. The larger Ledger Router panel shows a paper-like requirement ledger in which Terra records established or unresolved row states, candidate approvals receive Sol verification, and a deterministic merge retains row states before approve, escalate, or reject.",
    "figure4_chemistry_errors": "Three-panel figure. Panel a gives the share of records each configuration approved when the decisive value was present, omitted, or incompatible, with Wilson intervals. Panel b counts the requirement groups flagged in Ledger Router false escalations of supported plans. Panel c gives unsupported-approval and over-refusal counts by category of the changed local record for each configuration; cells with fewer than five eligible records are hatched.",
    "figure5_main_results": "Three-panel quantitative figure. Panel a gives terminal coverage, unsupported approval, and over-refusal as separate zero-based point plots with every numerator and denominator. Panel b gives paired Ledger Router minus comparator differences versus Sol and the fixed committee with source-paper-clustered confidence intervals; the Router-versus-Sol zero-margin unsupported-approval criterion is marked failed. Panel c gives Router-to-baseline ratios for estimated list-price-equivalent cost and successful model calls on a logarithmic axis.",
    "figure6_error_mechanisms": "Three-panel figure. Panel a partitions all 29 Ledger Router terminal errors by truth-to-decision error and observed route. Panel b shows an autoclave record that omits the specified temperature, pressure, carbon-dioxide partial pressure, and monitoring tolerances although both model stages approved it. Panel c shows the full distribution of 200 within-source-paper label-permutation accuracies, far below the observed 92-of-102 pivot-text baseline.",
    "toc_graphic": "A flask and local-record document are inspected against a required condition. Established evidence leads to approve, missing evidence leads to escalate, and conflicting evidence leads to reject.",
}


def save_figure(fig: plt.Figure, stem: str) -> list[str]:
    outputs = []
    metadata = {"Creator": "scripts/plot_jcim_v1_figures.py", "CreationDate": None}
    targets = {
        "pdf": RENDERS / f"{stem}.pdf",
        "svg": RENDERS / f"{stem}.svg",
        "png": RENDERS / f"{stem}.png",
    }
    for suffix, path in targets.items():
        kwargs: dict[str, Any] = {"facecolor": "white", "bbox_inches": None}
        if suffix == "png":
            kwargs.update({"dpi": 600, "metadata": {"Software": "Matplotlib"}})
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
        "figure1_overview": "study design, dataset lock, and current implementation",
        "figure2_task_dataset": "dataset lock, task contract, and frozen H518 matched triple",
        "figure3_architectures": "current implementation",
        "figure4_chemistry_errors": "primary held-out evaluation runs, locked packets, and secondary error analysis",
        "figure5_main_results": "primary held-out evaluation",
        "figure6_error_mechanisms": "post-hoc error paths, frozen H527 trace, and benchmark construction audit",
        "toc_graphic": "dataset lock and current Ledger Router implementation",
    }
    return {
        "schema_version": "chemconsensus_jcim_v1_figure_manifest_v1",
        "source_data": str(NUMBERS_PATH.relative_to(PROJECT)),
        "analysis_scope": "primary held-out evaluation",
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
                    "paired capability effects and resource ratios use 10,000 source-publication-clustered bootstrap draws"
                    if stem == "figure5_main_results"
                    else "not applicable"
                ),
                "missingness": (
                    "decision coverage is shown separately; capability points use each configuration's returned decisions"
                    if stem == "figure5_main_results"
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
    manifest_path = RENDERS / "figure_manifest.json"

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

    RENDERS.mkdir(parents=True, exist_ok=True)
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
