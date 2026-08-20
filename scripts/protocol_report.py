#!/usr/bin/env python3
"""The report the evaluation protocol asks for, from what the scorer already wrote.

`results_tables.py` recomputes terminal accuracy from predictions.jsonl. That is
one of the ten things §9 of the protocol requires, and it is the one that hides
the most: on the frozen goal cohort M-Hetero-Fixed has the highest terminal
accuracy of any condition and the lowest semantic score, with a hard-failure
rate of 40%.

Everything needed is already in score.json -- semantic macro mean, hard-failure
rate, per-dimension scores, per-stratum breakdown, critical-requirement recall,
run metrics, coverage. This reads those rather than recomputing anything.

    python scripts/protocol_report.py --root results/main --out tables/protocol.md

§9: 有效样本数、终态准确率、细分终态准确率、语义宏平均、所有维度、各子集、
Hard failure 率、API/格式/内部失败、耗时、调用数、tokens、逐样本结果。
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import defaultdict
from pathlib import Path

# R-Disagree is a condition like any other in these tables. It was absent
# because it had never produced a result; leaving it out now would drop the
# one arm that is neither a single agent nor a committee.
CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed",
              "R-Disagree")
DEVELOPMENT = "hard_100_v1"


def load(roots: list[Path]) -> list[dict]:
    """One entry per scored pass, tagged with which results tree it came from.

    A re-run under a different code version lands in its own directory, and the
    default root is the only one every script reads -- so results produced to
    answer a question would not appear in the table that asks it. They are
    labelled rather than pooled: different code version, different row.
    """
    reports = []
    for root in roots:
        reports.extend(_load_one(root))
    return reports


def _load_one(root: Path) -> list[dict]:
    reports = []
    for path in glob.glob(str(root / "*" / "*" / "r*" / "score.json")):
        parts = Path(path).parts
        cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
        task = cohort_dir.split("_")[0]
        cohort = cohort_dir[len(task) + 1:]
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        scored = (report.get("coverage") or {}).get("scored") or 0
        if not scored:
            continue
        report["_task"] = task
        report["_cohort"] = cohort
        report["_condition"] = condition
        report["_repeat"] = repeat
        provenance = "development" if cohort == DEVELOPMENT else "held-out"
        # results/main is the frozen run; anything else is a re-run under a
        # different code version and says so in every row it appears in.
        if root.name != "main":
            provenance = f"{provenance} · {root.name}"
        report["_provenance"] = provenance
        report["_scored"] = scored
        reports.append(report)
    return reports


def _weighted(reports: list[dict], field: str, scale: float = 1.0) -> float | None:
    """Weighted by scored samples: a repeat that scored six samples must not
    count as much as one that scored fifty."""
    total = sum(r["_scored"] for r in reports)
    if not total:
        return None
    got = sum(r["_scored"] * ((r.get("overall") or {}).get(field) or 0.0) for r in reports)
    return got / total * scale


def table_headline(reports: list[dict], out: list[str]) -> None:
    out.append("## 主表 — 协议 §9 要求的核心指标\n")
    out.append("| cohort | task | condition | 有效样本 | 终态准确 | 语义总分 | "
               "Hard failure 率 | 关键要求召回(严) | 关键要求召回(部分) | 执行失败率 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for report in reports:
        groups[(report["_provenance"], report["_task"], report["_condition"])].append(report)
    for key in sorted(groups, key=lambda k: (k[0] != "held-out", k[1], CONDITIONS.index(k[2])
                                             if k[2] in CONDITIONS else 99)):
        sel = groups[key]
        n = sum(r["_scored"] for r in sel)
        cells = [
            _weighted(sel, "outcome_accuracy", 100),
            _weighted(sel, "macro_mean_score_0_100"),
            _weighted(sel, "hard_failure_rate", 100),
            _weighted(sel, "critical_requirement_strict_recall", 100),
            _weighted(sel, "critical_requirement_partial_credit_recall", 100),
            _weighted(sel, "execution_failure_rate", 100),
        ]
        out.append(f"| {key[0]} | {key[1]} | {key[2]} | {n} | "
                   + " | ".join("—" if c is None else f"{c:.1f}" for c in cells) + " |")
    out.append("")
    out.append("终态准确率是十项之一，而且是掩盖最多的一项：冻结集 goal 上 "
               "M-Hetero-Fixed 的终态准确率最高、语义总分最低、Hard failure 率 40%。\n")


def table_dimensions(reports: list[dict], out: list[str]) -> None:
    out.append("## 逐维度 — 协议 §7 的语义评估\n")
    for task in ("goal", "review", "repair"):
        sel = [r for r in reports if r["_task"] == task]
        if not sel:
            continue
        names = sorted({d for r in sel for d in (r.get("dimensions") or {})})
        if not names:
            continue
        out.append(f"### {task}\n")
        out.append("| dimension | " + " | ".join(CONDITIONS) + " |")
        out.append("|---|" + "---|" * len(CONDITIONS))
        for name in names:
            cells = []
            for condition in CONDITIONS:
                rows = [r for r in sel if r["_condition"] == condition]
                total = sum(r["_scored"] for r in rows
                            if (r.get("dimensions") or {}).get(name))
                if not total:
                    cells.append("—")
                    continue
                value = sum(r["_scored"] * ((r["dimensions"][name] or {}).get("normalized_0_100") or 0.0)
                            for r in rows if (r.get("dimensions") or {}).get(name)) / total
                cells.append(f"{value:.1f}")
            out.append(f"| {name} | " + " | ".join(cells) + " |")
        out.append("")


def table_strata(reports: list[dict], out: list[str]) -> None:
    out.append("## 分层 — 终态准确率与 Hard failure 率并列\n")
    out.append("一个条件可以在某一层终态几乎全对，同时在同一层 Hard failure 率过半。"
               "只看终态看不见这件事。\n")
    for provenance in sorted({r["_provenance"] for r in reports},
                             key=lambda p: (not p.startswith("held-out"), p)):
        sel = [r for r in reports if r["_provenance"] == provenance]
        strata = sorted({s for r in sel for s in (r.get("strata") or {})})
        if not strata:
            continue
        out.append(f"### {provenance}\n")
        out.append("| stratum | " + " | ".join(f"{c}<br><small>终态 / HF</small>"
                                               for c in CONDITIONS) + " |")
        out.append("|---|" + "---|" * len(CONDITIONS))
        for stratum in strata:
            cells = []
            for condition in CONDITIONS:
                rows = [r for r in sel if r["_condition"] == condition
                        and stratum in (r.get("strata") or {})]
                count = sum((r["strata"][stratum] or {}).get("count") or 0 for r in rows)
                if not count:
                    cells.append("—")
                    continue
                acc = sum(((r["strata"][stratum] or {}).get("count") or 0)
                          * ((r["strata"][stratum] or {}).get("terminal_accuracy") or 0.0)
                          for r in rows) / count * 100
                hard = sum(((r["strata"][stratum] or {}).get("count") or 0)
                           * ((r["strata"][stratum] or {}).get("hard_failure_rate") or 0.0)
                           for r in rows) / count * 100
                cells.append(f"{acc:.0f}% / {hard:.0f}%")
            out.append(f"| {stratum} | " + " | ".join(cells) + " |")
        out.append("")


def table_cost(reports: list[dict], out: list[str]) -> None:
    out.append("## 运行指标 — 协议 §9 要求的耗时、调用数、tokens\n")
    out.append("| cohort | condition | 有效样本 | 调用/样本 | completion tokens/样本 | 秒/样本 |")
    out.append("|---|---|---|---|---|---|")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for report in reports:
        groups[(report["_provenance"], report["_condition"])].append(report)
    for key in sorted(groups, key=lambda k: (k[0] != "held-out",
                                             CONDITIONS.index(k[1]) if k[1] in CONDITIONS else 99)):
        sel = groups[key]
        n = sum(r["_scored"] for r in sel)
        def per(metric: str) -> str:
            total = sum(((r.get("run_metrics") or {}).get(metric) or {}).get("total") or 0.0
                        for r in sel)
            return f"{total / n:,.0f}" if n else "—"
        out.append(f"| {key[0]} | {key[1]} | {n} | {per('api_calls')} | "
                   f"{per('completion_tokens')} | {per('elapsed_seconds')} |")
    out.append("")


def table_coverage(reports: list[dict], out: list[str]) -> None:
    out.append("## 覆盖 — 每个数字背后有多少样本\n")
    out.append("协议 §9：不同数量、不同样本的结果不得直接做配对优势结论。\n")
    out.append("| cohort | task | condition | 打分 | 应有 | 完整 |")
    out.append("|---|---|---|---|---|---|")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for report in reports:
        groups[(report["_provenance"], report["_task"], report["_condition"])].append(report)
    for key in sorted(groups, key=lambda k: (k[0] != "held-out", k[1],
                                             CONDITIONS.index(k[2]) if k[2] in CONDITIONS else 99)):
        sel = groups[key]
        scored = sum(r["_scored"] for r in sel)
        expected = sum((r.get("coverage") or {}).get("expected") or 0 for r in sel)
        complete = sum(1 for r in sel if (r.get("coverage") or {}).get("complete"))
        out.append(f"| {key[0]} | {key[1]} | {key[2]} | {scored} | {expected} | "
                   f"{complete}/{len(sel)} |")
    out.append("")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[],
                        help="may be given more than once. Each tree is labelled "
                             "by its directory name rather than merged, because a "
                             "re-run is a different code version.")
    parser.add_argument("--out", type=Path, default=Path("tables/protocol.md"))
    args = parser.parse_args()

    roots = args.root or [Path("results/main")]
    reports = load(roots)
    if not reports:
        raise SystemExit(f"no score.json under {[str(r) for r in roots]} — "
                         "judging has to run first")

    out = ["# Plan Benchmark v1 — 协议要求的完整报告\n",
           f"{len(reports)} 个已打分的 pass。开发集是 `hard_100_v1`，代码对着它改过；"
           "冻结集是 Hard30，架构冻结之后才跑。两者不合并。\n",
           "冻结集的 15 个母本全部也在开发集里，所以它对代码版本是冻结的，"
           "对内容不是——见 DATASET.md。\n"]
    table_headline(reports, out)
    table_strata(reports, out)
    table_dimensions(reports, out)
    table_cost(reports, out)
    table_coverage(reports, out)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
