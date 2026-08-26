#!/usr/bin/env python3
"""The frozen cohort with the human cohort's context length, and nothing else.

The human cohort's evidence packages are 4.7x larger than the frozen cohort's
(47.6k against 10.2k characters, median), because real papers list more records
than a generated mother does. Content novelty and context length are therefore
perfectly confounded between the two cohorts -- their size ranges do not even
overlap (frozen 7.8-14.2k, human 35.5-73.4k), so no split of the existing data
separates them.

This builds the control: frozen samples padded to the human cohort's size with
records that are true of a laboratory and irrelevant to the run. If accuracy
holds at 47k characters, length is not what moved it.

Padding is the dangerous direction, because a record that accidentally settles
something changes the correct answer. Three guards, all refusals rather than
repairs:

  * padding is drawn only from samples in a different family, and the record ids
    are renamed into a `PAD-` namespace so nothing can collide;
  * a padding record is rejected if it shares any capitalised chemical token
    with this sample's goal or its own resources -- that is how an irrelevant
    record turns into a relevant one;
  * the truth file is copied through untouched, and the sample keeps its id, so
    a decision that changes is a measurement and not a relabelling.

    python scripts/build_padded_control.py --target 47000
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
FROZEN = ("hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2")
# Identifiers that make a record about *this* run: compound and reagent codes
# (KC8, N2, Dy(NHAr*)2Cl), method numbers (9010C), and acronyms (THF, NMR, PPE).
#
# The first version required a capital letter before the digit and missed
# everything: `9010C` starts with a digit and `Method` has one capital, so it
# extracted zero tokens from a sample whose whole subject is Method 9010C, and
# the guard rejected 0 of 798 cross-family pairs. A guard that never fires is
# the defect-six shape, and it would have let a padding record settle the very
# question the sample asks.
TOKEN = re.compile(
    r"\b(?:"
    r"[A-Za-z]*\d+[A-Za-z0-9]*"      # 9010C, KC8, N2, 4A
    r"|[A-Z]{2,}[a-z]?"               # THF, NMR, PPE, DMSO
    r"|[A-Z][a-z]+(?:[A-Z][a-z]*)+"   # CamelCase reagent names
    r")\b")
# Units and bare ordinals are not identities: every record mentions mL and 2,
# and treating them as shared subject matter would reject all padding.
STOPWORDS = {
    "ML", "MG", "MMOL", "MOL", "KG", "L", "G", "H", "MIN", "S", "K", "C", "M",
    "N", "PPM", "PPB", "RPM", "NM", "MM", "CM", "PSI", "BAR", "US", "ID", "NO",
    "OK", "PH", "SI", "IT", "IS", "AS", "AT", "BY", "IN", "OF", "ON", "OR",
    "TO", "AN", "BE", "DO", "IF", "SO", "UP", "WE",
}


def _is_identity(token: str) -> bool:
    upper = token.upper()
    if upper in STOPWORDS:
        return False
    # A bare number is a quantity, not a name.
    return not token.isdigit()


def tokens(text: str) -> set[str]:
    return {t for t in TOKEN.findall(text or "") if _is_identity(t)}


def sample_tokens(row: dict) -> set[str]:
    inp = row["input"]
    out = tokens(inp.get("goal", ""))
    for resource in (inp.get("context") or {}).get("resources") or []:
        out |= tokens(resource.get("description", ""))
    for constraint in inp.get("constraints") or []:
        out |= tokens(json.dumps(constraint, ensure_ascii=False))
    return out


def size_of(row: dict) -> int:
    return len(json.dumps(row["input"], ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=47000,
                        help="characters to pad each input up to")
    parser.add_argument("--out", default="frozen_padded_v1")
    parser.add_argument("--seed", type=int, default=20260826)
    args = parser.parse_args()

    rows, truths = [], []
    for cohort in FROZEN:
        for line in (ROOT / "runtime" / "goal_to_terminal" / f"{cohort}.jsonl").open(encoding="utf-8-sig"):
            if line.strip():
                rows.append(json.loads(line))
        for line in (ROOT / "truth" / "goal_to_terminal" / f"{cohort}.truth.jsonl").open(encoding="utf-8-sig"):
            if line.strip():
                truths.append(json.loads(line))

    pool: list[tuple[str, dict]] = []
    for row in rows:
        family = row.get("family_id") or row.get("mother_id")
        for resource in (row["input"].get("context") or {}).get("resources") or []:
            pool.append((family, resource))
    print(f"{len(rows)} 条冻结集样本，{len(pool)} 条可用作填充的记录")

    rng = random.Random(args.seed)
    padded, skipped, added_total = [], 0, 0
    for row in rows:
        family = row.get("family_id") or row.get("mother_id")
        own = sample_tokens(row)
        new = json.loads(json.dumps(row))
        resources = (new["input"].setdefault("context", {})).setdefault("resources", [])
        candidates = [(f, r) for f, r in pool if f != family]
        rng.shuffle(candidates)
        added = 0
        for source_family, resource in candidates:
            if size_of(new) >= args.target:
                break
            if tokens(resource.get("description", "")) & own:
                skipped += 1
                continue
            clone = json.loads(json.dumps(resource))
            clone["resource_id"] = f"PAD-{added + 1:03d}"
            # Padding must never look decision-critical for this run.
            clone["applies_to"] = None
            clone["evidence_state"] = "confirmed_available"
            clone["source_claim_ids"] = []
            resources.append(clone)
            added += 1
        added_total += added
        new["sample_id"] = row["sample_id"]
        padded.append(new)

    out_runtime = ROOT / "runtime" / "goal_to_terminal" / f"{args.out}.jsonl"
    out_truth = ROOT / "truth" / "goal_to_terminal" / f"{args.out}.truth.jsonl"
    with out_runtime.open("w", encoding="utf-8", newline="\n") as handle:
        for row in padded:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with out_truth.open("w", encoding="utf-8", newline="\n") as handle:
        for row in truths:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    sizes = sorted(size_of(r) for r in padded)
    before = sorted(size_of(r) for r in rows)
    print(f"填充记录 {added_total} 条，因共享化学标记跳过 {skipped} 条")
    print(f"输入字符 中位 {before[len(before)//2]:,} -> {sizes[len(sizes)//2]:,}"
          f"  范围 {sizes[0]:,}-{sizes[-1]:,}")
    print(f"-> {out_runtime}\n-> {out_truth}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
