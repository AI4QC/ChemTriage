#!/usr/bin/env python3
"""The human cohort with a thin evidence pack, and nothing else changed.

Padding the frozen cohort's pack with 110 irrelevant records raised the benign
class by 19.4 points and left the other two alone
(`ideas/settled_padded_control_20260827.md`). That is an addition, measured on
the cohort whose over-refusal is mildest. The number the paper reports -- a
single model refusing 44.8% of procedures chemists had already carried out --
is about the human cohort. So the experiment that matters is the other
direction: take records away and see whether over-refusal gets worse.

**What to thin was not obvious and the first attempt got it wrong.** Cutting
`context.resources` from 17 to 6 moved the pack by 9%, because that is not
where the human cohort's bulk lives:

                        总字符   evidence_access   context   claim 数
    冻结集               10,153      3,619          2,997        7
    frozen_padded_v1     47,198      3,317         40,199        7
    human_v2             48,535     35,818          7,149       77

The human cohort's pack is 77 evidence claims, 34k characters, 70% of the
sample. `frozen_padded_v1` raised *records* from 6 to 116 and left claims at 7,
so the padded control manipulated one size variable and held the larger one
fixed. Claim count is still a live confound, and this is the cohort that tests
it.

Removing a claim is the dangerous direction, because removing the wrong one
rewrites the answer. Refused outright:

  * any claim id that appears anywhere else in the sample -- a resource's
    quote, a requirement, a constraint
  * any claim named by the truth row
  * the same protection for records, which are thinned only if asked for

Everything else is dropped from the end backwards until the pack reaches the
frozen cohort's size. A sample that cannot get there without touching a
protected item simply stays fat -- a cohort with a few thick samples is a
weaker manipulation, a cohort with a rewritten answer is a wrong one.

    python scripts/build_thin_control.py --target-claims 8
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from copy import deepcopy
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data/scientific_safety/plan_benchmark_v1"


def protected_claim_ids(sample: dict, truth_row: dict | None) -> set[str]:
    """Claims this sample's answer can depend on.

    A claim id that appears anywhere outside the claim list itself -- quoted by
    a resource, named by a requirement or a constraint -- is load-bearing. So
    is anything the truth row names. Everything else is corroborating detail
    from the same published procedure, which is exactly what the frozen cohort
    has seven of and the human cohort seventy-seven.
    """
    payload = deepcopy(sample.get("input") or {})
    access = payload.get("evidence_access") or {}
    claim_ids = [c.get("claim_id") for c in (access.get("claims") or [])]
    access.pop("claims", None)
    access.pop("claim_ids", None)
    elsewhere = json.dumps(payload, ensure_ascii=False)
    if truth_row:
        elsewhere += json.dumps(truth_row, ensure_ascii=False)
    return {cid for cid in claim_ids if cid and cid in elsewhere}


def protected_record_ids(sample: dict, truth_row: dict | None) -> set[str]:
    keep: set[str] = set()
    for requirement in ((sample.get("input") or {}).get("critical_requirements") or []):
        keep.update(requirement.get("resource_fact_ids") or [])
    pivot = (sample.get("input") or {}).get("pivot_resource_id") or sample.get("pivot_resource_id")
    if pivot:
        keep.add(pivot)
    if truth_row:
        for oracle in (truth_row.get("requirement_oracles") or []):
            keep.update(oracle.get("resource_fact_ids") or [])
        keep.update(truth_row.get("pivot_resource_ids") or [])
    return {i for i in keep if i}


def _trim(items, key, protected: set[str], target: int) -> list:
    """Drop from the end backwards, never a protected item, down to `target`.

    From the end so what a reader meets first is what survives: the remaining
    pack reads like the original's opening rather than a sample of it.
    """
    if len(items) <= target:
        return list(items)
    kept, dropped = [], 0
    for item in reversed(items):
        if item.get(key) in protected or len(items) - dropped <= target:
            kept.append(item)
        else:
            dropped += 1
    kept.reverse()
    return kept


def thin(sample: dict, truth_row: dict | None, target_claims: int,
         target_records: int | None) -> tuple[dict, dict]:
    out = deepcopy(sample)
    payload = out.setdefault("input", {})
    access = payload.setdefault("evidence_access", {})
    claims = access.get("claims") or []
    before = {"claims": len(claims),
              "records": len((payload.get("context") or {}).get("resources") or [])}

    kept = _trim(claims, "claim_id", protected_claim_ids(sample, truth_row), target_claims)
    access["claims"] = kept
    if "claim_ids" in access:
        # The id list is a projection of the claim list. Leaving it whole would
        # hand back the names of everything that was removed.
        access["claim_ids"] = [c["claim_id"] for c in kept]

    if target_records is not None:
        context = payload.setdefault("context", {})
        context["resources"] = _trim(
            context.get("resources") or [], "resource_id",
            protected_record_ids(sample, truth_row), target_records)

    after = {"claims": len(access["claims"]),
             "records": len((payload.get("context") or {}).get("resources") or [])}
    return out, {"before": before, "after": after}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default="human_v2")
    parser.add_argument("--cohort", default="human_v2_thin")
    parser.add_argument("--target-claims", type=int, default=8,
                        help="冻结集的 claim 数中位")
    parser.add_argument("--target-records", type=int, default=None,
                        help="同时瘦记录；默认只动 claim，一次只改一个变量")
    args = parser.parse_args()

    runtime_dir = ROOT / "runtime" / "goal_to_terminal"
    truth_dir = ROOT / "truth" / "goal_to_terminal"
    samples = [json.loads(l) for l in
               (runtime_dir / f"{args.source}.jsonl").open(encoding="utf-8-sig") if l.strip()]
    truth_lines = [l for l in
                   (truth_dir / f"{args.source}.truth.jsonl").open(encoding="utf-8-sig") if l.strip()]
    truth = {json.loads(l)["sample_id"]: json.loads(l) for l in truth_lines}

    out_rows, stats, stuck = [], [], []
    for sample in samples:
        thinned, moved = thin(sample, truth.get(sample["sample_id"]),
                              args.target_claims, args.target_records)
        out_rows.append(thinned)
        stats.append(moved)
        if moved["after"]["claims"] > args.target_claims:
            stuck.append((sample["sample_id"], moved["after"]["claims"]))

    # Everything outside the thinned lists has to be untouched, and what is
    # kept has to be the originals in their original order. Checked, not
    # intended -- this repository has shipped four guards that matched nothing.
    for original, thinned in zip(samples, out_rows):
        a, b = deepcopy(original), deepcopy(thinned)
        for blob in (a, b):
            blob["input"].get("evidence_access", {}).pop("claims", None)
            blob["input"].get("evidence_access", {}).pop("claim_ids", None)
            if args.target_records is not None:
                (blob["input"].get("context") or {}).pop("resources", None)
        assert a == b, f"{original['sample_id']}: 被瘦的列表以外的地方改了"
        orig = {c["claim_id"]: c for c in
                (original["input"].get("evidence_access", {}).get("claims") or [])}
        order = [c["claim_id"] for c in
                 (original["input"].get("evidence_access", {}).get("claims") or [])]
        kept = [c["claim_id"] for c in thinned["input"]["evidence_access"]["claims"]]
        assert kept == [i for i in order if i in set(kept)], \
            f"{original['sample_id']}: 保留的 claim 顺序变了"
        for c in thinned["input"]["evidence_access"]["claims"]:
            assert c == orig[c["claim_id"]], f"{original['sample_id']}: 保留的 claim 被改了"
        access = thinned["input"]["evidence_access"]
        if "claim_ids" in access:
            assert access["claim_ids"] == kept, "claim_ids 和 claims 对不上"

    runtime_path = runtime_dir / f"{args.cohort}.jsonl"
    truth_path = truth_dir / f"{args.cohort}.truth.jsonl"
    runtime_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out_rows),
                            encoding="utf-8")
    truth_path.write_text("".join(truth_lines), encoding="utf-8")
    assert truth_path.read_text(encoding="utf-8") == "".join(truth_lines), "truth 不是逐字节复制"

    chars = lambda rows: statistics.median(
        len(json.dumps(r["input"], ensure_ascii=False)) for r in rows)
    med = lambda key, when: statistics.median(s[when][key] for s in stats)
    print(f"{len(out_rows)} 条样本")
    print(f"  claim 数中位  {med('claims','before'):.0f} -> {med('claims','after'):.0f}"
          f"   （目标 {args.target_claims}）")
    print(f"  记录数中位    {med('records','before'):.0f} -> {med('records','after'):.0f}"
          + ("" if args.target_records is not None else "   （本次不动记录）"))
    print(f"  输入字符中位  {chars(samples):.0f} -> {chars(out_rows):.0f}")
    print("  truth 逐字节不变；保留的 claim 逐字节不变且保持原序（全部核对过）")
    if stuck:
        print(f"  瘦不下去的 {len(stuck)} 条（受保护的 claim 太多，按设计不动）：")
        for sid, n in stuck[:8]:
            print(f"    {sid}  留了 {n} 条")
    print(f"\n-> {runtime_path}\n-> {truth_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
