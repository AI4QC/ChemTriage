"""Small vector pictograms for the ChemTriage figures.

Every icon is drawn in inch units around a data-space anchor, so it keeps its
shape on any axes aspect ratio and stays editable in PDF/SVG. ``s`` is the icon
height in inches (about 0.16-0.30 in at final print size). Icons carry no data;
they only label concepts that are also named in text.
"""

from __future__ import annotations

import numpy as np
import matplotlib as mpl
from matplotlib.lines import Line2D
from matplotlib.patches import Arc, Circle, FancyBboxPatch, Polygon, Rectangle, Wedge

INK = "#1B252B"
MUTED = "#66747C"
PAPER = "#FCFDFD"
PAPER_LINE = "#AAB5BB"
LIQUID = "#9DD7D3"


MIN_PT = 5.0  # smallest text allowed inside a pictogram; smaller glyph text is omitted


def _tr(ax, x, y):
    return ax.figure.dpi_scale_trans + mpl.transforms.ScaledTranslation(x, y, ax.transData)


def _line(ax, tr, xs, ys, color, lw, z, **kw):
    ax.add_line(Line2D(xs, ys, transform=tr, color=color, linewidth=lw, zorder=z,
                       solid_capstyle="round", solid_joinstyle="round", **kw))


def _poly(ax, tr, pts, face, edge, lw, z, closed=True):
    ax.add_patch(Polygon(pts, closed=closed, transform=tr, facecolor=face, edgecolor=edge,
                         linewidth=lw, zorder=z, joinstyle="round"))


def _rbox(ax, tr, x, y, w, h, r, face, edge, lw, z):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                transform=tr, facecolor=face, edgecolor=edge, linewidth=lw, zorder=z))


# ---------------------------------------------------------------- documents
def journal(ax, x, y, s, color="#3C6E9F", z=6, badge=None):
    """Stack of journal articles with a coloured title band (source publication)."""
    tr = _tr(ax, x, y)
    w, h = 0.74 * s, s
    for k, off in enumerate((0.12, 0.06, 0.0)):
        ox, oy = -w / 2 + off * s - 0.06 * s, -h / 2 + off * s - 0.06 * s
        _rbox(ax, tr, ox, oy, w, h, 0.03 * s, "white", PAPER_LINE if k < 2 else color, 0.7, z)
    ox, oy = -w / 2 - 0.06 * s, -h / 2 - 0.06 * s
    _rbox(ax, tr, ox + 0.08 * w, oy + 0.78 * h, 0.84 * w, 0.12 * h, 0.01 * s, color, "none", 0, z + 1)
    for fy in (0.62, 0.50, 0.38, 0.26):
        _line(ax, tr, [ox + 0.1 * w, ox + 0.9 * w], [oy + fy * h] * 2, PAPER_LINE, 0.6, z + 1)
    _line(ax, tr, [ox + 0.1 * w, ox + 0.5 * w], [oy + 0.14 * h] * 2, PAPER_LINE, 0.6, z + 1)
    if badge:
        ax.text(ox + w * 0.98, oy + 0.02 * h, badge, transform=tr, ha="center", va="center",
                fontsize=max(MIN_PT, 16 * s), fontweight="bold", color="white", zorder=z + 3,
                bbox=dict(boxstyle="round,pad=0.18,rounding_size=0.25", fc=color, ec="none"))


def record(ax, x, y, s, color=PAPER_LINE, z=6, fill=PAPER, lines=3, highlight=None):
    """Clipboard record (local laboratory record)."""
    tr = _tr(ax, x, y)
    w, h = 0.76 * s, s
    _rbox(ax, tr, -w / 2, -h / 2, w, h * 0.94, 0.05 * s, fill, color, 0.8, z)
    _rbox(ax, tr, -w * 0.2, h * 0.36, w * 0.4, h * 0.14, 0.03 * s, color, "none", 0, z + 1)
    ys = np.linspace(h * 0.2, -h * 0.3, lines)
    for i, yy in enumerate(ys):
        c = highlight if (highlight and i == 1) else PAPER_LINE
        lw = 1.4 if (highlight and i == 1) else 0.7
        _line(ax, tr, [-w * 0.32, w * 0.32], [yy, yy], c, lw, z + 1)


def ledger(ax, x, y, s, color="#6A4C93", states=("approve", "escalate", "approve"),
           state_colors=None, z=6):
    """Requirement ledger: clipboard whose rows each carry a state dot."""
    tr = _tr(ax, x, y)
    w, h = 0.8 * s, s
    _rbox(ax, tr, -w / 2, -h / 2, w, h * 0.94, 0.05 * s, "white", color, 0.9, z)
    _rbox(ax, tr, -w * 0.2, h * 0.36, w * 0.4, h * 0.14, 0.03 * s, color, "none", 0, z + 1)
    sc = state_colors or {"approve": "#2A8C82", "escalate": "#D9A423", "reject": "#5B6670"}
    for yy, st in zip(np.linspace(h * 0.18, -h * 0.30, len(states)), states):
        _line(ax, tr, [-w * 0.32, w * 0.08], [yy, yy], PAPER_LINE, 0.8, z + 1)
        ax.add_patch(Circle((w * 0.24, yy), 0.07 * s, transform=tr, facecolor=sc[st], edgecolor="none", zorder=z + 1))


# ---------------------------------------------------------------- agents
def chip(ax, x, y, s, label="", color="#3C6E9F", z=6, fontsize=None):
    """Language-model chip: rounded die with pins; label names the model tier."""
    tr = _tr(ax, x, y)
    b = 0.72 * s
    for k in (-0.25, 0.0, 0.25):
        for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if sx:
                _line(ax, tr, [sx * b / 2, sx * s / 2], [k * s, k * s], color, 0.9, z)
            else:
                _line(ax, tr, [k * s, k * s], [sy * b / 2, sy * s / 2], color, 0.9, z)
    _rbox(ax, tr, -b / 2, -b / 2, b, b, 0.12 * s, "white", color, 1.0, z + 1)
    _rbox(ax, tr, -b * 0.36, -b * 0.36, b * 0.72, b * 0.72, 0.07 * s, color, "none", 0, z + 2)
    fs = fontsize or min(7.0, 72 * b * 0.36 / max(1, len(label) * 0.62))
    if label and fs >= MIN_PT:
        ax.text(0, 0, label, transform=tr, ha="center", va="center", fontsize=fs,
                fontweight="bold", color="white", zorder=z + 3)


def person(ax, x, y, s, color=INK, z=6, goggles=True, coat="white"):
    """Chemist bust (human decision-maker) with lab coat and safety goggles."""
    tr = _tr(ax, x, y)
    ax.add_patch(Wedge((0, -0.5 * s), 0.46 * s, 0, 180, transform=tr, facecolor=coat,
                       edgecolor=color, linewidth=0.9, zorder=z))
    _line(ax, tr, [0, -0.1 * s, 0, 0.1 * s, 0], [-0.5 * s, -0.2 * s, -0.12 * s, -0.2 * s, -0.5 * s], color, 0.7, z + 1)
    ax.add_patch(Circle((0, 0.2 * s), 0.25 * s, transform=tr, facecolor="#F3E3D3", edgecolor=color,
                        linewidth=0.9, zorder=z + 1))
    if goggles:
        _rbox(ax, tr, -0.22 * s, 0.2 * s, 0.44 * s, 0.11 * s, 0.04 * s, "#BFE3EA", color, 0.7, z + 2)


def committee(ax, x, y, s, color="#9C7A52", labels=("P", "E", "A"), z=6):
    """Three role chips in a triangle (fixed committee)."""
    c = 0.48 * s
    for (dx, dy), lab in zip(((-0.3 * s, -0.2 * s), (0.3 * s, -0.2 * s), (0.0, 0.26 * s)), labels):
        _chip_offset(ax, x, y, dx, dy, c, lab, color, z)


def _chip_offset(ax, x, y, dx, dy, s, label, color, z):
    base = ax.figure.dpi_scale_trans + mpl.transforms.ScaledTranslation(x, y, ax.transData)
    off = mpl.transforms.Affine2D().translate(dx, dy) + base
    b = 0.72 * s
    for k in (-0.22, 0.22):
        for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if sx:
                ax.add_line(Line2D([sx * b / 2, sx * s / 2], [k * s, k * s], transform=off, color=color, lw=0.8, zorder=z))
            else:
                ax.add_line(Line2D([k * s, k * s], [sy * b / 2, sy * s / 2], transform=off, color=color, lw=0.8, zorder=z))
    ax.add_patch(FancyBboxPatch((-b / 2, -b / 2), b, b, boxstyle=f"round,pad=0,rounding_size={0.14 * s}",
                                transform=off, facecolor=color, edgecolor="white", linewidth=0.6, zorder=z + 1))
    if label and 72 * b * 0.42 >= MIN_PT:
        ax.text(0, 0, label, transform=off, ha="center", va="center", fontsize=72 * b * 0.42,
                fontweight="bold", color="white", zorder=z + 2)


# ---------------------------------------------------------------- lab objects
def flask(ax, x, y, s, color="#3C6E9F", z=6, liquid=LIQUID):
    tr = _tr(ax, x, y)
    h, w = s, 0.8 * s
    nl, nr = -0.1 * w, 0.1 * w
    pts = [(nl, h / 2), (nl, 0.08 * h), (-w / 2, -h / 2), (w / 2, -h / 2), (nr, 0.08 * h), (nr, h / 2)]
    _poly(ax, tr, [(-w * 0.36, -0.28 * h), (w * 0.36, -0.28 * h), (w / 2, -h / 2), (-w / 2, -h / 2)], liquid, "none", 0, z)
    _poly(ax, tr, pts, "none", color, 1.0, z + 1, closed=False)
    _line(ax, tr, [-w / 2, w / 2], [-h / 2, -h / 2], color, 1.0, z + 1)
    _line(ax, tr, [nl - 0.06 * w, nr + 0.06 * w], [h / 2, h / 2], color, 1.0, z + 1)


def burette(ax, x, y, s, color="#3C6E9F", z=6):
    """Titration: burette over a flask."""
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.05 * s, 0.05 * s, 0.1 * s, 0.45 * s, 0.02 * s, "white", color, 0.8, z)
    for yy in (0.4, 0.3, 0.2):
        _line(ax, tr, [-0.05 * s, 0.0], [yy * s] * 2, color, 0.5, z + 1)
    _line(ax, tr, [0, 0], [0.05 * s, -0.02 * s], color, 0.8, z)
    sub = tr
    h, w = 0.5 * s, 0.6 * s
    oy = -0.25 * s
    _poly(ax, sub, [(-w * 0.36, oy - 0.28 * h), (w * 0.36, oy - 0.28 * h), (w / 2, oy - h / 2), (-w / 2, oy - h / 2)], "#F2C7D6", "none", 0, z)
    _poly(ax, sub, [(-0.1 * w, oy + h / 2), (-0.1 * w, oy + 0.08 * h), (-w / 2, oy - h / 2), (w / 2, oy - h / 2), (0.1 * w, oy + 0.08 * h), (0.1 * w, oy + h / 2)], "none", color, 0.9, z + 1, closed=False)
    _line(ax, sub, [-w / 2, w / 2], [oy - h / 2] * 2, color, 0.9, z + 1)


def balance(ax, x, y, s, color=INK, z=6):
    """Quantity or amount: two-pan balance."""
    tr = _tr(ax, x, y)
    _line(ax, tr, [0, 0], [-0.42 * s, 0.36 * s], color, 1.0, z)
    _line(ax, tr, [-0.2 * s, 0.2 * s], [-0.44 * s, -0.44 * s], color, 1.2, z)
    _line(ax, tr, [-0.42 * s, 0.42 * s], [0.3 * s, 0.3 * s], color, 1.0, z)
    ax.add_patch(Circle((0, 0.38 * s), 0.05 * s, transform=tr, facecolor=color, edgecolor="none", zorder=z))
    for sx in (-1, 1):
        _line(ax, tr, [sx * 0.42 * s, sx * 0.28 * s], [0.3 * s, -0.08 * s], color, 0.6, z)
        _line(ax, tr, [sx * 0.42 * s, sx * 0.56 * s], [0.3 * s, -0.08 * s], color, 0.6, z)
        ax.add_patch(Wedge((sx * 0.42 * s, -0.08 * s), 0.15 * s, 180, 360, transform=tr,
                           facecolor="white", edgecolor=color, linewidth=0.9, zorder=z + 1))


def thermometer(ax, x, y, s, color=INK, fill="#C0504D", z=6):
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.09 * s, -0.25 * s, 0.18 * s, 0.72 * s, 0.09 * s, "white", color, 0.9, z)
    ax.add_patch(Circle((0, -0.32 * s), 0.17 * s, transform=tr, facecolor=fill, edgecolor=color, linewidth=0.9, zorder=z + 1))
    _rbox(ax, tr, -0.04 * s, -0.3 * s, 0.08 * s, 0.5 * s, 0.04 * s, fill, "none", 0, z + 2)
    for yy in (0.34, 0.22, 0.10):
        _line(ax, tr, [0.1 * s, 0.2 * s], [yy * s] * 2, color, 0.6, z)


def gauge(ax, x, y, s, color=INK, needle="#C0504D", z=6):
    """Pressure: dial gauge."""
    tr = _tr(ax, x, y)
    ax.add_patch(Circle((0, 0.04 * s), 0.4 * s, transform=tr, facecolor="white", edgecolor=color, linewidth=1.0, zorder=z))
    for a in np.linspace(200, -20, 6):
        r = np.deg2rad(a)
        _line(ax, tr, [0.3 * s * np.cos(r), 0.37 * s * np.cos(r)],
              [0.04 * s + 0.3 * s * np.sin(r), 0.04 * s + 0.37 * s * np.sin(r)], color, 0.6, z + 1)
    r = np.deg2rad(40)
    _line(ax, tr, [0, 0.28 * s * np.cos(r)], [0.04 * s, 0.04 * s + 0.28 * s * np.sin(r)], needle, 1.1, z + 2)
    ax.add_patch(Circle((0, 0.04 * s), 0.05 * s, transform=tr, facecolor=color, edgecolor="none", zorder=z + 3))
    _rbox(ax, tr, -0.07 * s, -0.5 * s, 0.14 * s, 0.14 * s, 0.01 * s, color, "none", 0, z)


def cylinder(ax, x, y, s, color=INK, fill="#DCE7EE", z=6, label=""):
    """Gas cylinder (atmosphere / purge gas)."""
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.2 * s, -0.5 * s, 0.4 * s, 0.78 * s, 0.18 * s, fill, color, 0.9, z)
    _rbox(ax, tr, -0.08 * s, 0.28 * s, 0.16 * s, 0.1 * s, 0.01 * s, color, "none", 0, z)
    _line(ax, tr, [-0.14 * s, 0.14 * s], [0.44 * s, 0.44 * s], color, 1.1, z)
    _line(ax, tr, [0, 0], [0.38 * s, 0.44 * s], color, 1.0, z)
    if label and 16 * s >= MIN_PT:
        ax.text(0, -0.1 * s, label, transform=tr, ha="center", va="center", fontsize=16 * s,
            color=color, fontweight="bold", zorder=z + 1)


def snowflake(ax, x, y, s, color="#3C6E9F", z=6):
    """Cold storage or low temperature."""
    tr = _tr(ax, x, y)
    for a in range(0, 360, 60):
        r = np.deg2rad(a)
        ex, ey = np.cos(r) * 0.45 * s, np.sin(r) * 0.45 * s
        _line(ax, tr, [0, ex], [0, ey], color, 1.0, z)
        mx, my = np.cos(r) * 0.28 * s, np.sin(r) * 0.28 * s
        for b in (a + 40, a - 40):
            rb = np.deg2rad(b)
            _line(ax, tr, [mx, mx + np.cos(rb) * 0.14 * s], [my, my + np.sin(rb) * 0.14 * s], color, 0.8, z)


def spectrum(ax, x, y, s, color=INK, trace="#6A4C93", z=6):
    """Characterization / analysis: axes with a spectrum trace."""
    tr = _tr(ax, x, y)
    _line(ax, tr, [-0.42 * s, -0.42 * s, 0.45 * s], [0.4 * s, -0.4 * s, -0.4 * s], color, 0.9, z)
    xs = np.linspace(-0.38, 0.42, 60)
    ys = -0.34 + 0.55 * np.exp(-((xs + 0.1) / 0.05) ** 2) + 0.3 * np.exp(-((xs - 0.22) / 0.04) ** 2)
    _line(ax, tr, xs * s, ys * s, trace, 0.9, z)


def autoclave(ax, x, y, s, color=INK, z=6):
    """Pressure vessel with gauge."""
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.3 * s, -0.5 * s, 0.6 * s, 0.62 * s, 0.1 * s, "#EEF3F6", color, 0.9, z)
    _rbox(ax, tr, -0.36 * s, 0.1 * s, 0.72 * s, 0.1 * s, 0.02 * s, color, "none", 0, z + 1)
    ax.add_patch(Circle((0, 0.36 * s), 0.14 * s, transform=tr, facecolor="white", edgecolor=color, linewidth=0.8, zorder=z + 1))
    _line(ax, tr, [0, 0], [0.2 * s, 0.22 * s], color, 0.8, z)
    _line(ax, tr, [0, 0.08 * s], [0.36 * s, 0.42 * s], "#C0504D", 0.9, z + 2)


# ---------------------------------------------------------------- concepts
def lock(ax, x, y, s, color=INK, z=6):
    """Closed packet: no external retrieval."""
    tr = _tr(ax, x, y)
    ax.add_patch(Arc((0, 0.08 * s), 0.46 * s, 0.6 * s, theta1=0, theta2=180, transform=tr,
                     edgecolor=color, linewidth=1.2, zorder=z))
    _line(ax, tr, [-0.23 * s, -0.23 * s], [0.08 * s, -0.02 * s], color, 1.2, z)
    _line(ax, tr, [0.23 * s, 0.23 * s], [0.08 * s, -0.02 * s], color, 1.2, z)
    _rbox(ax, tr, -0.34 * s, -0.5 * s, 0.68 * s, 0.5 * s, 0.06 * s, color, "none", 0, z + 1)
    ax.add_patch(Circle((0, -0.24 * s), 0.07 * s, transform=tr, facecolor="white", edgecolor="none", zorder=z + 2))


def magnifier(ax, x, y, s, color=INK, z=6):
    tr = _tr(ax, x, y)
    ax.add_patch(Circle((-0.08 * s, 0.08 * s), 0.3 * s, transform=tr, facecolor="white", edgecolor=color, linewidth=1.2, zorder=z))
    _line(ax, tr, [0.14 * s, 0.42 * s], [-0.14 * s, -0.42 * s], color, 2.0, z)


def target(ax, x, y, s, color=INK, z=6):
    """Class-balanced accuracy."""
    tr = _tr(ax, x, y)
    for r, fc in ((0.45, "white"), (0.3, "white"), (0.14, color)):
        ax.add_patch(Circle((0, 0), r * s, transform=tr, facecolor=fc, edgecolor=color, linewidth=0.9, zorder=z))
    _line(ax, tr, [0.02 * s, 0.5 * s], [0.02 * s, 0.5 * s], color, 0.9, z + 1)


def shield(ax, x, y, s, color="#C0504D", z=6, mark="!"):
    """Unsafe release (approval without evidence)."""
    tr = _tr(ax, x, y)
    pts = [(0, 0.5 * s), (0.4 * s, 0.36 * s), (0.36 * s, -0.1 * s), (0, -0.5 * s), (-0.36 * s, -0.1 * s), (-0.4 * s, 0.36 * s)]
    _poly(ax, tr, pts, color, "none", 0, z)
    ax.text(0, 0.0, mark, transform=tr, ha="center", va="center", fontsize=max(MIN_PT, 36 * s),
            fontweight="bold", color="white", zorder=z + 1)


def blocked(ax, x, y, s, color="#5B6670", z=6):
    """Over-refusal: a supported plan is held."""
    tr = _tr(ax, x, y)
    ang = np.deg2rad(np.arange(22.5, 360, 45))
    _poly(ax, tr, list(zip(0.46 * s * np.cos(ang), 0.46 * s * np.sin(ang))), color, "none", 0, z)
    _line(ax, tr, [-0.24 * s, 0.24 * s], [0, 0], "white", 2.0, z + 1)


def coins(ax, x, y, s, color="#9C7A52", z=6):
    """Estimated cost."""
    tr = _tr(ax, x, y)
    for k in range(3):
        yy = -0.36 * s + k * 0.2 * s
        ax.add_patch(mpl.patches.Ellipse((0, yy), 0.7 * s, 0.24 * s, transform=tr, facecolor="#F1D9A6",
                                         edgecolor=color, linewidth=0.8, zorder=z + k))
    if 22 * s >= MIN_PT:
        ax.text(0, 0.04 * s, "$", transform=tr, ha="center", va="center", fontsize=22 * s,
                fontweight="bold", color=color, zorder=z + 4)


def calls(ax, x, y, s, color=INK, z=6):
    """Model calls: speech bubble with dots."""
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.45 * s, -0.22 * s, 0.9 * s, 0.6 * s, 0.14 * s, "white", color, 0.9, z)
    _poly(ax, tr, [(-0.2 * s, -0.22 * s), (-0.3 * s, -0.46 * s), (0.0, -0.22 * s)], "white", color, 0.9, z)
    _line(ax, tr, [-0.19 * s, 0.01 * s], [-0.22 * s, -0.22 * s], "white", 1.2, z + 1)
    for dx in (-0.2, 0, 0.2):
        ax.add_patch(Circle((dx * s, 0.08 * s), 0.05 * s, transform=tr, facecolor=color, edgecolor="none", zorder=z + 1))


def donut(ax, x, y, s, frac=0.9, color=INK, z=6):
    """Coverage."""
    tr = _tr(ax, x, y)
    ax.add_patch(Wedge((0, 0), 0.45 * s, 90 - 360 * frac, 90, width=0.17 * s, transform=tr,
                       facecolor=color, edgecolor="none", zorder=z))
    ax.add_patch(Wedge((0, 0), 0.45 * s, 90, 90 + 360 * (1 - frac), width=0.17 * s, transform=tr,
                       facecolor="#D5DCE0", edgecolor="none", zorder=z))


def trace(ax, x, y, s, color=INK, z=6):
    """Error trace: branching path."""
    tr = _tr(ax, x, y)
    _line(ax, tr, [-0.45 * s, -0.1 * s, 0.4 * s], [0, 0, 0.3 * s], color, 0.9, z)
    _line(ax, tr, [-0.1 * s, 0.4 * s], [0, -0.3 * s], color, 0.9, z)
    for px, py, fc in ((-0.45, 0, color), (-0.1, 0, "white"), (0.4, 0.3, "white"), (0.4, -0.3, "#C0504D")):
        ax.add_patch(Circle((px * s, py * s), 0.09 * s, transform=tr, facecolor=fc, edgecolor=color, linewidth=0.8, zorder=z + 1))


def text_lines(ax, x, y, s, color=INK, z=6, mark="Aa"):
    """Wording audit: text snippet with a label cue."""
    tr = _tr(ax, x, y)
    _rbox(ax, tr, -0.45 * s, -0.4 * s, 0.9 * s, 0.8 * s, 0.08 * s, "white", color, 0.8, z)
    if 20 * s >= MIN_PT:
        ax.text(-0.26 * s, 0.14 * s, mark, transform=tr, ha="center", va="center", fontsize=20 * s,
                fontweight="bold", color=color, zorder=z + 1)
    for yy, x1 in ((-0.1, 0.3), (-0.24, 0.12)):
        _line(ax, tr, [-0.34 * s, x1 * s], [yy * s] * 2, PAPER_LINE, 0.8, z + 1)


def web_off(ax, x, y, s, color=INK, z=6):
    """No external retrieval: globe with a slash."""
    tr = _tr(ax, x, y)
    ax.add_patch(Circle((0, 0), 0.4 * s, transform=tr, facecolor="white", edgecolor=color, linewidth=0.9, zorder=z))
    ax.add_patch(mpl.patches.Ellipse((0, 0), 0.36 * s, 0.8 * s, transform=tr, facecolor="none", edgecolor=color, linewidth=0.6, zorder=z))
    _line(ax, tr, [-0.4 * s, 0.4 * s], [0, 0], color, 0.6, z)
    _line(ax, tr, [-0.42 * s, 0.42 * s], [-0.42 * s, 0.42 * s], "#C0504D", 1.3, z + 1)


CATEGORY_ICON = {
    "quantity": balance,
    "vessel": autoclave,
    "atmosphere": cylinder,
    "cold": snowflake,
    "characterization": spectrum,
    "thermal": thermometer,
    "pressure": gauge,
    "concentration": burette,
}


def held_run(ax, x, y, s, color="#2A8C82", stop="#5B6670", z=6):
    """Over-refusal: a supportable run (flask) held by a stop badge."""
    flask(ax, x, y, s, color=color, z=z)
    base = ax.figure.dpi_scale_trans + mpl.transforms.ScaledTranslation(x, y, ax.transData)
    off = mpl.transforms.Affine2D().translate(0.32 * s, -0.28 * s) + base
    ang = np.deg2rad(np.arange(22.5, 360, 45))
    ax.add_patch(Polygon(list(zip(0.24 * s * np.cos(ang), 0.24 * s * np.sin(ang))), closed=True, transform=off,
                         facecolor=stop, edgecolor="white", linewidth=0.6, zorder=z + 3))
    ax.add_line(Line2D([-0.12 * s, 0.12 * s], [0, 0], transform=off, color="white", linewidth=1.1, zorder=z + 4))
