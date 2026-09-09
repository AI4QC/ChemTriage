"""Fail when a deprecated term from the manuscript terminology ledger appears in prose.

The ledger lives in the manuscript contract. Two terms carried different meanings
across the two source drafts, so the merged manuscript renames rather than
reconciles them by context. A deprecated form is allowed only as part of the
longer canonical form that replaced it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CONTRACT = PROJECT / "paper" / "jcim_v1" / "manuscript_contract.json"

# A deprecated term is not a violation when it appears inside its replacement.
ALLOWED_SUPERSTRINGS = {
    "frozen cohort": ("code-frozen cohort",),
    "development cohort": (),
    "development set": ("router-development set",),
    "human cohort": (),
    "matched variant": (),
}


def load_deprecated() -> dict[str, str]:
    ledger = json.loads(CONTRACT.read_text(encoding="utf-8")).get("terminology_ledger", {})
    return {term: spec["replace_with"] for term, spec in ledger.get("deprecated", {}).items()}


def scan(path: Path, deprecated: dict[str, str]) -> list[tuple[int, str, str]]:
    hits: list[tuple[int, str, str]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("%"):
            continue
        for term, replacement in deprecated.items():
            for match in re.finditer(re.escape(term), line, flags=re.IGNORECASE):
                window = line[max(0, match.start() - 24) : match.end()]
                if any(allowed in window.lower() for allowed in ALLOWED_SUPERSTRINGS.get(term, ())):
                    continue
                hits.append((lineno, term, replacement))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="*", type=Path,
                        help="TeX files to scan (default: both manuscripts' sections)")
    args = parser.parse_args()

    paths = args.paths or sorted(
        list((PROJECT / "paper" / "jcim_v1" / "sections").glob("*.tex"))
        + list((PROJECT / "paper" / "sections").glob("*.tex"))
    )
    deprecated = load_deprecated()
    if not deprecated:
        print("no terminology ledger in the contract", file=sys.stderr)
        return 2

    total = 0
    for path in paths:
        for lineno, term, replacement in scan(path, deprecated):
            rel = path.relative_to(PROJECT)
            print(f"{rel}:{lineno}: deprecated {term!r} -> use {replacement!r}")
            total += 1

    print(f"\n{total} deprecated-term occurrence(s) across {len(paths)} file(s)")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
