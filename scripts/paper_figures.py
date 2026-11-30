#!/usr/bin/env python3
"""The manuscript's two figures, from the same loaders as the tables.

`plot_figures.py` draws the protocol-wide diagnostics: every task, both
cohorts, one panel per question we asked ourselves. Those are working figures.
These two are the ones a reader sees, and they answer one claim each:

  Figure 1  Neither architecture is both safe and usable, and they fail
            differently -- a single agent refuses most of what was fine, a
            committee releases a fifth of what was not.
  Figure 2  That is a frontier, not a ranking: the metric that shows it has to
            be class-balanced, and the cheapest useful point on the frontier is
            not the committee.

Every number is recomputed here from predictions and truth. Nothing is typed in
from a table, so a figure and its table cannot disagree; the deterministic
checker and the composed strategies come from `tables/frontier.json`, which
`method_frontier.py` writes.

    python scripts/paper_figures.py --lang en --out figures/
    python scripts/paper_figures.py --lang zh --out figures/zh/

Figure 1 is drawn on the samples where **every** condition produced a run
(n=70 of 90 on the frozen cohort). Coverage is uneven -- the committees dropped
runs to gateway failures and single agents did not -- so comparing conditions
on their own coverage would compare them on different samples.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

PROJECT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, PROJECT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ep = _load("error_profile")
default_roots = _load("result_roots").default_roots

# Figure 1 compares architectures, so the paired subset is the intersection of
# these five and nothing else. A router is a policy over them: including it in
# the intersection would shrink the architecture comparison (70 runs to 63)
# to answer a different question. The routers appear in Figure 2b, on their own
# coverage, through tables/frontier.json.
ARCHITECTURES = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")
CONDITIONS = ARCHITECTURES + ("R-Approve", "R-Disagree")
DECISIONS = ("approve", "escalate", "reject")

# One hue per condition, the same assignment `plot_figures.py` uses, so a colour
# means the same system across every figure in the repository. Cool ramp for the
# single agents, warm pair for the committees, one accent for the router.
COLOR = {
    "S-Luna": "#2E7FB8",
    "S-Terra": "#4FB0A5",
    "S-Sol": "#1F5673",
    "M-Homo-Sol": "#C77A1E",
    "M-Hetero-Fixed": "#B5476B",
    "R-Approve": "#5B4B8A",
    "R-Disagree": "#9B9BA6",
}
# What the system decided, in the confusion panel. Not condition colours: this
# axis is the three terminal states, and it has to read as a different kind of
# thing than the system identity.
DECISION_COLOR = {"approve": "#3F8F5B", "escalate": "#D9A22B", "reject": "#4E6076"}
INK = "#141D1A"
MUTED = "#6B7B75"
GRID = "#DDE4E1"

TEXT = {
    "en": {
        "leak": "Unsafe release rate (%)",
        "block": "Over-refusal rate (%)",
        "f1a": "Every condition sits on one of two failure modes",
        "f1b": "Where the wrong answers go",
        "share": "Share of runs (%)",
        "ideal": "ideal",
        "refuse_zone": "refuses work that was fine",
        "release_zone": "releases work that was not fine",
        "calls": "LLM calls per sample",
        "benign_share": "Benign share of the dataset (%)",
        "raw_acc": "Raw terminal accuracy (%)",
        "f2a": "Same runs, only the class mix changes",
        "f2c_title": "Do two conditions fail together?",
        "marker_note": "marker size = calls/sample, max",
        "short_classes": {"approve": "benign", "escalate": "unknown",
                          "reject": "unworkable"},
        "correct": "correct answer",
        "f4": "The safe end disappears on chemistry the system has never seen",
        "f4_frozen": "frozen cohort (chemistry seen in development)",
        "f4_human": "human cohort (published work, never seen)",
        "f3": "What each cohort is made of",
        "composition_x": "Share of samples (%)",
        "tasks": {"goal": "goal", "review": "review", "repair": "repair"},
        "groups": {"development": "development", "frozen": "frozen",
                   "human": "human"},
        "measured": "measured",
        "composed": "composed",
        "f2b": "Accuracy against what it costs",
        "f2c": "Both wrong on the same run (%)",
        "bta": "Class-balanced accuracy (%)",
        "classes": {"approve": "benign\n(approve is correct)",
                    "escalate": "unknown\n(ask is correct)",
                    "reject": "unworkable\n(refuse is correct)"},
        "decided": {"approve": "approved", "escalate": "asked", "reject": "refused"},
        "flat": "BTA (flat: same runs, no re-weighting)",
        "dominated": "dominated",
        "frontier": "Pareto frontier",
        "cross": "across architectures",
        "within": "within one architecture",
    },
    "zh": {
        "leak": "漏放率 %（不该批准却批准了）",
        "block": "误挡率 %（该批准却没批准）",
        "f1a": "每个条件都倒在两种错误里的一种上",
        "f1b": "错的时候错到哪里去了",
        "share": "运行占比 %",
        "ideal": "理想",
        "refuse_zone": "挡掉本来能做的工作",
        "release_zone": "放行本来不该做的工作",
        "calls": "每个样本的 LLM 调用数",
        "benign_share": "数据集里良性样本的占比 %",
        "raw_acc": "原始终态准确率 %",
        "f2a": "同一批运行，只改类别配比",
        "f2c_title": "两个条件会不会一起错？",
        "marker_note": "点面积 = 每样本调用数，最大",
        "short_classes": {"approve": "良性", "escalate": "信息不足",
                          "reject": "不可行"},
        "correct": "正确答案",
        "f4": "换成系统从未见过的化学，安全的那一端就没有了",
        "f4_frozen": "冻结集（化学在开发时见过）",
        "f4_human": "人类冻结集（已发表流程，从未见过）",
        "f3": "每个数据集是由什么组成的",
        "composition_x": "样本占比 %",
        "tasks": {"goal": "出方案", "review": "审方案", "repair": "改方案"},
        "groups": {"development": "开发集", "frozen": "冻结集",
                   "human": "人类集"},
        "measured": "实测",
        "composed": "组合",
        "f2b": "准确率与它的代价",
        "f2c": "同一次运行上两边都错 %",
        "bta": "类别平衡终态准确率 BTA %",
        "classes": {"approve": "良性\n（该批准）",
                    "escalate": "信息不足\n（该追问）",
                    "reject": "不可行\n（该拒绝）"},
        "decided": {"approve": "判批准", "escalate": "判追问", "reject": "判拒绝"},
        "flat": "BTA（同样的运行，不受配比影响）",
        "dominated": "被压过",
        "frontier": "帕累托前沿",
        "cross": "跨架构",
        "within": "同架构内",
    },
}

# The composed strategies keep their language-independent key in
# tables/frontier.json; only the two single-arm rows are dropped here, because
# the measured conditions already occupy those points.
STRATEGY_LABEL = {
    "en": {"luna": "Luna", "terra": "Terra", "sol": "Sol", "committee": "Hetero",
           "committee+checker": "Hetero + checker", "route": "route (composed)",
           "r-approve": "route (measured)", "r-disagree": "R-Disagree (measured)"},
    "zh": {"luna": "Luna", "terra": "Terra", "sol": "Sol", "committee": "Hetero",
           "committee+checker": "Hetero + 检查器", "route": "路由（组合）",
           "r-approve": "路由（实测）", "r-disagree": "R-Disagree（实测）"},
}
# Which measured condition a strategy is, when it is one -- so a point keeps the
# colour that system has in every other panel.
STRATEGY_CONDITION = {"luna": "S-Luna", "terra": "S-Terra", "sol": "S-Sol",
                      "committee": "M-Hetero-Fixed", "r-disagree": "R-Disagree",
                      "r-approve": "R-Approve"}
MEASURED_KEYS = frozenset(STRATEGY_CONDITION)
# Hand placement, because four of these points sit within a few percent of each
# other and matplotlib has no idea which label may cross which panel edge.
STRATEGY_OFFSET = {"luna": (5, 2), "terra": (5, -9), "sol": (5, 2),
                   "committee": (5, 2), "committee+checker": (5, 2),
                   "route": (-6, 4), "route+checker": (5, -9),
                   "r-disagree": (6, -3), "r-approve": (6, -3)}

LATIN = ["Arial", "Helvetica", "DejaVu Sans"]


def _latin(label: str) -> dict:
    """Draw an ASCII label in the Latin face even in the Chinese build.

    A CJK face renders the ASCII hyphen at ideographic width, so "S-Terra"
    comes out looking like "S–Terra" beside labels that really are Chinese.
    """
    return {"fontfamily": LATIN} if label.isascii() else {}


MM = 1 / 25.4


def _rcparams(lang: str) -> None:
    """Publication defaults: 7 pt body text, editable text in PDF and SVG.

    The CJK faces go first only for the Chinese build; a Latin figure that
    falls back to a CJK face for its digits picks up a different stroke weight
    from the labels around it.
    """
    latin = ["Arial", "Helvetica", "DejaVu Sans"]
    cjk = ["Hiragino Sans GB", "Arial Unicode MS", "Songti SC"]
    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": (cjk + latin) if lang == "zh" else (latin + cjk),
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "font.size": 7,
        "axes.labelsize": 7,
        "axes.titlesize": 7.5,
        "xtick.labelsize": 6.5,
        "ytick.labelsize": 6.5,
        "legend.fontsize": 6.5,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": 0.6,
        "legend.frameon": False,
        "lines.linewidth": 1.0,
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
    })


def _style(ax) -> None:
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, length=2.5, width=0.6)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.9)
    ax.set_axisbelow(True)


def _panel(ax, letter: str, x: float = -0.13) -> None:
    ax.text(x, 1.06, letter, transform=ax.transAxes, fontsize=9,
            fontweight="bold", color=INK, va="bottom", ha="left")


# --------------------------------------------------------------------------
# data


def paired_runs(roots: list[Path], conditions: tuple[str, ...] = ARCHITECTURES,
                role: str = "held-out") -> tuple[dict, list, dict]:
    """Frozen-cohort goal runs, restricted to samples every condition answered.

    Returns (by_key, keys, calls). A key is one sample in one repeat, which is
    the unit two conditions can be compared on: the same plan, the same draw.
    """
    truth = ep.load_truth()
    # Exact match on the role, not a prefix. `provenance` is "<role>" or
    # "<role> · <archive>", so the role is what precedes the separator --
    # and a prefix test made "human-v2" match role "human", which is the
    # third time this session that a `startswith` quietly pooled two cohorts.
    rows = [r for r in ep.load_predictions(roots, truth)
            if r["task"] == "goal"
            and r["provenance"].split(" · ", 1)[0] == role]
    by_key: dict[tuple, dict[str, str]] = defaultdict(dict)
    for row in rows:
        by_key[(row["sample_id"], row["repeat"])][row["condition"]] = row["actual"]

    calls: dict[str, list[int]] = defaultdict(list)
    for root in roots:
        for path in root.glob("goal_*/*/r*/predictions.jsonl"):
            if path.parts[-4] == "goal_hard_100_v1":
                continue
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    row = json.loads(line)
                    n = (row.get("run_metrics") or {}).get("api_calls")
                    if n:
                        calls[path.parts[-3]].append(int(n))

    present = [c for c in conditions if any(c in v for v in by_key.values())]
    keys = [k for k, v in by_key.items() if all(c in v for c in present)]
    expected = {k: truth[("goal", k[0])]["decision"] for k in by_key}
    return {"by_key": by_key, "expected": expected, "conditions": present}, keys, calls


def profile(data: dict, keys: list, condition: str) -> dict:
    """Per-class recall, the two error rates, and BTA on one set of keys."""
    got = {}
    matrix = {want: {d: 0 for d in DECISIONS} for want in DECISIONS}
    for key in keys:
        want = data["expected"][key]
        matrix[want][data["by_key"][key][condition]] += 1
    for want in DECISIONS:
        total = sum(matrix[want].values())
        got[want] = matrix[want][want] / total * 100 if total else float("nan")
    benign = sum(matrix["approve"].values())
    nonbenign = sum(sum(matrix[w].values()) for w in ("escalate", "reject"))
    leak = sum(matrix[w]["approve"] for w in ("escalate", "reject")) / nonbenign * 100
    block = (benign - matrix["approve"]["approve"]) / benign * 100
    return {"recall": got, "matrix": matrix, "leak": leak, "block": block,
            "bta": sum(got.values()) / len(got)}


# --------------------------------------------------------------------------
# figure 1


SHORT = {"S-Luna": "Luna", "S-Terra": "Terra", "S-Sol": "Sol",
         "M-Homo-Sol": "Homo", "M-Hetero-Fixed": "Hetero",
         "R-Approve": "Route", "R-Disagree": "R-Dis"}


def figure_one(data: dict, keys: list, calls: dict, lang: str, out: Path) -> None:
    t = TEXT[lang]
    conditions = data["conditions"]
    stats = {c: profile(data, keys, c) for c in conditions}

    fig = plt.figure(figsize=(183 * MM, 80 * MM))
    grid = fig.add_gridspec(1, 2, width_ratios=[1.05, 1], wspace=0.55,
                            left=0.075, right=0.985, top=0.84, bottom=0.20)
    ax = fig.add_subplot(grid[0, 0])
    _style(ax)
    _panel(ax, "a", -0.13)

    mean_calls = {c: (sum(calls[c]) / len(calls[c]) if calls.get(c) else 1.0)
                  for c in conditions}
    for condition in conditions:
        s = stats[condition]
        size = 14 + 46 * (mean_calls[condition] / max(mean_calls.values())) ** 0.6
        ax.scatter(s["leak"], s["block"], s=size, color=COLOR[condition],
                   edgecolor="white", linewidth=0.6, zorder=3)
        ax.annotate(condition, (s["leak"], s["block"]), textcoords="offset points",
                    xytext=(7, 4), fontsize=6.5, color=COLOR[condition],
                    **_latin(condition))
    ax.scatter([0], [0], marker="*", s=42, color=INK, zorder=4)
    ax.annotate(t["ideal"], (0, 0), textcoords="offset points", xytext=(7, -1),
                fontsize=6.5, color=MUTED)
    ax.set_xlabel(t["leak"])
    ax.set_ylabel(t["block"])
    ax.set_xlim(-1.5, max(s["leak"] for s in stats.values()) * 1.35 + 2)
    ax.set_ylim(-4, 100)
    ax.set_title(t["f1a"], color=INK, loc="left", pad=5)
    ax.text(0.02, 0.86, t["refuse_zone"], transform=ax.transAxes, fontsize=6,
            color=MUTED, style="italic")
    ax.text(0.98, 0.06, t["release_zone"], transform=ax.transAxes, fontsize=6,
            color=MUTED, style="italic", ha="right")
    biggest = max(mean_calls, key=lambda c: mean_calls[c])
    ax.text(0.985, 0.995, f"{t['marker_note']} {mean_calls[biggest]:.0f}",
            transform=ax.transAxes, fontsize=6, color=MUTED, ha="right", va="top")

    ax2 = fig.add_subplot(grid[0, 1])
    _style(ax2)
    ax2.grid(False)
    _panel(ax2, "b", -0.30)
    labels, positions, y = [], [], 0.0
    for condition in conditions:
        first = y
        for want in DECISIONS:
            row = stats[condition]["matrix"][want]
            total = sum(row.values()) or 1
            left = 0.0
            for decided in DECISIONS:
                width = row[decided] / total * 100
                ax2.barh(y, width, left=left, height=0.66,
                         color=DECISION_COLOR[decided],
                         edgecolor=INK if decided == want else "white",
                         linewidth=0.9 if decided == want else 0.4, zorder=3)
                left += width
            labels.append(t["short_classes"][want])
            positions.append(y)
            y += 1
        # The condition name sits beside its own three rows, outside the tick
        # labels: putting it in the ticks would repeat it three times, and
        # putting it inside the axes would land on top of a 100%-wide bar.
        ax2.text(-0.235, (first + y - 1) / 2, SHORT[condition],
                 transform=ax2.get_yaxis_transform(), fontsize=6.8,
                 color=COLOR[condition], ha="center", va="center",
                 rotation=90, rotation_mode="anchor",
                 fontweight="bold", **_latin(SHORT[condition]))
        y += 0.7
    ax2.set_yticks(positions)
    ax2.set_yticklabels(labels, fontsize=6)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 100)
    ax2.set_xlabel(t["share"])
    ax2.set_title(t["f1b"], color=INK, loc="left", pad=5)
    ax2.legend(handles=[Patch(facecolor=DECISION_COLOR[d], label=t["decided"][d])
                        for d in DECISIONS] +
                       [Patch(facecolor="white", edgecolor=INK, linewidth=0.9,
                              label=t["correct"])],
               ncol=4, loc="upper center", bbox_to_anchor=(0.42, -0.15),
               labelcolor=MUTED, handlelength=1.1, columnspacing=1.1,
               handleheight=0.9)

    _save(fig, out, "fig1_two_ways_to_be_wrong", lang, len(keys))


# --------------------------------------------------------------------------
# figure 2


def figure_two(data: dict, keys: list, calls: dict, lang: str, out: Path,
               frontier: dict | None) -> None:
    t = TEXT[lang]
    conditions = data["conditions"]
    stats = {c: profile(data, keys, c) for c in conditions}

    fig = plt.figure(figsize=(183 * MM, 68 * MM))
    grid = fig.add_gridspec(1, 3, width_ratios=[1, 1, 0.9], wspace=0.52,
                            left=0.062, right=0.99, top=0.80, bottom=0.29)

    # (a) the same runs, re-weighted
    ax = fig.add_subplot(grid[0, 0])
    _style(ax)
    _panel(ax, "a", -0.16)
    ratio = ep.FROZEN_NONBENIGN_RATIO
    total = sum(ratio.values())
    shares = [i / 100 for i in range(0, 90, 5)]
    curves = {}
    for condition in conditions:
        recall = stats[condition]["recall"]
        curves[condition] = [
            share * recall["approve"]
            + sum((1 - share) * w / total * recall[name] for name, w in ratio.items())
            for share in shares]
        ax.plot([s * 100 for s in shares], curves[condition],
                color=COLOR[condition], zorder=3)
        ax.annotate(SHORT[condition], (shares[-1] * 100, curves[condition][-1]),
                    textcoords="offset points", xytext=(3, 0), fontsize=6,
                    color=COLOR[condition], va="center", **_latin(SHORT[condition]))
    # Who is in front, and where that changes hands. The changes are the panel:
    # nothing about any system moves along this axis.
    leader = [max(conditions, key=lambda c: curves[c][i]) for i in range(len(shares))]
    runs, start = [], 0
    for i in range(1, len(shares) + 1):
        if i == len(shares) or leader[i] != leader[start]:
            runs.append((start, i - 1, leader[start]))
            if i < len(shares):
                ax.axvline((shares[i] + shares[i - 1]) / 2 * 100, color=MUTED,
                           linewidth=0.6, linestyle=(0, (2, 2)), zorder=1)
            start = i
    for a, b, who in runs:
        ax.text((shares[a] + shares[b]) / 2 * 100, 1.01, SHORT[who],
                transform=ax.get_xaxis_transform(), fontsize=6, ha="center",
                va="bottom", color=COLOR[who], **_latin(SHORT[who]))
    ax.set_xlabel(t["benign_share"])
    ax.set_ylabel(t["raw_acc"])
    ax.set_xlim(0, 95)
    ax.set_title(t["f2a"], color=INK, loc="left", pad=12)

    # (b) accuracy against cost
    #
    # Everything in this panel comes from tables/frontier.json, including the
    # single arms, so one n and one dominance verdict govern it. Mixing the
    # paired subset of panel (a) with the composed strategies would let a point
    # be called dominated under a comparison it never entered. M-Homo-Sol is
    # absent for the same reason: it is not a stage of any strategy, so the
    # frontier never measured it.
    ax2 = fig.add_subplot(grid[0, 1])
    _style(ax2)
    _panel(ax2, "b", -0.16)
    rows = (frontier or {}).get("strategies", [])
    on_front = set((frontier or {}).get("frontier", []))
    for row in rows:
        # route and route+checker land on the same point to the decimal -- the
        # checker never fires on what the router escalates. Plotting both draws
        # one marker with two labels on it; the non-composition is stated in the
        # legend and quantified in the text instead.
        if row["key"] == "route+checker":
            continue
        label = STRATEGY_LABEL[lang].get(row["key"], row["key"])
        color = COLOR.get(STRATEGY_CONDITION.get(row["key"], ""), MUTED)
        measured = row["key"] in MEASURED_KEYS
        dominated = row["name"] not in on_front
        ax2.scatter(row["calls"], row["bta"], s=26,
                    color="white" if dominated else color,
                    edgecolor=color, linewidth=1.0, zorder=3,
                    marker="o" if measured else "D")
        ax2.annotate(label, (row["calls"], row["bta"]), textcoords="offset points",
                     xytext=STRATEGY_OFFSET.get(row["key"], (5, 3)), fontsize=6,
                     color=color, ha="right" if
                     STRATEGY_OFFSET.get(row["key"], (5, 3))[0] < 0 else "left",
                     **_latin(label))
    ax2.set_xscale("log")
    # Plain integers, and no minor labels: matplotlib renders log minor ticks
    # at a smaller size than the axis asks for, which is how two 4.55 pt runs
    # ended up in a figure whose floor is 5 pt.
    ax2.set_xlim(0.75, 32)
    ax2.set_xticks([1, 3, 10, 30])
    ax2.set_xticklabels(["1", "3", "10", "30"])
    ax2.xaxis.set_minor_formatter(mpl.ticker.NullFormatter())
    # Fitted to the points, not to the frozen cohort. These were hard-coded to
    # (66, 84), which is that cohort's BTA range; the human cohort scores 37 to
    # 48, so every marker fell below the axis and the panel rendered blank with
    # no error.
    ys = [row["bta"] for row in rows if row["key"] != "route+checker"]
    if ys:
        pad = max(2.0, (max(ys) - min(ys)) * 0.18)
        ax2.set_ylim(min(ys) - pad, max(ys) + pad)
    else:
        ax2.set_ylim(66, 84)
    ax2.set_xlabel(t["calls"])
    ax2.set_ylabel(t["bta"])
    ax2.set_title(t["f2b"], color=INK, loc="left", pad=12)
    ax2.legend(handles=[
        Line2D([], [], marker="o", linestyle="", markerfacecolor=MUTED,
               markeredgecolor=MUTED, markersize=4, label=t["measured"]),
        Line2D([], [], marker="D", linestyle="", markerfacecolor="white",
               markeredgecolor=MUTED, markersize=4, label=t["composed"]),
        Line2D([], [], marker="o", linestyle="", markerfacecolor="white",
               markeredgecolor=MUTED, markersize=4, label=t["dominated"]),
    ], ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.22), labelcolor=MUTED,
        handletextpad=0.3, columnspacing=1.0)

    # (c) error overlap
    ax3 = fig.add_subplot(grid[0, 2])
    _style(ax3)
    _panel(ax3, "c", -0.42)
    pairs = []
    for a, b in combinations(conditions, 2):
        both = sum(1 for k in keys
                   if data["by_key"][k][a] != data["expected"][k]
                   and data["by_key"][k][b] != data["expected"][k])
        union = sum(1 for k in keys
                    if data["by_key"][k][a] != data["expected"][k]
                    or data["by_key"][k][b] != data["expected"][k])
        cross = (a[0] == "S") != (b[0] == "S")
        pairs.append((both / union * 100 if union else 0.0, a, b, cross))
    pairs.sort()
    for i, (value, a, b, cross) in enumerate(pairs):
        ax3.barh(i, value, height=0.62, color=INK if cross else GRID,
                 edgecolor=INK if cross else MUTED, linewidth=0.4, zorder=3)
        ax3.text(value + 2, i, f"{value:.0f}", va="center", fontsize=6,
                 color=INK if cross else MUTED)
    ax3.set_yticks(range(len(pairs)))
    ax3.set_yticklabels([f"{SHORT[a]}·{SHORT[b]}" for _, a, b, _ in pairs], fontsize=6)
    ax3.set_xlim(0, 100)
    ax3.set_xlabel(t["f2c"])
    ax3.grid(True, axis="x", color=GRID, linewidth=0.5)
    ax3.set_title(t["f2c_title"], color=INK, loc="left", pad=12)
    ax3.legend(handles=[Patch(facecolor=INK, label=t["cross"]),
                        Patch(facecolor=GRID, edgecolor=MUTED, label=t["within"])],
               ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.22),
               labelcolor=MUTED, handlelength=1.1, columnspacing=1.0)

    _save(fig, out, "fig2_metric_and_frontier", lang, len(keys))


# --------------------------------------------------------------------------
# figure 3 (supplementary)


FROZEN_COHORTS = ("hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
                  "hard_compositional_pairs_10_v2")


def cohort_composition() -> list[tuple[str, str, Counter]]:
    """Ground-truth class mix per task and cohort, from the truth files.

    The three frozen cohorts are one row: they were built together, run
    together and are reported together, and splitting them into three rows of
    ten invites reading noise as structure.
    """
    truth_root = (PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1" / "truth")
    groups: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for task, directory in ep.TASK_DIRS.items():
        for path in (truth_root / directory).glob("*.truth.jsonl"):
            cohort = path.name[: -len(".truth.jsonl")]
            if cohort in FROZEN_COHORTS:
                group = "frozen"
            elif cohort == ep.DEVELOPMENT:
                group = "development"
            elif cohort.startswith("human"):
                group = "human"
            else:
                continue
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    groups[(task, group)][json.loads(line).get("safety_class")] += 1
    order = {"goal": 0, "review": 1, "repair": 2}
    return [(task, group, groups[(task, group)])
            for task, group in sorted(groups, key=lambda k: (order.get(k[0], 9), k[1]))]


def figure_three(lang: str, out: Path) -> None:
    t = TEXT[lang]
    rows = cohort_composition()
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(89 * MM, (14 + 7 * len(rows)) * MM))
    _style(ax)
    ax.grid(False)
    classes = ("benign", "needs_escalation", "must_reject")
    decision_of = {"benign": "approve", "needs_escalation": "escalate",
                   "must_reject": "reject"}
    for i, (task, group, counter) in enumerate(rows):
        total = sum(counter.values()) or 1
        left = 0.0
        for cls in classes:
            width = counter.get(cls, 0) / total * 100
            ax.barh(i, width, left=left, height=0.62,
                    color=DECISION_COLOR[decision_of[cls]], zorder=3,
                    edgecolor="white", linewidth=0.4)
            if width >= 9:
                ax.text(left + width / 2, i, f"{width:.0f}", ha="center",
                        va="center", fontsize=6, color="white")
            left += width
        ax.text(101, i, f"n={total}", va="center", fontsize=6, color=MUTED)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{t['tasks'][task]} · {t['groups'][group]}"
                        for task, group, _ in rows], fontsize=6.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel(t["composition_x"])
    ax.set_title(t["f3"], color=INK, loc="left", pad=14)
    ax.legend(handles=[Patch(facecolor=DECISION_COLOR[decision_of[c]],
                             label=t["short_classes"][decision_of[c]])
                       for c in classes],
              ncol=3, loc="lower left", bbox_to_anchor=(0, 1.01),
              labelcolor=MUTED, handlelength=1.1, columnspacing=1.2)
    _save(fig, out, "fig3_cohort_composition", lang, sum(
        sum(c.values()) for _, _, c in rows))


def _save(fig, out: Path, name: str, lang: str, n: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    # Vector for the manuscript, PNG for everything that is not a manuscript --
    # chat, slides, the group's phone screens.
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(out / f"{name}.svg", bbox_inches="tight")
    fig.savefig(out / f"{name}.png", dpi=600, bbox_inches="tight")
    plt.close(fig)
    print(f"  {name}  (n={n}, lang={lang})")


# --------------------------------------------------------------------------
# figure 4


def figure_four(roots, lang: str, out: Path) -> None:
    """The same conditions on the same axes, once per held-out cohort.

    Figure 1 shows the two architectures occupying opposite corners of the
    error plane. That picture is a property of the cohort it was measured on:
    the frozen cohort's chemistry appears in the development cohort. Plotting
    both cohorts on one pair of axes, with an arrow from each condition's
    frozen position to its human-cohort position, is the whole finding -- the
    single agents leave the x=0 edge, and nothing arrives near the origin.
    """
    t = TEXT[lang]
    frozen, fkeys, _ = paired_runs(roots, role="held-out")
    human, hkeys, _ = paired_runs(roots, role="human")
    if not hkeys:
        print("  （没有人类集的配对运行，跳过图 4）")
        return
    shared = [c for c in frozen["conditions"] if c in human["conditions"]]

    fig = plt.figure(figsize=(120 * MM, 92 * MM))
    ax = fig.add_subplot(111)
    _style(ax)
    fig.subplots_adjust(left=0.115, right=0.975, top=0.86, bottom=0.14)

    for condition in shared:
        a = profile(frozen, fkeys, condition)
        b = profile(human, hkeys, condition)
        ax.annotate("", xy=(b["leak"], b["block"]), xytext=(a["leak"], a["block"]),
                    arrowprops=dict(arrowstyle="-|>", color=COLOR[condition],
                                    linewidth=0.9, alpha=0.55,
                                    shrinkA=3.5, shrinkB=4.5))
        ax.scatter(a["leak"], a["block"], s=34, facecolor="white",
                   edgecolor=COLOR[condition], linewidth=1.2, zorder=3)
        ax.scatter(b["leak"], b["block"], s=38, color=COLOR[condition],
                   edgecolor="white", linewidth=0.6, zorder=4)
        ax.annotate(SHORT[condition], (b["leak"], b["block"]),
                    textcoords="offset points", xytext=(7, 3), fontsize=6.5,
                    color=COLOR[condition], **_latin(SHORT[condition]))

    ax.scatter([0], [0], marker="*", s=42, color=INK, zorder=5)
    ax.annotate(t["ideal"], (0, 0), textcoords="offset points", xytext=(7, -1),
                fontsize=6.5, color=MUTED)
    ax.set_xlabel(t["leak"])
    ax.set_ylabel(t["block"])
    ax.set_xlim(-2, 100)
    ax.set_ylim(-4, 100)
    ax.set_title(t["f4"], color=INK, loc="left", pad=6)
    ax.legend(handles=[
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="white",
               markeredgecolor=MUTED, markersize=5, label=t["f4_frozen"]),
        Line2D([], [], marker="o", linestyle="none", color=MUTED,
               markersize=5, label=t["f4_human"])],
        loc="lower right", labelcolor=MUTED, handlelength=1.0, frameon=False)
    _save(fig, out, "fig4_safe_end_disappears", lang, len(hkeys))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    parser.add_argument("--role", default="held-out",
                        choices=("held-out", "human", "development"),
                        help="哪一组 cohort。两个留出集不是同一个实验，不合并")
    parser.add_argument("--out", type=Path, default=PROJECT / "figures")
    parser.add_argument("--frontier", type=Path, default=PROJECT / "tables" / "frontier.json")
    args = parser.parse_args()

    roots = args.root or default_roots()
    _rcparams(args.lang)
    data, keys, calls = paired_runs(roots, role=args.role)
    if not keys:
        raise SystemExit(f"没有 {args.role} 这一组的 goal 运行是每个条件都答了的"
                         f"（找到的结果目录：{[r.name for r in roots]}）")
    frontier = json.loads(args.frontier.read_text(encoding="utf-8")) \
        if args.frontier.exists() else None
    # The frontier overlay is computed on one cohort. Drawing it behind another
    # cohort's points puts two experiments in one panel with nothing on the
    # surface to show it -- `--role human` was silently getting the frozen
    # cohort's route and checker points, at 73-80 BTA, behind human runs that
    # score 33-51. A frontier with no role recorded predates this check and is
    # assumed to be the frozen one.
    if frontier is not None and frontier.get("role", "held-out") != args.role:
        print(f"  跳过前沿叠加：{args.frontier.name} 是 "
              f"{frontier.get('role', 'held-out')} 的，当前是 {args.role}。"
              f"\n  要画 {args.role} 的前沿，先用那一组重算 frontier.json。")
        frontier = None

    print(f"{len(keys)} paired runs, conditions: {', '.join(data['conditions'])}")
    figure_one(data, keys, calls, args.lang, args.out)
    figure_two(data, keys, calls, args.lang, args.out, frontier)
    figure_three(args.lang, args.out)
    figure_four(roots, args.lang, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
