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


def cohort_dirs(cohorts) -> set[str]:
    """The result directories a cohort group is allowed to be read from.

    Results live in `results/<commit>/goal_<cohort>/<condition>/r<n>/`, and the
    analysis scripts all glob `goal_*` and then keep whatever sample ids appear
    in the group's truth file. That was unambiguous while every sample id
    belonged to exactly one cohort. It stopped being unambiguous when
    `human_v2` was built as a superset of `human_v1`: the two directories carry
    the same 33 ids from two independent rounds, both match the glob, and the
    one the filesystem happens to return last silently wins.

    The count comes out right either way, which is what makes it dangerous --
    99 runs from a blend of two rounds looks exactly like 99 runs from one. So
    the directory is derived from the cohort rather than discovered.
    """
    return {f"goal_{cohort}" for cohort in cohorts}

