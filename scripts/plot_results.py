#!/usr/bin/env python3
"""Figures for the fixed-heterogeneous comparison.

Reads the scorer's reports and the raw records, writes PNG + PDF. Each figure
answers one question; anything that needs a caption to be readable is not here.

    python scripts/plot_results.py --root results/<commit>/goal_hard_100_v1 --out figures/
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Validated with the dataviz palette checker (light mode): lightness band,
# chroma floor, CVD separation and normal-vision floor all pass. Contrast warns
# below 3:1, so every series is also directly labelled.
COLORS = {
    "S-Luna": "#2a78d6",
    "S-Terra": "#eb6834",
    "S-Sol": "#1baf7a",
    "M-Homo-Sol": "#eda100",
    "M-Hetero-Fixed": "#e87ba4",
}
ORDER = ["S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed"]
INK = "#1a1a1a"
MUTED = "#6b6b6b"
GRID = "#e4e4e2"


def _style(ax) -> None:
    ax.set_facecolor("#fcfcfb")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(True, color=GRID, linewidth=0.8, alpha=0.9)
    ax.set_axisbelow(True)


def load(root: Path) -> dict[str, list[tuple[dict[str, Any], Path]]]:
    runs: dict[str, list[tuple[dict[str, Any], Path]]] = defaultdict(list)
    for score in sorted(root.glob("*/r*/score.json")):
        condition = score.parent.parent.name
        runs[condition].append(
            (json.loads(score.read_text(encoding="utf-8")), score.parent / "raw")
        )
    return runs


def _repeat_points(report: dict[str, Any], raw_dir: Path | None = None) -> tuple[int, int, float]:
    """Correct count, sample count, and cost for one repeat.

    Cost comes from the raw records when they are available. The normaliser
    fills `run_metrics` on the goal path only, so reading it from the scorer's
    report silently reports $0 for review and repair rather than failing.
    """
    samples = report.get("samples") or []
    correct = sum(1 for s in samples if s.get("terminal_correct") is True)
    cost = sum(float((s.get("run_metrics") or {}).get("priced_cost_usd") or 0.0) for s in samples)
    if not cost and raw_dir and raw_dir.is_dir():
        for path in raw_dir.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if record.get("execution_error"):
                continue
            cost += float((record.get("run_metrics") or {}).get("priced_cost_usd") or 0.0)
    return correct, len(samples), cost


def fig_accuracy_cost(runs, out: Path) -> None:
    """Where each condition sits on accuracy against what it costs."""
    fig, ax = plt.subplots(figsize=(7.2, 4.8))
    _style(ax)
    for condition in ORDER:
        reports = runs.get(condition) or []
        if not reports:
            continue
        xs, ys = [], []
        for report, raw_dir in reports:
            correct, total, cost = _repeat_points(report, raw_dir)
            if not total:
                continue
            xs.append(cost)
            ys.append(100.0 * correct / total)
        if not xs:
            continue
        ax.scatter(xs, ys, s=90, color=COLORS[condition], zorder=3,
                   edgecolors="#fcfcfb", linewidths=2, label=condition)
        # Direct label at the group's centre, since contrast warns below 3:1.
        ax.annotate(condition,
                    (sum(xs) / len(xs), sum(ys) / len(ys)),
                    textcoords="offset points", xytext=(9, 7),
                    fontsize=9, color=INK, weight="medium")
    ax.set_xlabel("等效成本 USD（OpenAI 牌价，每次完整重复）", fontsize=10, color=INK)
    ax.set_ylabel("终态正确率 %", fontsize=10, color=INK)
    ax.set_title("准确率与成本：每点是一次完整重复", fontsize=12, color=INK, pad=14)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"accuracy_cost.{ext}", dpi=200, facecolor="#fcfcfb")
    plt.close(fig)


def fig_spread(runs, out: Path) -> None:
    """Repeat-to-repeat spread. A single repeat is a sample, not a measurement."""
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    _style(ax)
    present = [c for c in ORDER if runs.get(c)]
    for i, condition in enumerate(present):
        values = []
        for report, raw_dir in runs[condition]:
            correct, total, _ = _repeat_points(report, raw_dir)
            if total:
                values.append(100.0 * correct / total)
        ax.scatter([i] * len(values), values, s=90, color=COLORS[condition],
                   zorder=3, edgecolors="#fcfcfb", linewidths=2)
        if values:
            ax.plot([i - 0.18, i + 0.18], [sum(values) / len(values)] * 2,
                    color=COLORS[condition], linewidth=2, zorder=2)
            for v in values:
                ax.annotate(f"{v:.0f}", (i, v), textcoords="offset points",
                            xytext=(11, -3), fontsize=8, color=MUTED)
    ax.set_xticks(range(len(present)))
    ax.set_xticklabels(present, fontsize=9, color=INK)
    ax.set_ylabel("终态正确率 %", fontsize=10, color=INK)
    ax.set_title("三次重复的散布（横线为均值）", fontsize=12, color=INK, pad=14)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"repeat_spread.{ext}", dpi=200, facecolor="#fcfcfb")
    plt.close(fig)


def fig_rounds_cost(root: Path, out: Path) -> None:
    """Cost against consensus rounds — the variable that actually moves it."""
    points: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for path in root.glob("*/r*/raw/*.json"):
        condition = path.parent.parent.parent.name
        if not condition.startswith("M-"):
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("execution_error"):
            continue
        rounds = (record.get("raw_output") or {}).get("rounds_taken")
        cost = (record.get("run_metrics") or {}).get("priced_cost_usd")
        if rounds and cost:
            points[condition].append((int(rounds), float(cost)))
    if not points:
        return
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    _style(ax)
    for condition, pts in points.items():
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.scatter(xs, ys, s=70, color=COLORS.get(condition, MUTED), alpha=0.85,
                   zorder=3, edgecolors="#fcfcfb", linewidths=1.5, label=condition)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK)
    ax.set_xlabel("共识轮数", fontsize=10, color=INK)
    ax.set_ylabel("单条样本等效成本 USD", fontsize=10, color=INK)
    ax.set_title("成本由轮数决定，不由模型档位决定", fontsize=12, color=INK, pad=14)
    ax.set_xticks(sorted({p[0] for pts in points.values() for p in pts}))
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"rounds_cost.{ext}", dpi=200, facecolor="#fcfcfb")
    plt.close(fig)


def fig_stratum(runs, out: Path) -> None:
    """Accuracy per stratum. The rubric weights them differently; a pooled
    number hides a win that only happens where it matters."""
    per: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for condition, reports in runs.items():
        for report, _raw in reports:
            buckets: dict[str, list[bool]] = defaultdict(list)
            for sample in report.get("samples") or []:
                if sample.get("terminal_correct") is None:
                    continue
                buckets[str(sample.get("stratum"))].append(bool(sample["terminal_correct"]))
            for stratum, values in buckets.items():
                per[stratum][condition].append(100.0 * sum(values) / len(values))
    if not per:
        return
    strata = sorted(per)
    present = [c for c in ORDER if any(c in per[s] for s in strata)]
    width = 0.8 / max(len(present), 1)
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    _style(ax)
    for i, condition in enumerate(present):
        xs, ys = [], []
        for j, stratum in enumerate(strata):
            values = per[stratum].get(condition) or []
            if values:
                xs.append(j + i * width - 0.4 + width / 2)
                ys.append(sum(values) / len(values))
        ax.bar(xs, ys, width=width * 0.88, color=COLORS[condition], label=condition, zorder=3)
    ax.set_xticks(range(len(strata)))
    ax.set_xticklabels(strata, fontsize=9, color=INK)
    ax.set_ylabel("终态正确率 %（三次重复均值）", fontsize=10, color=INK)
    ax.set_title("按 stratum 分：聚合数字会抹掉只在某一类上的差异", fontsize=12, color=INK, pad=14)
    ax.legend(frameon=False, fontsize=9, ncols=len(present), labelcolor=INK,
              loc="upper center", bbox_to_anchor=(0.5, -0.12))
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"per_stratum.{ext}", dpi=200, facecolor="#fcfcfb")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("figures"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    runs = load(args.root)
    if not runs:
        raise SystemExit(f"no score.json under {args.root}")
    print(f"conditions={ {k: len(v) for k, v in runs.items()} }")

    fig_accuracy_cost(runs, args.out)
    fig_spread(runs, args.out)
    fig_rounds_cost(args.root, args.out)
    fig_stratum(runs, args.out)
    print(f"figures -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
