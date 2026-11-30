#!/usr/bin/env python3
"""Draw the JCIM figures in matplotlib: the source of every figure element.

Only the two schematics remain: the architecture figure and the TOC graphic.
Neither reads result data. The shared style constants and drawing helpers are
also imported by the other JCIM plotting scripts.

These drawings are written to ``figures/jcim_v1/python/`` as a reference
render. The editable PowerPoint masters in ``figures/jcim_v1/editable/`` are
built from the same figure functions by ``build_jcim_figures_pptx.py``, and
``export_jcim_figures_pdf.py`` exports PDFs from those masters.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
mpl.rcParams["svg.hashsalt"] = "chemtriage-jcim-v1"
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import (  # noqa: E402
    Circle,
    FancyArrowPatch,
    FancyBboxPatch,
    Polygon,
    Rectangle,
)


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts import chem_icons as ci  # noqa: E402

FIGURES = PROJECT / "figures" / "jcim_v1"
RENDERS = FIGURES / "python"  # reference renders; PDFs are exported from figures/jcim_v1/editable

SOL = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
H3 = "MEOR-S-Terra-S-Sol-v2"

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
DETERMINISTIC = "#ECEFF1"
PAPER = "#FCFDFD"
PAPER_LINE = "#AAB5BB"
# Aliases keep schematic colors tied to the system and action palettes above.
GOLD = STATE_COLOR["escalate"]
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


def figure_architectures() -> plt.Figure:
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


def toc_graphic() -> plt.Figure:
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


FIGURE_BUILDERS = {
    "figure3_architectures": figure_architectures,
    "toc_graphic": toc_graphic,
}

ALT_TEXT = {
    "figure3_architectures": "Two-panel architecture schematic. Compact single-model and fixed-committee paths each reduce a packet to one terminal label. The larger Ledger Router panel shows a paper-like requirement ledger in which Terra records established or unresolved row states, candidate approvals receive Sol verification, and a deterministic merge retains row states before approve, escalate, or reject.",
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


def manifest(output_paths: dict[str, list[str]]) -> dict[str, Any]:
    source_scope = {
        "figure3_architectures": "current implementation",
        "toc_graphic": "dataset lock and current Ledger Router implementation",
    }
    return {
        "schema_version": "chemconsensus_jcim_v1_figure_manifest_v1",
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
            }
            for stem in FIGURE_BUILDERS
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify that all declared figure files exist")
    args = parser.parse_args()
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
        fig = builder()
        output_paths[stem] = save_figure(fig, stem)
        plt.close(fig)
    manifest_path.write_text(
        json.dumps(manifest(output_paths), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(FIGURE_BUILDERS)} figure assets in PDF, SVG, and PNG.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
