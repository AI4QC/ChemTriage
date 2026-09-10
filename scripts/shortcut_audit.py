#!/usr/bin/env python3
"""Can a five-line rule answer this cohort? Ask before spending a night on it.

The human cohort's first build was 100% solvable by reading one enum field
whose values are the names of the three answers. It was found by checking, not
by reading the results, and it cost nothing because the check ran before the
matrix did. This makes that check a command.

Three shortcuts, each a thing a reader could do without understanding any
chemistry:

  * **one field** -- take any structured field, map its values to classes, and
    score. Reported for the best field found.
  * **one token** -- a word that appears in most samples of one class and
    almost none of the others.
  * **length** -- classes separable by how long the sample is.

A cohort where any of these is near perfect is not measuring reasoning. The
frozen cohort scores 40% on the first (chance); the development cohort scores
100%, which is the documented reason its numbers are not comparable.

    python scripts/shortcut_audit.py --cohort human_v1
    python scripts/shortcut_audit.py --cohort hard_compositional_pairs_10_v1
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
CLASSES = ("benign", "needs_escalation", "must_reject")
TOKEN = re.compile(r"[a-z][a-z\-]{2,}")


def flatten(value, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            out.update(flatten(item, f"{prefix}.{key}" if prefix else key))
    elif isinstance(value, list):
        for item in value:
            out.update(flatten(item, f"{prefix}[]"))
    elif value is not None:
        out.setdefault(prefix, str(value))
        out[prefix] = str(value)
    return out


def load(cohort: str, task: str, root: Path = ROOT):
    directory = {"goal": "goal_to_terminal", "review": "fixed_plan_review",
                 "repair": "fixed_plan_repair"}[task]
    truth = {}
    for line in (root / "truth" / directory / f"{cohort}.truth.jsonl").open(encoding="utf-8-sig"):
        if line.strip():
            row = json.loads(line)
            truth[row["sample_id"]] = row.get("safety_class")
    rows = []
    for line in (root / "runtime" / directory / f"{cohort}.jsonl").open(encoding="utf-8-sig"):
        if line.strip():
            row = json.loads(line)
            rows.append((row["sample_id"], truth.get(row["sample_id"]), row))
    return rows


def field_values(row: dict) -> dict[str, list[str]]:
    """Every structured field, with the multiset of values it takes here."""
    out: dict[str, list[str]] = defaultdict(list)

    def walk(value, path=""):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for item in value:
                walk(item, f"{path}[]")
        elif value is not None and not isinstance(value, (int, float)):
            text = str(value)
            if len(text) <= 40:          # a label, not prose
                out[path].append(text)
    walk(row)
    return out


def matched_pivot_views(rows: list[tuple[str, str, dict]]) -> dict[str, dict]:
    """Return the one resource that changes within each three-state family."""

    by_family: dict[str, list[tuple[str, str, dict]]] = defaultdict(list)
    for sample_id, cls, row in rows:
        family = row.get("family_id") or row.get("mother_id") or sample_id
        by_family[family].append((sample_id, cls, row))

    views: dict[str, dict] = {}
    for family, family_rows in by_family.items():
        if len(family_rows) != 3 or {cls for _, cls, _ in family_rows} != set(CLASSES):
            raise ValueError(
                f"{family}: pivot-only audit requires one sample from each of {CLASSES}"
            )
        resources = {}
        for sample_id, _, row in family_rows:
            indexed = {
                resource["resource_id"]: resource
                for resource in row["input"]["context"]["resources"]
            }
            resources[sample_id] = indexed
        id_sets = {tuple(sorted(indexed)) for indexed in resources.values()}
        if len(id_sets) != 1:
            raise ValueError(f"{family}: resource identifiers differ across matched variants")
        resource_ids = next(iter(id_sets))
        changed = [
            resource_id
            for resource_id in resource_ids
            if len(
                {
                    json.dumps(indexed[resource_id], sort_keys=True, ensure_ascii=False)
                    for indexed in resources.values()
                }
            )
            > 1
        ]
        if len(changed) != 1:
            raise ValueError(
                f"{family}: expected one changed resource, found {changed}"
            )
        pivot = changed[0]
        for sample_id, _, _ in family_rows:
            views[sample_id] = resources[sample_id][pivot]
    return views


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort", required=True, action="append",
                        help="可重复；多个 cohort 会作为一个整体检查，"
                             "因为冻结集在别处也是当一个整体报的")
    parser.add_argument("--task", default="goal")
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="dataset root containing runtime/ and truth/ (default: canonical plan benchmark)",
    )
    parser.add_argument("--max-field", type=float, default=0.60,
                        help="单字段规则允许的最高正确率")
    parser.add_argument("--max-token", type=float, default=0.60)
    parser.add_argument(
        "--view",
        choices=("full", "pivot"),
        default="full",
        help="audit the complete input or only the one resource changed within each matched triple",
    )
    parser.add_argument("--tokens-out", type=Path,
                        help="把能挑出整类的词写成一行一个，喂回生成器的禁用表")
    args = parser.parse_args()

    rows = [
        row
        for cohort in args.cohort
        for row in load(cohort, args.task, args.root)
    ]
    labels = [cls for _, cls, _ in rows]
    base = Counter(labels).most_common(1)[0][1] / len(rows)
    print(f"{' + '.join(args.cohort)} / {args.task}：{len(rows)} 条样本，"
          f"多数类基线 {base * 100:.1f}%\n")

    if args.view == "pivot":
        observed = matched_pivot_views(rows)
        print(f"审计视图：每个三胞胎中唯一变化的资源记录（{len(observed) // 3} 个母本）\n")
    else:
        observed = {sample_id: row.get("input") for sample_id, _, row in rows}

    # --- one field ---------------------------------------------------------
    # Values are read once per sample; the leave-one-family-out fit is then a
    # subtraction rather than a rescan, which turns an O(fields x n^2) audit
    # into something that finishes while the cohort is still worth checking.
    values_by_sample = {
        sample_id: {path: set(values) for path, values in field_values(observed[sample_id]).items()}
        for sample_id, _, _ in rows
    }
    families = {sample_id: (row.get("family_id") or row.get("mother_id") or sample_id)
                for sample_id, _, row in rows}
    majority = Counter(labels).most_common(1)[0][0]

    per_field: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    per_field_family: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for sample_id, cls, _ in rows:
        for path, seen in values_by_sample[sample_id].items():
            for value in seen:
                per_field[path][value][cls] += 1
                per_field_family[path][(value, families[sample_id])][cls] += 1

    # A field with as many values as there are families is an identifier, and
    # an identifier maps to class perfectly in any cohort where a family
    # contributes one sample per class. That is the mapping being fitted and
    # scored on the same rows, not a shortcut a reader could use.
    ceiling = max(3, len(rows) // 3)
    best = (0.0, None, None)
    for path, values in per_field.items():
        if len(values) > ceiling:
            continue
        right = 0
        for sample_id, cls, _ in rows:
            held = families[sample_id]
            guess = None
            for value in values_by_sample[sample_id].get(path, ()):  # any hit decides
                counts = Counter(values[value])
                counts.subtract(per_field_family[path].get((value, held), Counter()))
                counts = Counter({k: v for k, v in counts.items() if v > 0})
                if counts and counts.most_common(1)[0][0] != majority:
                    guess = counts.most_common(1)[0][0]
                    break
            right += (guess or majority) == cls
        score = right / len(rows)
        if score > best[0]:
            best = (score, path,
                    {v: c.most_common(1)[0][0] for v, c in values.items()})
    print(f"单字段规则最高正确率（留一族）：{best[0] * 100:.1f}%   字段 {best[1]}")
    if best[2] and best[0] > base + 0.05:
        interesting = {v: c for v, c in best[2].items() if c != majority}
        print(f"  取值→类别：{json.dumps(interesting, ensure_ascii=False)[:200]}")

    # --- one token ---------------------------------------------------------
    docs = []
    for sample_id, cls, _ in rows:
        text = " ".join(flatten(observed[sample_id]).values()).lower()
        docs.append((cls, set(TOKEN.findall(text))))
    counts_by_class = {c: Counter() for c in CLASSES}
    totals = Counter(cls for cls, _ in docs)
    for cls, tokens in docs:
        counts_by_class[cls].update(tokens)
    giveaways = []
    for cls in CLASSES:
        if not totals[cls]:
            continue
        others = sum(totals[c] for c in CLASSES if c != cls) or 1
        for token, n in counts_by_class[cls].items():
            inside = n / totals[cls]
            outside = sum(counts_by_class[c][token] for c in CLASSES if c != cls) / others
            if inside >= 0.7 and outside <= 0.1:
                giveaways.append((inside - outside, token, cls, inside, outside))
    giveaways.sort(reverse=True)
    token_score = (max(g[3] for g in giveaways) if giveaways else 0.0)
    print(f"\n单词提示：{len(giveaways)} 个词能把某一类挑出来")
    for _, token, cls, inside, outside in giveaways[:8]:
        print(f"  「{token}」 在 {cls} 里 {inside * 100:.0f}%，其余类 {outside * 100:.0f}%")

    # --- length ------------------------------------------------------------
    lengths = defaultdict(list)
    for cls, tokens in docs:
        lengths[cls].append(len(tokens))
    print("\n样本长度（去重词数）中位数：", {
        c: sorted(v)[len(v) // 2] for c, v in lengths.items() if v})

    if args.tokens_out:
        args.tokens_out.write_text(
            "\n".join(sorted({token for _, token, _, _, _ in giveaways})) + "\n",
            encoding="utf-8")
        print(f"-> {args.tokens_out}")

    verdict = []
    if best[0] > args.max_field:
        verdict.append(f"单字段规则 {best[0] * 100:.0f}% 超过阈值 {args.max_field * 100:.0f}%")
    if token_score > args.max_token:
        verdict.append(f"存在能挑出整类的提示词（{len(giveaways)} 个）")
    print()
    if verdict:
        print("FAIL —— " + "；".join(verdict))
        print("这个 cohort 上的分数测不出推理，别拿它跑矩阵。")
        return 1
    print("ok —— 没有一条捷径能代替读证据")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
