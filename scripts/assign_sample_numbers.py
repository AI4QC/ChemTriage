#!/usr/bin/env python3
"""Give a batch of mothers their three sample numbers, and nothing else.

`normalize_mother_ids.py` allocates these, but it also rewrites every resource
id to R01..Rnn and renumbers `mother_id` by directory position. Running it after
a chemist has answered would renumber mothers that are already in a built
cohort and rename the very records she named in her answers -- the pivot would
then be resolved against a record list she never saw, which is the failure
`build_from_answers` was written to prevent. So it is not the tool for a second
batch, and this is.

Numbers are checked against every sample id already present in `runtime/`, and
a collision is refused rather than resolved, because two samples sharing an id
is not something a later step can notice.

    python scripts/assign_sample_numbers.py --first 300 \
        PB1-M-300 PB1-M-301 PB1-M-302 PB1-M-303 PB1-M-307 PB1-M-309
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
RUNTIME = PROJECT / "data/scientific_safety/plan_benchmark_v1/runtime/goal_to_terminal"
RESERVED = PROJECT / "data/scientific_safety/plan_benchmark_v1/audit/reserved_sample_ids.json"
SAMPLE_ID = re.compile(r"PB1-GOAL-(\d+)")


def used_numbers(reserved_path: Path = RESERVED) -> set[int]:
    used: set[int] = set()
    for path in RUNTIME.glob("*.jsonl"):
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                match = SAMPLE_ID.search(json.loads(line).get("sample_id", ""))
                if match:
                    used.add(int(match.group(1)))
    if reserved_path.is_file():
        payload = json.loads(reserved_path.read_text(encoding="utf-8"))
        for sample_id in payload.get("sample_ids") or []:
            match = SAMPLE_ID.fullmatch(str(sample_id))
            if not match:
                raise ValueError(f"invalid reserved sample id {sample_id!r}")
            used.add(int(match.group(1)))
    return used


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mothers", nargs="+")
    parser.add_argument("--drafts", type=Path, default=PROJECT / "data/human_mothers/draft")
    parser.add_argument("--first", type=int, required=True,
                        help="第一个样本号；每份母本占连续三个")
    parser.add_argument("--overwrite", action="store_true",
                        help="覆盖已有的 sample_number（默认拒绝）")
    parser.add_argument(
        "--reserved-id-file",
        type=Path,
        default=RESERVED,
        help="已经出现在诊断或工程门结果中、但不在正式 runtime 的保留号",
    )
    args = parser.parse_args()

    by_id = {}
    for path in sorted(args.drafts.glob("*.json")):
        draft = json.loads(path.read_text(encoding="utf-8"))
        by_id[draft.get("mother_id")] = (path, draft)

    missing = [m for m in args.mothers if m not in by_id]
    if missing:
        raise SystemExit(f"找不到这些母本：{missing}")

    taken = used_numbers(args.reserved_id_file)
    plan = {}
    number = args.first
    for mother in args.mothers:
        wanted = {number, number + 1, number + 2}
        clash = sorted(wanted & taken)
        if clash:
            raise SystemExit(f"{mother} 要的 {sorted(wanted)} 和已有样本号撞了：{clash}")
        plan[mother] = number
        taken |= wanted
        number += 3

    for mother, first in plan.items():
        path, draft = by_id[mother]
        existing = draft.get("sample_number")
        if existing is not None and not args.overwrite:
            raise SystemExit(f"{mother} 已经有 sample_number={existing}，"
                             f"要改就加 --overwrite")
        draft["sample_number"] = first
        # `sample_prefix` was the extractor's guess at the same thing and is
        # what the builder does not read. Leaving both in place means two
        # answers to one question in the file a person opens next.
        draft.pop("sample_prefix", None)
        path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {mother}  ->  PB1-GOAL-{first:03d} / {first+1:03d} / {first+2:03d}")
    print(f"\n{len(plan)} 份母本编号完成，没有和已有样本撞号。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
