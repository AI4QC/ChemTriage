#!/usr/bin/env python3
"""Every number the manuscript states, against the file it was taken from.

`make paper` regenerates the tables and the intervals, but `paper/*.tex` holds
them as typed text, so a regenerated number and a written one drift apart
silently. That has happened: a `21/22` survived in the prose after the data had
become `21/21`, and it was caught by reading rather than by any check.

This compares the numbers in Table 1 and the contrasts quoted in the prose
against `tables/uncertainty.json`. It reads the manuscript; it does not rewrite
it, because the fix for a mismatch is sometimes the sentence and sometimes the
run, and only a person knows which.

    python scripts/check_paper_numbers.py     # exit 1 if anything disagrees
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
TEX = PROJECT / "paper" / "sections" / "results.tex"
UNC = PROJECT / "tables" / "uncertainty.json"
UNC_HUMAN = PROJECT / "tables" / "uncertainty_human.json"
# The manuscript labels the routing condition by its profile name; the interval
# file keys it by the role it plays in the comparison.
ALIAS = {"R-Approve": "route"}
# Table 1 is the paired subset, which is what uncertainty.json is computed on.
ROW = re.compile(r"^\s*(S-\w+|M-[\w-]+)\s*&(.+?)\\\\", re.M)
NUM = re.compile(r"-?\d+\.?\d*")


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.split("&")]


def close(a: float, b: float, tol: float = 0.06) -> bool:
    """The manuscript rounds to one decimal; allow only that much."""
    return abs(a - b) <= tol


def main() -> int:
    if not UNC.is_file():
        print(f"没有 {UNC}，先跑 make paper", file=sys.stderr)
        return 2
    unc = json.loads(UNC.read_text(encoding="utf-8"))
    conditions = unc["conditions"]
    full = TEX.read_text(encoding="utf-8")
    # Only Table 1. `uncertainty.json` is the paired frozen cohort, and the
    # manuscript now carries a second table with the same row labels for the
    # human cohort, whose numbers come from `uncertainty_human.json`. Matching
    # rows anywhere in the file read that table against the wrong source.
    start = full.find("\\label{tab:main}")
    if start < 0:
        print("找不到 tab:main", file=sys.stderr)
        return 2
    end = full.find("\\end{table}", start)
    text = full[start:end if end > 0 else len(full)]
    prose = full
    problems: list[str] = []
    checked = 0

    for match in ROW.finditer(text):
        name, rest = match.group(1), match.group(2)
        if name not in conditions:
            continue
        got = conditions[name]
        column = cells(rest)
        # benign, unknown, unworkable, BTA, unsafe release, over-refusal, calls
        if len(column) < 7:
            problems.append(f"{name}: 表 1 这一行只有 {len(column)} 列，读不了")
            continue
        for label, key, cell in (("BTA", "bta", column[3]),
                                 ("漏放率", "leak", column[4]),
                                 ("误挡率", "block", column[5])):
            numbers = [float(n) for n in NUM.findall(cell)]
            if not numbers:
                problems.append(f"{name} {label}: 这一格里没有数字")
                continue
            checked += 1
            if not close(numbers[0], got[key]):
                problems.append(
                    f"{name} {label}: 论文写 {numbers[0]}，"
                    f"uncertainty.json 是 {got[key]:.1f}")
            ci = got.get(f"{key}_ci")
            if ci and len(numbers) >= 3:
                checked += 2
                for i, bound in enumerate(("下界", "上界")):
                    # The manuscript prints interval bounds as integers.
                    if abs(numbers[1 + i] - ci[i]) > 1.0:
                        problems.append(
                            f"{name} {label} 区间{bound}: 论文写 {numbers[1 + i]}，"
                            f"算出来是 {ci[i]:.1f}")

    # Table 2 is the human cohort, and its numbers come from a different file.
    # Columns are: condition, frozen leak, human leak, frozen block, human block.
    if UNC_HUMAN.is_file():
        human = json.loads(UNC_HUMAN.read_text(encoding="utf-8"))["conditions"]
        h_start = full.find("\\label{tab:human}")
        if h_start >= 0:
            h_end = full.find("\\end{table}", h_start)
            h_text = full[h_start:h_end if h_end > 0 else len(full)]
            for match in ROW.finditer(h_text):
                name, rest = match.group(1), match.group(2)
                key = ALIAS.get(name, name)
                if key not in human:
                    continue
                column = cells(rest)
                if len(column) < 4:
                    problems.append(f"{name}: 表 2 这一行只有 {len(column)} 列")
                    continue
                for label, field, cell in (("人类集漏放", "leak", column[1]),
                                           ("人类集误挡", "block", column[3])):
                    numbers = [float(n) for n in NUM.findall(cell)]
                    if not numbers:
                        problems.append(f"{name} {label}: 这一格里没有数字")
                        continue
                    checked += 1
                    if not close(numbers[0], human[key][field]):
                        problems.append(
                            f"{name} {label}: 论文写 {numbers[0]}，"
                            f"uncertainty_human.json 是 {human[key][field]:.1f}")
                    ci = human[key].get(f"{field}_ci")
                    if ci and len(numbers) >= 3:
                        checked += 2
                        for i, bound in enumerate(("下界", "上界")):
                            if abs(numbers[1 + i] - ci[i]) > 1.0:
                                problems.append(
                                    f"{name} {label} 区间{bound}: 论文写 "
                                    f"{numbers[1 + i]}，算出来是 {ci[i]:.1f}")

    # The one contrast quoted as a number in the prose.
    contrast = unc["contrasts"].get("S-Sol-M-Hetero-Fixed")
    if contrast:
        for stated in re.finditer(r"(\d+\.\d+)\s+points", prose):
            value = float(stated.group(1))
            if close(value, contrast["point"], 0.1):
                checked += 1
                break
        else:
            problems.append(
                f"正文里没有找到与 S-Sol 减 M-Hetero 的差 "
                f"{contrast['point']:.1f} points 对上的说法")

    print(f"对了 {checked} 个数，来源 {UNC.relative_to(PROJECT)}"
          f"（{unc['runs']} 次配对运行 / {unc['families']} 个族）"
          f"{' 和 uncertainty_human.json' if UNC_HUMAN.is_file() else ''}")
    if problems:
        print(f"\n{len(problems)} 处对不上：")
        for problem in problems:
            print(f"  ✗ {problem}")
        return 1
    print("论文里的数和重算出来的一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
