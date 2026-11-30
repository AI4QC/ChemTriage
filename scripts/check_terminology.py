"""Fail when a deprecated term from the manuscript terminology ledger appears in prose.

The ledger lives in the manuscript contract. Several labels carried different meanings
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


def load_deprecated() -> dict[str, str]:
    ledger = json.loads(CONTRACT.read_text(encoding="utf-8")).get("terminology_ledger", {})
    return {term: spec["replace_with"] for term, spec in ledger.get("deprecated", {}).items()}


def visible_tex(text: str) -> str:
    """Remove unescaped TeX comments without changing line numbers."""
    visible: list[str] = []
    for line in text.splitlines(keepends=True):
        match = re.search(r"(?<!\\)%", line)
        if match:
            ending = "\n" if line.endswith("\n") else ""
            line = line[: match.start()] + ending
        visible.append(line)
    return "".join(visible)


def canonical_paths() -> list[Path]:
    generated = [
        path
        for path in (PROJECT / "paper" / "jcim_v1" / "generated").glob("*.tex")
        if path.name != "si_prompts.tex"
    ]
    return sorted(
        list((PROJECT / "paper" / "jcim_v1" / "sections").glob("*.tex"))
        + generated
        + [PROJECT / "paper" / "jcim_v1" / "main.tex", PROJECT / "paper" / "jcim_v1" / "si.tex"]
    )


def default_paths() -> list[Path]:
    return sorted(
        canonical_paths()
        + list((PROJECT / "paper" / "sections").glob("*.tex"))
        + [PROJECT / "paper" / "main.tex"]
    )


def scan(path: Path, deprecated: dict[str, str]) -> list[tuple[int, str, str]]:
    text = path.read_text(encoding="utf-8")
    visible = visible_tex(text)
    hits: list[tuple[int, str, str]] = []
    for term, replacement in deprecated.items():
        pattern = r"[-\s]+".join(re.escape(part) for part in term.split())
        for match in re.finditer(pattern, visible, flags=re.IGNORECASE):
            normalise = lambda value: re.sub(r"[-\s]+", " ", value.lower()).strip()
            if normalise(term) in normalise(replacement):
                replacement_pattern = r"[-\s]+".join(
                    re.escape(part) for part in replacement.split()
                )
                covered = any(
                    allowed.start() <= match.start() and allowed.end() >= match.end()
                    for allowed in re.finditer(
                        replacement_pattern, visible, flags=re.IGNORECASE
                    )
                )
                if covered:
                    continue
            lineno = visible.count("\n", 0, match.start()) + 1
            hits.append((lineno, term, replacement))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="*", type=Path,
                        help="TeX files to scan (default: canonical generated/prose files and historical sections)")
    args = parser.parse_args()

    paths = args.paths or default_paths()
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
