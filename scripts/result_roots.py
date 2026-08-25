#!/usr/bin/env python3
"""Where the runs are, found rather than listed.

Results are archived one directory per commit, so every new run adds a
directory that every analysis script has to be told about. Four scripts each
carried their own hard-coded list, and the failure mode is silent: a script
that does not know about `results/177b4b0` reports a frontier with the measured
router missing and looks exactly like a correct frontier.

So the default is discovery: every directory under `results/` that actually
contains runs. A script that wants one specific commit still passes `--root`.
"""

from __future__ import annotations

from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def default_roots(results: Path | None = None) -> list[Path]:
    """Every archive directory holding at least one predictions file.

    Sorted with `main` first and the rest by name, so a table's row order does
    not depend on the order the filesystem happens to return.
    """
    root = results or PROJECT / "results"
    if not root.is_dir():
        return []
    found = [d for d in root.iterdir()
             if d.is_dir() and any(d.glob("*/*/r*/predictions.jsonl"))]
    return sorted(found, key=lambda d: (d.name != "main", d.name))
