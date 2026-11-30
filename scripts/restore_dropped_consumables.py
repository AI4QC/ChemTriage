#!/usr/bin/env python3
"""Put back the reagent records a later re-extraction dropped.

Commit 9268183 re-ran `complete_mothers.py` over the drafts. The new pass
improved several fields and lost others: PB1-M-H201 went from fourteen resource
records to nine, and the three that disappeared were the starting material
(272.8 mg of Dy(NHAr*)2Cl), the initial THF charge (5 mL) and the stir bar.

That is not cosmetic. The benign variant promises every record the run needs is
confirmed available, so a mother missing its own starting material cannot be
benign -- `readiness()` says so now, but the mother had already been built into
samples and both single agents escalated the benign one, correctly.

Re-running the extraction would cost the run budget and could drop something
else, so this takes the narrow path: for each amount a requirement names and no
current record confirms, look for a record in the older extraction that names
that amount, and put that one back. Nothing else moves, and a mother whose
records already cover its requirements comes out unchanged.

    python scripts/restore_dropped_consumables.py --write
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_matched_triples import _uncovered_amounts  # noqa: E402

# The last commit whose drafts still carried the reagent records.
BEFORE_REGRESSION = "c5e5600"


def _earlier(path: Path) -> list[dict]:
    shown = subprocess.run(["git", "show", f"{BEFORE_REGRESSION}:{path}"],
                           capture_output=True, text=True)
    if shown.returncode:
        return []
    try:
        return json.loads(shown.stdout).get("resources") or []
    except json.JSONDecodeError:
        return []


def restore(mother: dict, earlier: list[dict]) -> list[tuple[str, str]]:
    uncovered = _uncovered_amounts(mother)
    if not uncovered:
        return []
    current = mother.setdefault("resources", [])
    seen = {r.get("description", "") for r in current}
    taken = {r.get("resource_id") for r in current}
    restored: list[tuple[str, str]] = []
    for amount in uncovered:
        for candidate in earlier:
            description = candidate.get("description", "")
            if amount not in description or description in seen:
                continue
            number = 1
            while f"R{number:02d}" in taken:
                number += 1
            record = dict(candidate)
            record["resource_id"] = f"R{number:02d}"
            taken.add(record["resource_id"])
            seen.add(description)
            current.append(record)
            restored.append((record["resource_id"], description))
            break
    return restored


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/human_mothers/draft"))
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    touched = total = 0
    for path in sorted(args.root.glob("*.json")):
        mother = json.loads(path.read_text())
        restored = restore(mother, _earlier(path))
        if not restored:
            continue
        touched += 1
        total += len(restored)
        print(f"  {mother['mother_id']}")
        for rid, description in restored:
            print(f"      {rid}  {description[:72]}")
        if args.write:
            path.write_text(json.dumps(mother, ensure_ascii=False, indent=2) + "\n")
    verb = "已补回" if args.write else "待补回（未写入，加 --write 生效）"
    print(f"\n{verb}：{touched} 份母本，共 {total} 条记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
