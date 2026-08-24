#!/usr/bin/env python3
"""Put back the spaces the JATS full text dropped, in mothers already drafted.

`harvest_human_procedures._text` now repairs this at the source, but a mother
harvested before that repair still carries it, and re-harvesting costs the run
budget that is the project's binding constraint. The repair is not a rewrite:
`itertext()` joins a paragraph and the heading after it with nothing between
them, so "...water and oxygen." and "Synthesis of Metal Complexes" arrive as one
string. This inserts the missing space and touches nothing else -- no word is
added, none is removed, and a text with no seams comes out byte-identical.

It matters because the seam is not cosmetic. In PB1-M-200 the caution sentence
ran on into the first line of the procedure, and that line carried "THF (5 mL)".
The benign variant promises every record covers the run; instead the initial
solvent charge was confirmed nowhere but inside an emergency record. Both single
agents escalated that sample, and both were right to.

    python scripts/repair_jats_seams.py --root data/human_mothers --write
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harvest_human_procedures import SEAM  # noqa: E402

# Only the article's own prose. Identifiers, ids and paths may legitimately
# carry a period before a capital, so they are never rewritten.
PROSE_PATHS = (
    ("context", "known_hazards"),
    ("procedure_text",),
    ("evidence_access", "claims"),
)


def _repair(value):
    """Returns the de-seamed value and how many seams were closed."""
    if isinstance(value, str):
        fixed, n = SEAM.subn(". ", value)
        return fixed, n
    if isinstance(value, list):
        out, total = [], 0
        for item in value:
            fixed, n = _repair(item)
            out.append(fixed)
            total += n
        return out, total
    if isinstance(value, dict):
        out, total = {}, 0
        for key, item in value.items():
            # A claim's statement is prose; its id is not.
            if key in ("statement", "quote", "text"):
                fixed, n = _repair(item)
            else:
                fixed, n = item, 0
            out[key] = fixed
            total += n
        return out, total
    return value, 0


def repair_mother(mother: dict) -> int:
    closed = 0
    for path in PROSE_PATHS:
        node = mother
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
            if node is None:
                break
        if not isinstance(node, dict) or path[-1] not in node:
            continue
        fixed, n = _repair(node[path[-1]])
        node[path[-1]] = fixed
        closed += n
    return closed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/human_mothers"))
    parser.add_argument("--write", action="store_true",
                        help="without this the run only reports")
    args = parser.parse_args()

    files = sorted(p for p in args.root.rglob("*.json"))
    touched = total = 0
    for path in files:
        try:
            mother = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        if not isinstance(mother, dict) or "mother_id" not in mother:
            continue
        closed = repair_mother(mother)
        if not closed:
            continue
        touched += 1
        total += closed
        print(f"  {mother['mother_id']:<12} {closed:>4} 处缝合点  {path}")
        if args.write:
            path.write_text(json.dumps(mother, ensure_ascii=False, indent=2) + "\n")
    verb = "已修复" if args.write else "待修复（未写入，加 --write 生效）"
    print(f"\n{verb}：{touched} 份母本，共 {total} 处")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
