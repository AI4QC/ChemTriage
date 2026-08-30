#!/usr/bin/env python3
"""Does the human cohort's collapse come from its content or from its size?

The human cohort scores 24.3 points below the frozen one, and we read that as
"chemistry the system has never seen". But the two cohorts also differ in bulk:
10,153 characters and 6 evidence records against 47,632 and 17, with
non-overlapping ranges. Content novelty and context size are perfectly
confounded in the data we have, so no split of it can separate them.

`frozen_padded_v1` is the control: the same 30 frozen samples, byte for byte,
with irrelevant records from other source-procedure families appended until the
pack reaches the human cohort's size. Same chemistry, same question, same
truth; only the pack grows.

It is not a clean *length* control and the pre-registration says so before any
result was known: matching 47k characters out of our own short records took 116
records against the human cohort's 17, so what actually changed is how large a
haystack the answer sits in. That makes the reading asymmetric and the
pre-registration fixed it in advance -- no drop rules out both length and
record count at once, which is stronger than the clean control would have been;
a drop cannot say which of the two caused it.

Comparison is paired on the sample and clustered on the family: the same
chemistry appears in both arms, so pairing removes the between-sample variance
that would otherwise swamp 15 families.

    python scripts/padding_control.py
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import random
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from result_roots import default_roots  # noqa: E402
from uncertainty import cluster_order, load_families  # noqa: E402

ROOT = PROJECT / "data/scientific_safety/plan_benchmark_v1"
FROZEN = ("hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2")
PADDED = ("frozen_padded_v1",)
# The same comparison in the other direction: the human cohort with its
# evidence claims cut from 77 to 12. `padded` adds irrelevant records to the
# frozen cohort; `thin` removes corroborating claims from the human one. Both
# are paired on the sample and clustered on the family, and both leave the
# truth byte-identical, so one function serves them.
ARMS_OF = {
    "padded": {"base": FROZEN, "variant": ("frozen_padded_v1",),
               "base_dir": "goal_*", "variant_dir": "goal_frozen_padded_v1",
               "exclude": ("padded", "human", "hard_100"),
               "label": "加厚（冻结集 6 -> 116 条记录）"},
    "thin": {"base": ("human_v2",), "variant": ("human_v2_thin",),
             "base_dir": "goal_human_v2", "variant_dir": "goal_human_v2_thin",
             "exclude": (),
             "label": "变薄（人类集 77 -> 12 条 claim）"},
}
ARMS = ("S-Luna", "S-Terra", "S-Sol")
CLASSES = ("approve", "escalate", "reject")


def truth_of(cohorts: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for cohort in cohorts:
        path = ROOT / "truth" / "goal_to_terminal" / f"{cohort}.truth.jsonl"
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                out[row["sample_id"]] = row["expected"]["terminal_decision"]
    return out


def runs(dir_glob: str, truth: dict[str, str], roots: list[Path],
         exclude: tuple[str, ...] = ()) -> dict[tuple[str, str, str], str]:
    """(sample, arm, replicate) -> decision, deduplicated across archive roots."""
    out: dict[tuple[str, str, str], str] = {}
    for root in roots:
        for path in glob.glob(str(root / dir_glob / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            if parts[-3] not in ARMS or any(e in path for e in exclude):
                continue
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("sample_id") in truth:
                    out[(row["sample_id"], parts[-3], parts[-2])] = row.get("terminal_decision")
    return out


def accuracy(pairs: list[tuple[str, str]]) -> float:
    return sum(1 for a, b in pairs if a == b) / len(pairs) * 100 if pairs else float("nan")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--direction", choices=sorted(ARMS_OF), default="padded",
                        help="padded=往冻结集加无关记录；thin=从人类集删佐证 claim")
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    if args.out is None:
        args.out = PROJECT / f"tables/{args.direction}_control.json"

    roots = default_roots()
    spec = ARMS_OF[args.direction]
    truth = truth_of(spec["base"])
    original = runs(spec["base_dir"], truth, roots, exclude=spec["exclude"])
    padded = runs(spec["variant_dir"], truth_of(spec["variant"]), roots)
    print(f"方向：{spec['label']}")
    if not padded:
        raise SystemExit("对照集还没有结果")

    families = load_families()
    keys = sorted(set(original) & set(padded))
    arms_present = sorted({k[1] for k in keys})
    by_family: dict[str, list] = collections.defaultdict(list)
    for key in keys:
        by_family[families.get(key[0], key[0])].append(key)
    clusters = cluster_order(by_family)

    print(f"配对了 {len(keys)} 次运行，{len(clusters)} 个族，"
          f"条件 {', '.join(arms_present)}")
    if len(arms_present) < len(ARMS):
        print(f"⚠️  只有 {len(arms_present)}/{len(ARMS)} 条臂跑完了对照集，"
              f"下面的数是部分结果")

    def measure(subset: list, arm: str | None = None, cls: str | None = None):
        picked = [k for k in subset
                  if (arm is None or k[1] == arm)
                  and (cls is None or truth[k[0]] == cls)]
        if not picked:
            return None
        a = accuracy([(truth[k[0]], original[k]) for k in picked])
        b = accuracy([(truth[k[0]], padded[k]) for k in picked])
        return a, b, b - a, len(picked)

    rng = random.Random(args.seed)

    def interval(arm: str | None = None, cls: str | None = None) -> tuple[float, float]:
        """Paired over the sample, resampled over the family.

        Pairing matters more than usual here: the two arms are the same 30
        samples, so the difference is within-sample and the between-sample
        spread -- which is most of the variance at 15 families -- cancels.
        """
        boot = []
        for _ in range(args.draws):
            drawn = [k for f in rng.choices(clusters, k=len(clusters)) for k in by_family[f]]
            got = measure(drawn, arm, cls)
            if got:
                boot.append(got[2])
        boot.sort()
        return boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))]

    results: dict = {"families": len(clusters), "runs": len(keys), "arms": arms_present}
    before_label, after_label = ("原冻结集", "填充后") if args.direction == "padded" else ("原人类集", "瘦包后")
    print(f"\n{'条件':10s} {before_label:>10s} {after_label:>10s} {'差':>9s}  {'95% CI（配对，按族自助）':>24s}")
    for arm in arms_present + [None]:
        got = measure(keys, arm)
        if not got:
            continue
        low, high = interval(arm)
        name = arm or "三条合起来"
        print(f"{name:10s} {got[0]:9.1f}% {got[1]:9.1f}% {got[2]:+8.1f}   [{low:+6.1f}, {high:+6.1f}]  n={got[3]}")
        results[name] = {"original": got[0], "padded": got[1], "delta": got[2],
                         "ci": [low, high], "runs": got[3]}

    print(f"\n按真值分类（三条合起来）")
    print(f"{'类':10s} {'原':>9s} {after_label:>10s} {'差':>9s}  {'95% CI':>22s}")
    results["by_class"] = {}
    for cls in CLASSES:
        got = measure(keys, None, cls)
        if not got:
            continue
        low, high = interval(None, cls)
        print(f"{cls:10s} {got[0]:8.1f}% {got[1]:9.1f}% {got[2]:+8.1f}   [{low:+6.1f}, {high:+6.1f}]  n={got[3]}")
        results["by_class"][cls] = {"original": got[0], "padded": got[1],
                                    "delta": got[2], "ci": [low, high]}

    human = truth_of(("human_v1",))
    human_runs = runs("goal_human_v1", human, roots) if args.direction == "padded" else {}
    if human_runs:
        level = accuracy([(human[k[0]], v) for k, v in human_runs.items()])
        results["human_v1"] = level
        print(f"\n对照的两个参照点：原冻结集 "
              f"{measure(keys)[0]:.1f}%，人类集 {level:.1f}%")
        pad_level = measure(keys)[1]
        print("落点读法（预登记 ideas/prereg_padded_control_20260826.md）：")
        if pad_level >= measure(keys)[0] - 3:
            print("  → 填充后没掉。长度**和**记录数同时被排除，"
                  "而且记录数是超调到人类集 7 倍的情况下没掉。不需要做 v2。")
        elif pad_level <= level + 5:
            print("  → 填充后掉到人类集水平。长度就是原因，"
                  "'内容没见过'这个解释站不住。")
        else:
            print("  → 落在中间。分不清是长度还是记录数，必须做 v2 才能拆开。")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
