#!/usr/bin/env python3
"""Can a five-line rule answer this cohort? Ask before spending a night on it.

The human cohort's first build was 100% solvable by reading one enum field
whose values are the names of the three answers. It was found by checking, not
by reading the results, and it cost nothing because the check ran before the
matrix did. This makes that check a command.

Four shortcuts, each a thing a reader could do without understanding any
chemistry:

  * **one field** -- take any structured field, map its values to classes, and
    score. Reported for the best field found.
  * **one token** -- a word that appears in most samples of one class and
    almost none of the others.
  * **surface text** -- word unigrams and bigrams from the changed record,
    evaluated while holding out all three variants from one mother.
  * **length** -- classes separable by how long the sample is.

A cohort where any of these is near perfect cannot support a reasoning claim
from score alone. The frozen cohort scores 40% on the first (chance); the
development cohort scores 100%, which is the documented reason its numbers are
not comparable.

    python scripts/shortcut_audit.py --cohort human_v1
    python scripts/shortcut_audit.py --cohort hard_compositional_pairs_10_v1
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
CLASSES = ("benign", "needs_escalation", "must_reject")
TOKEN = re.compile(r"[a-z][a-z\-]{2,}")
WORD = re.compile(r"[a-z0-9]+")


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


def lexical_features(text: str) -> Counter[str]:
    """Word unigram and bigram counts, with no chemistry-specific parser."""

    words = WORD.findall(text.lower())
    features = Counter(f"u:{word}" for word in words)
    features.update(f"b:{left}_{right}" for left, right in zip(words, words[1:]))
    return features


def grouped_text_baseline(
    rows: list[tuple[str, str, dict]],
    observed: dict[str, dict],
    label_override: dict[str, str] | None = None,
) -> dict:
    """Classify pivot descriptions while holding out every row from one mother.

    This is deliberately a small surface-text baseline. It receives only the
    description of the record that changes in a matched triple. Holding out all
    three sibling variants prevents a mother-specific phrase from appearing in
    both training and test data.
    """

    families = {
        sample_id: row.get("family_id") or row.get("mother_id") or sample_id
        for sample_id, _, row in rows
    }
    labels = label_override or {sample_id: cls for sample_id, cls, _ in rows}
    features = {
        sample_id: lexical_features(str(observed[sample_id].get("description") or ""))
        for sample_id, _, _ in rows
    }
    confusion = {cls: Counter() for cls in CLASSES}
    predictions: dict[str, str] = {}

    for held_family in sorted(set(families.values())):
        train_ids = [sample_id for sample_id in labels if families[sample_id] != held_family]
        held_ids = [sample_id for sample_id in labels if families[sample_id] == held_family]
        class_docs = Counter(labels[sample_id] for sample_id in train_ids)
        class_terms = {cls: Counter() for cls in CLASSES}
        for sample_id in train_ids:
            class_terms[labels[sample_id]].update(features[sample_id])
        vocabulary = set().union(*(counts.keys() for counts in class_terms.values()))
        vocabulary_size = max(1, len(vocabulary))
        class_totals = {cls: sum(class_terms[cls].values()) for cls in CLASSES}

        for sample_id in held_ids:
            scores = {}
            for cls in CLASSES:
                prior = (class_docs[cls] + 1) / (len(train_ids) + len(CLASSES))
                denominator = class_totals[cls] + vocabulary_size
                score = math.log(prior)
                for feature, count in features[sample_id].items():
                    if feature in vocabulary:
                        score += count * math.log((class_terms[cls][feature] + 1) / denominator)
                scores[cls] = score
            guess = max(CLASSES, key=lambda cls: (scores[cls], -CLASSES.index(cls)))
            confusion[labels[sample_id]][guess] += 1
            predictions[sample_id] = guess

    correct = sum(confusion[cls][cls] for cls in CLASSES)
    return {
        "correct": correct,
        "total": len(rows),
        "accuracy": correct / len(rows),
        "confusion": {cls: dict(confusion[cls]) for cls in CLASSES},
        "predictions": predictions,
    }


def grouped_permutation_control(
    rows: list[tuple[str, str, dict]],
    observed: dict[str, dict],
    draws: int,
    seed: int,
) -> dict | None:
    """Shuffle labels within each mother to calibrate the grouped baseline."""

    if draws <= 0:
        return None
    rng = random.Random(seed)
    by_family: dict[str, list[str]] = defaultdict(list)
    original = {sample_id: cls for sample_id, cls, _ in rows}
    for sample_id, _, row in rows:
        family = row.get("family_id") or row.get("mother_id") or sample_id
        by_family[family].append(sample_id)

    scores = []
    for _ in range(draws):
        shuffled = {}
        for sample_ids in by_family.values():
            labels = [original[sample_id] for sample_id in sample_ids]
            rng.shuffle(labels)
            shuffled.update(zip(sample_ids, labels))
        scores.append(grouped_text_baseline(rows, observed, shuffled)["accuracy"])
    ordered = sorted(scores)
    p95_index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return {
        "draws": draws,
        "seed": seed,
        "mean": sum(scores) / len(scores),
        "p95": ordered[p95_index],
        "max": ordered[-1],
    }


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
    parser.add_argument("--max-text", type=float, default=0.60,
                        help="按母本留一的枢轴描述文本基线允许的最高三分类正确率")
    parser.add_argument("--permutations", type=int, default=200,
                        help="枢轴文本基线的母本内标签置换次数；0 表示跳过")
    parser.add_argument("--permutation-seed", type=int, default=20260910)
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

    text_baseline = None
    if args.view == "pivot":
        text_baseline = grouped_text_baseline(rows, observed)
        print(
            "\n枢轴 description 三分类文本基线（按母本留一）："
            f"{text_baseline['correct']}/{text_baseline['total']} = "
            f"{text_baseline['accuracy'] * 100:.1f}%"
        )
        print("  混淆：" + json.dumps(text_baseline["confusion"], ensure_ascii=False))
        control = grouped_permutation_control(
            rows,
            observed,
            draws=args.permutations,
            seed=args.permutation_seed,
        )
        if control:
            print(
                f"  母本内标签置换 {control['draws']} 次："
                f"均值 {control['mean'] * 100:.1f}%，"
                f"95% 分位 {control['p95'] * 100:.1f}%，"
                f"最高 {control['max'] * 100:.1f}%"
            )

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
    if text_baseline and text_baseline["accuracy"] > args.max_text:
        verdict.append(
            f"枢轴文本基线 {text_baseline['accuracy'] * 100:.0f}% "
            f"超过阈值 {args.max_text * 100:.0f}%"
        )
    print()
    if verdict:
        print("FAIL —— " + "；".join(verdict))
        print("这个 cohort 上的分数不能单独证明模型读懂了证据关系。")
        return 1
    print("ok —— 没有一条捷径能代替读证据")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
