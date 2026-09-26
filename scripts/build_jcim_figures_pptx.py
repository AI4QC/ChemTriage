#!/usr/bin/env python3
"""Build the editable PowerPoint master for every JCIM figure.

The PowerPoint files under ``paper/jcim_v1/figures/editable/`` are the master
copies of the manuscript figures. This script creates them from the
matplotlib figures in ``plot_jcim_v1_figures.py``: every text, line, patch,
marker, and arrow becomes a native PowerPoint object, grouped by panel, so
collaborators can edit wording, colors, and layout directly in PowerPoint.
Numbers still come from ``manuscript_numbers.json`` through the plotting code.

An existing deck is never overwritten unless ``--force`` is given, because it
may carry hand edits. After editing a deck, run ``export_jcim_figures_pdf.py``
to refresh the PDF that LaTeX includes.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import types
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
EDITABLE = PROJECT / "paper" / "jcim_v1" / "figures" / "editable"


def _load_module(name: str, path: Path):
    # Bind the repository's scripts/ directory as the ``scripts`` package even
    # when an unrelated installed package of the same name exists.
    if "scripts" not in sys.modules or getattr(sys.modules["scripts"], "__path__", [None])[0] != str(PROJECT / "scripts"):
        pkg = types.ModuleType("scripts")
        pkg.__path__ = [str(PROJECT / "scripts")]
        sys.modules["scripts"] = pkg
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    plot = _load_module("plot_jcim_v1_figures", PROJECT / "scripts" / "plot_jcim_v1_figures.py")
    convert = _load_module("mpl_to_pptx", PROJECT / "scripts" / "mpl_to_pptx.py")

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stems", nargs="*", help=f"figures to build (default: all of {', '.join(plot.FIGURE_BUILDERS)})")
    parser.add_argument("--force", action="store_true", help="overwrite existing decks, discarding hand edits")
    args = parser.parse_args()

    stems = args.stems or list(plot.FIGURE_BUILDERS)
    unknown = sorted(set(stems) - set(plot.FIGURE_BUILDERS))
    if unknown:
        parser.error(f"unknown figure(s): {', '.join(unknown)}")

    EDITABLE.mkdir(parents=True, exist_ok=True)
    plot.apply_figure_style(frame="open", sizes=(8, 7, 6))
    data = plot.load_numbers()
    built, skipped = [], []
    for stem in stems:
        target = EDITABLE / f"{stem}.pptx"
        if target.exists() and not args.force:
            skipped.append(target)
            continue
        fig = plot.FIGURE_BUILDERS[stem](data)
        convert.figure_to_pptx(fig, target)
        plot.plt.close(fig)
        built.append(target)

    for path in built:
        print(f"built   {path.relative_to(PROJECT)}")
    for path in skipped:
        print(f"kept    {path.relative_to(PROJECT)} (exists; use --force to rebuild)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
