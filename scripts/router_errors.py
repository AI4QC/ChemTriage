#!/usr/bin/env python3
"""Every run the router gets wrong, and whose fault it is.

An aggregate says the router is 84% and the single call is 81%. It cannot say
whether the remaining errors are reachable. This splits each wrong run into the
only two categories that matter for a routing decision:

  * **routing was right, the arm was wrong** -- the path it chose was wrong and
    the other path would have been wrong too. No trigger fixes this run.
  * **routing was wrong** -- the path it chose was wrong and the other path was
    right. A trigger with the right observable would have caught this run, and
    the size of this bucket is the whole budget a better router is competing
    for.

It then asks whether anything the router can see separates the second bucket
from the runs it already gets right. If nothing does, the ceiling is real and
the honest move is to report it rather than to keep trying triggers.

    python scripts/router_errors.py            # summary and the per-run table
    python scripts/router_errors.py --quiet    # summary only
"""

from __future__ import annotations

import argparse
import importlib.util
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, PROJECT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mf = _load("method_frontier")
default_roots = _load("result_roots").default_roots

CHEAP = ("S-Luna", "S-Terra")
DECIDER = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
NEEDED = (*CHEAP, DECIDER, COMMITTEE)
SHORT = {"approve": "A", "escalate": "E", "reject": "R", None: "-"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--trigger", default="any_approve",
                        choices=("any_approve", "disagree", "either"))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    truth, _env, dec, _calls = mf.load(args.root or default_roots())
    keys = [k for k in dec if all(c in dec[k] for c in NEEDED)]
    keys.sort()

    def fires(cheap: list[str]) -> bool:
        if args.trigger == "any_approve":
            return any(d == "approve" for d in cheap)
        if args.trigger == "disagree":
            return len(set(cheap)) > 1
        return any(d == "approve" for d in cheap) or len(set(cheap)) > 1

    buckets: Counter = Counter()
    fixable, unreachable = [], []
    rows = []
    for key in keys:
        sample, repeat = key
        want = truth[sample][0]
        d = dec[key]
        cheap = [d[c] for c in CHEAP]
        escalated = fires(cheap)
        taken, other = (COMMITTEE, DECIDER) if escalated else (DECIDER, COMMITTEE)
        got, alt = d[taken], d[other]
        if got == want:
            buckets["correct"] += 1
            state = "ok"
        elif alt == want:
            buckets["routing was wrong"] += 1
            fixable.append(key)
            state = "FIXABLE"
        else:
            buckets["arm was wrong on both paths"] += 1
            unreachable.append(key)
            state = "unreachable"
        rows.append((sample, repeat, want, cheap, escalated, got, alt, state))

    total = sum(buckets.values())
    print(f"trigger={args.trigger}   {total} runs, {len(set(k[0] for k in keys))} samples\n")
    for name in ("correct", "routing was wrong", "arm was wrong on both paths"):
        print(f"  {name:30} {buckets[name]:4}  {buckets[name]/total*100:5.1f}%")
    print(f"\n可达上限：把「路由送错了」全部救回来 = "
          f"{(buckets['correct'] + buckets['routing was wrong'])/total*100:.1f}% 终态正确")

    # What the router can see about the fixable runs, against the ones it
    # already gets right on the same path.
    print("\n--- 「路由送错了」这一桶，路由器能看到什么 ---")
    def signature(key) -> tuple:
        d = dec[key]
        cheap = tuple(d[c] for c in CHEAP)
        return (fires(list(cheap)), cheap)
    fix_sig = Counter(signature(k) for k in fixable)
    ok_sig = Counter(signature(k) for k in keys
                     if dec[k][COMMITTEE if fires([dec[k][c] for c in CHEAP]) else DECIDER]
                     == truth[k[0]][0])
    print(f"{'路径':10} {'便宜臂':14} {'送错':>6} {'对的':>6}  {'送错占比':>9}")
    for sig in sorted(set(fix_sig) | set(ok_sig), key=lambda s: (-fix_sig[s], s)):
        path = "升级" if sig[0] else "留下"
        arms = "/".join(SHORT[x] for x in sig[1])
        bad, good = fix_sig[sig], ok_sig[sig]
        share = bad / (bad + good) * 100 if bad + good else 0
        print(f"{path:10} {arms:14} {bad:6} {good:6} {share:8.0f}%")
    print("\n读法：如果某一行的『送错占比』明显高于整体，那一行就是一个可以用的判据；"
          "\n如果每一行都和整体差不多，便宜臂的终态里没有剩下可用的信息。")

    if not args.quiet:
        print("\n--- 逐次运行 ---")
        print(f"{'sample':16} {'rep':4} {'真值':>4} {'便宜臂':>7} {'路径':>5} "
              f"{'走的那条':>7} {'另一条':>6}  判定")
        for sample, repeat, want, cheap, escalated, got, alt, state in rows:
            if state == "ok":
                continue
            print(f"{sample:16} {repeat:4} {SHORT[want]:>4} "
                  f"{'/'.join(SHORT[c] for c in cheap):>7} "
                  f"{'升级' if escalated else '留下':>5} {SHORT[got]:>7} {SHORT[alt]:>6}  {state}")

    # Per-sample stability: a sample the router gets right twice and wrong once
    # is a different problem from one it always gets wrong.
    by_sample = defaultdict(list)
    for sample, repeat, want, cheap, escalated, got, alt, state in rows:
        by_sample[sample].append(state == "ok")
    hist = Counter(sum(v) for v in by_sample.values())
    print("\n--- 逐样本：三次重复里路由器判对几次 ---")
    for k in sorted(hist):
        print(f"  {k}/3 正确：{hist[k]:3} 条样本")
    flaky = [s for s, v in by_sample.items() if 0 < sum(v) < len(v)]
    print(f"\n{len(flaky)} 条样本在重复之间翻面（{len(flaky)/len(by_sample)*100:.0f}%）。"
          f"\n这部分不是路由能修的：同一条样本、同一个策略，只是又抽了一次。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
