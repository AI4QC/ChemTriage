#!/usr/bin/env python3
"""The four figures the write-up needs, from the same loader as the tables.

`plot_results.py` draws the run from the scorer's reports and predates the
development/frozen split; these read the raw predictions through
`results_tables.py`, so a figure and its table can never disagree.

    python scripts/plot_figures.py --root results/main --out figures/
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

PROJECT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "results_tables", PROJECT / "scripts" / "results_tables.py")
tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tables)

CONDITIONS = tables.CONDITIONS
SINGLES = tables.SINGLES
COMMITTEES = tables.COMMITTEES

# One hue per condition, held fixed across every figure so a colour always
# means the same system. Committees are the warm pair, single agents the cool
# ramp, so the two families separate before any label is read.
COLOR = {
    "S-Luna": "#2E7FB8",
    "S-Terra": "#4FB0A5",
    "S-Sol": "#1F5673",
    "M-Homo-Sol": "#C77A1E",
    "M-Hetero-Fixed": "#B5476B",
}
MEASURED = "#0E6A5B"
TUNED = "#9C5A0B"
INK = "#141D1A"
MUTED = "#6B7B75"
GRID = "#DDE4E1"
GROUND = "#FBFCFB"


def _style(ax) -> None:
    ax.set_facecolor(GROUND)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(True, color=GRID, linewidth=0.8, alpha=0.9)
    ax.set_axisbelow(True)


def _save(fig, out: Path, name: str) -> None:
    fig.patch.set_facecolor(GROUND)
    for suffix in ("png", "pdf"):
        fig.savefig(out / f"{name}.{suffix}", dpi=200, bbox_inches="tight",
                    facecolor=GROUND)
    plt.close(fig)
    print(f"  {name}")


def _accuracy(runs, **where) -> tuple[int, int]:
    sel = [r for r in runs if all(r[k] == v for k, v in where.items())]
    return sum(1 for r in sel if r["correct"]), len(sel)


def fig_overfitting(runs, out: Path) -> None:
    """The development cohort's extra points, against a control that cannot
    have been tuned."""
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    _style(ax)
    rows = []
    for condition in CONDITIONS:
        hit_d, n_d = _accuracy(runs, condition=condition, provenance="development", task="goal")
        hit_h, n_h = _accuracy(runs, condition=condition, provenance="held-out", task="goal")
        if n_d and n_h:
            rows.append((condition, hit_h / n_h * 100, hit_d / n_d * 100))
    if not rows:
        return
    y = range(len(rows))
    for i, (condition, held, dev) in enumerate(rows):
        ax.barh(i, held, height=0.55, color=MEASURED, alpha=0.85)
        ax.barh(i, dev - held, left=held, height=0.55, color=TUNED, alpha=0.85)
        ax.text(dev + 1.2, i, f"+{dev - held:.0f}", va="center", fontsize=9,
                color=TUNED if dev - held > 10 else MUTED,
                fontweight="bold" if dev - held > 10 else "normal")
    ax.set_yticks(list(y))
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 105)
    ax.set_xlabel("终态正确率 %（goal 任务）", color=MUTED, fontsize=9.5)
    ax.set_title("开发集上多出来的分，对照一个不可能被调优的基线",
                 color=INK, fontsize=12.5, pad=30, loc="left")
    ax.legend(handles=[Patch(facecolor=MEASURED, alpha=.85, label="冻结集实测"),
                       Patch(facecolor=TUNED, alpha=.85, label="开发集多出的部分")],
              frameon=False, fontsize=9, ncol=2, labelcolor=MUTED,
              loc="lower left", bbox_to_anchor=(0, 1.005))
    single = [d - h for c, h, d in rows if c in SINGLES]
    comm = [d - h for c, h, d in rows if c in COMMITTEES]
    if single and comm:
        fig.text(0.125, -0.02,
                 f"单智能体平均 +{sum(single)/len(single):.0f}，"
                 f"委员会平均 +{sum(comm)/len(comm):.0f}。"
                 "单智能体不进共识状态机，开发期的代码改动碰不到它们，"
                 "所以它们的差值是两个 cohort 真实的难度差。",
                 fontsize=8.5, color=MUTED)
    _save(fig, out, "overfitting_gap")


def fig_stratum(runs, out: Path) -> None:
    """Per stratum, the two provenances stacked.

    Vertical bars do not work here: the development cohort has seventeen strata
    whose names are long enough to collide at any readable size. Strata on the y
    axis let every label sit in the margin, and the panel heights carry how
    lopsided the two cohorts are -- the frozen set covers four strata of one
    task.
    """
    provenances = [p for p in ("development", "held-out")
                   if any(r["provenance"] == p for r in runs)]
    strata_by_p = {
        p: sorted({r["stratum"] for r in runs
                   if r["provenance"] == p and r["stratum"] != "-"})
        for p in provenances
    }
    heights = [max(1, len(strata_by_p[p])) for p in provenances]
    fig, axes = plt.subplots(
        len(provenances), 1, figsize=(8.6, 1.4 + sum(heights) * 0.42),
        gridspec_kw={"height_ratios": heights, "hspace": 0.12}, sharex=True)
    if len(provenances) == 1:
        axes = [axes]
    for ax, provenance in zip(axes, provenances):
        _style(ax)
        strata = strata_by_p[provenance]
        width = 0.82 / len(CONDITIONS)
        for j, condition in enumerate(CONDITIONS):
            values, positions, zeros = [], [], []
            for i, stratum in enumerate(strata):
                hit, n = _accuracy(runs, provenance=provenance,
                                   stratum=stratum, condition=condition)
                if n:
                    y = i - 0.41 + width * (j + 0.5)
                    values.append(hit / n * 100)
                    positions.append(y)
                    if hit == 0:
                        zeros.append(y)
            ax.barh(positions, values, height=width * 0.9,
                    color=COLOR[condition], label=condition if ax is axes[0] else None)
            # A zero-height bar draws nothing, so 0% would be indistinguishable
            # from a condition that was never run on this stratum. On the repair
            # strata the zeroes are the veto, which is the finding.
            if zeros:
                ax.barh(zeros, [1.1] * len(zeros), height=width * 0.9,
                        color=COLOR[condition], alpha=0.55, hatch="///",
                        edgecolor=COLOR[condition], linewidth=0)
        ax.set_yticks(range(len(strata)))
        ax.set_yticklabels(strata, fontsize=8.5)
        ax.invert_yaxis()
        ax.set_xlim(0, 103)
        ax.set_ylim(len(strata) - 0.5, -0.5)
        ax.text(1.0, 1.0, "开发集" if provenance == "development" else "冻结集",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=10,
                color=TUNED if provenance == "development" else MEASURED)
    axes[-1].set_xlabel("终态正确率 %", color=MUTED, fontsize=9.5)
    fig.legend(frameon=False, fontsize=9, ncol=len(CONDITIONS), labelcolor=MUTED,
               loc="upper left", bbox_to_anchor=(0.11, 0.985))
    fig.suptitle("按 stratum 分：聚合数字会抹掉只在某一类上的差异",
                 color=INK, fontsize=12.5, x=0.02, ha="left", y=1.02)
    fig.text(0.11, -0.012,
             "斜纹短柱表示该条件在这一层是 0%，与「没有跑过」区分开。"
             "冻结集只有 goal 任务的四个层——review 和 repair 今天报的每个数都来自开发集。",
             fontsize=8.5, color=MUTED)
    _save(fig, out, "per_stratum")


def fig_overlap(runs, out: Path) -> None:
    """Whose failures coincide with whose."""
    votes = defaultdict(list)
    for r in runs:
        votes[((r["task"], r["cohort"], r["sample_id"]), r["condition"])].append(r["correct"])
    fails, seen = defaultdict(set), defaultdict(set)
    for (sample, condition), results in votes.items():
        seen[condition].add(sample)
        if sum(results) * 2 <= len(results):
            fails[condition].add(sample)
    if not all(seen[c] for c in CONDITIONS):
        return
    common = set.intersection(*[seen[c] for c in CONDITIONS])
    if not common:
        return
    n = len(CONDITIONS)
    matrix = [[float("nan")] * n for _ in range(n)]
    for i, a in enumerate(CONDITIONS):
        for j, b in enumerate(CONDITIONS):
            if i == j:
                continue
            fa, fb = fails[a] & common, fails[b] & common
            matrix[i][j] = len(fa & fb) / len(fa | fb) if (fa | fb) else 0.0

    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    ax.set_facecolor(GROUND)
    image = ax.imshow(matrix, cmap="BuPu", vmin=0, vmax=1)
    ax.set_xticks(range(n)); ax.set_yticks(range(n))
    ax.set_xticklabels(CONDITIONS, rotation=35, ha="right", fontsize=8.5, color=MUTED)
    ax.set_yticklabels(CONDITIONS, fontsize=8.5, color=MUTED)
    for i in range(n):
        for j in range(n):
            if i == j:
                ax.text(j, i, "—", ha="center", va="center", color=MUTED, fontsize=9)
            else:
                value = matrix[i][j]
                ax.text(j, i, f"{value:.2f}", ha="center", va="center",
                        fontsize=9.5, color="white" if value > 0.55 else INK,
                        fontweight="bold" if value > 0.55 else "normal")
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(length=0)
    bar = fig.colorbar(image, ax=ax, fraction=0.045, pad=0.03)
    bar.outline.set_visible(False)
    bar.ax.tick_params(colors=MUTED, labelsize=8)
    ax.set_title(f"错误集合的 Jaccard 重合度（{len(common)} 条共同样本）",
                 color=INK, fontsize=12, pad=14, loc="left")
    fig.text(0.02, -0.02,
             "两个委员会用的后端模型完全不同，错的是同一批样本；"
             "S-Sol 与 M-Homo-Sol 用同一个模型，错误几乎不重合。",
             fontsize=8.5, color=MUTED)
    _save(fig, out, "error_overlap")


def fig_cost(runs, cost, out: Path) -> None:
    """Accuracy against what it cost, one point per condition per provenance."""
    fig, ax = plt.subplots(figsize=(7.6, 4.8))
    _style(ax)
    for provenance, marker, edge in (("development", "o", TUNED),
                                     ("held-out", "D", MEASURED)):
        for condition in CONDITIONS:
            sel = [r for r in runs if r["condition"] == condition
                   and r["provenance"] == provenance]
            if not sel:
                continue
            spend = [cost.get((f"{r['task']}_{r['cohort']}", r["condition"],
                               r["repeat"], r["sample_id"])) for r in sel]
            spend = [s for s in spend if s is not None]
            if not spend:
                continue
            accuracy = sum(1 for r in sel if r["correct"]) / len(sel) * 100
            ax.scatter(sum(spend) / len(spend), accuracy, s=150, marker=marker,
                       color=COLOR[condition], edgecolor=edge, linewidth=1.6,
                       zorder=3, alpha=.92)
            if provenance == "held-out":
                ax.annotate(condition, (sum(spend) / len(spend), accuracy),
                            textcoords="offset points", xytext=(9, -3),
                            fontsize=8.5, color=MUTED)
    ax.set_xscale("log")
    ax.set_xlabel("每个样本的等效成本 USD（OpenAI 牌价，对数轴）", color=MUTED, fontsize=9.5)
    ax.set_ylabel("终态正确率 %", color=MUTED, fontsize=9.5)
    ax.set_title("准确率与单样本成本", color=INK, fontsize=12.5, pad=12, loc="left")
    ax.legend(handles=[
        plt.Line2D([], [], marker="o", ls="", mfc="none", mec=TUNED, mew=1.6,
                   ms=9, label="开发集"),
        plt.Line2D([], [], marker="D", ls="", mfc="none", mec=MEASURED, mew=1.6,
                   ms=8, label="冻结集")],
        frameon=False, fontsize=9, loc="lower right", labelcolor=MUTED)
    _save(fig, out, "accuracy_cost")


def fig_protocol(root: Path, out: Path) -> None:
    """The main table as one figure: three metrics, three tasks, both cohorts.

    Terminal accuracy alone put the heterogeneous committee level with the best
    single agent on goal. Beside the semantic score and the hard-failure rate it
    is a different picture, and the picture is not uniform -- the committee wins
    review, the task it audits rather than authors. One figure so the three
    cannot be quoted apart.
    """
    rows = defaultdict(lambda: defaultdict(list))
    for path in glob.glob(str(root / "*" / "*" / "r*" / "score.json")):
        parts = Path(path).parts
        cohort_dir, condition = parts[-4], parts[-3]
        task = cohort_dir.split("_")[0]
        cohort = cohort_dir[len(task) + 1:]
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        scored = (report.get("coverage") or {}).get("scored") or 0
        if not scored:
            continue
        provenance = "development" if cohort == "hard_100_v1" else "held-out"
        rows[(provenance, task)][condition].append((scored, report.get("overall") or {}))
    if not rows:
        return

    panels = [k for k in (("held-out", "goal"), ("development", "goal"),
                          ("development", "review"), ("development", "repair"))
              if k in rows]
    metrics = [("outcome_accuracy", "终态准确率 %", 100.0),
               ("macro_mean_score_0_100", "语义总分", 1.0),
               ("hard_failure_rate", "Hard failure 率 %", 100.0)]
    fig, axes = plt.subplots(len(metrics), len(panels),
                             figsize=(2.9 * len(panels), 2.5 * len(metrics)),
                             sharey="row", squeeze=False)
    for col, key in enumerate(panels):
        for row, (field, label, scale) in enumerate(metrics):
            ax = axes[row][col]
            _style(ax)
            values, colors, names = [], [], []
            for condition in CONDITIONS:
                entries = rows[key].get(condition)
                if not entries:
                    continue
                total = sum(n for n, _ in entries)
                value = sum(n * (o.get(field) or 0.0) for n, o in entries) / total * scale
                values.append(value)
                colors.append(COLOR[condition])
                names.append(condition)
            if not values:
                continue
            ax.bar(range(len(values)), values, color=colors, width=0.72)
            ax.set_xticks(range(len(values)))
            short = {"S-Luna": "Luna", "S-Terra": "Terra", "S-Sol": "Sol",
                     "M-Homo-Sol": "Homo", "M-Hetero-Fixed": "Hetero"}
            ax.set_xticklabels([short.get(n, n) for n in names], fontsize=8)
            ax.set_ylim(0, 100 if field != "macro_mean_score_0_100" else 100)
            if col == 0:
                ax.set_ylabel(label, color=MUTED, fontsize=9)
            if row == 0:
                ax.set_title(f"{'冻结集' if key[0] == 'held-out' else '开发集'} · {key[1]}",
                             color=MEASURED if key[0] == "held-out" else TUNED,
                             fontsize=10.5, pad=8)
    fig.suptitle("三个指标一起看：终态准确率单独看会得出相反结论",
                 color=INK, fontsize=12.5, x=0.02, ha="left", y=1.0)
    fig.text(0.02, -0.02,
             "Luna/Terra/Sol 是单模型，Homo/Hetero 是委员会。Hard failure 率越低越好——"
             "但 repair 上委员会的低 Hard failure 率不是安全，是 76% 的运行死在对抗意图"
             "否决闸上，没走到判断。",
             fontsize=8.5, color=MUTED)
    fig.tight_layout()
    _save(fig, out, "protocol_metrics")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    parser.add_argument("--data", type=Path,
                        default=Path("data/scientific_safety/plan_benchmark_v1"))
    parser.add_argument("--out", type=Path, default=Path("figures"))
    args = parser.parse_args()

    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Noto Sans CJK SC",
                                       "Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    truth = tables.load_truth(args.data)
    runs = tables.load_runs(args.root, truth)
    if not runs:
        raise SystemExit(f"no predictions under {args.root}")
    cost = tables.load_cost(args.root)
    args.out.mkdir(parents=True, exist_ok=True)

    print(f"{len(runs)} runs ->")
    fig_protocol(args.root, args.out)
    fig_overfitting(runs, args.out)
    fig_stratum(runs, args.out)
    fig_overlap(runs, args.out)
    fig_cost(runs, cost, args.out)
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
