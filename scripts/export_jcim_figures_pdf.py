#!/usr/bin/env python3
"""Export the editable PowerPoint figure masters to the PDFs LaTeX includes.

Each ``paper/jcim_v1/figures/editable/<stem>.pptx`` becomes
``paper/jcim_v1/figures/<stem>.pdf`` plus a 300 dpi PNG preview. The default
engine is Microsoft PowerPoint (macOS, via AppleScript), which embeds the real
Arial font. LibreOffice is available as a fallback; it usually substitutes the
metric-compatible Liberation Sans, and the script reports that substitution.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
FIGURES = PROJECT / "paper" / "jcim_v1" / "figures"
EDITABLE = FIGURES / "editable"


def export_powerpoint(pptx: Path, pdf: Path) -> None:
    script = f'''
tell application "Microsoft PowerPoint"
    open POSIX file "{pptx}"
    set pres to active presentation
    save pres in POSIX file "{pdf}" as save as PDF
    close pres saving no
end tell
'''
    subprocess.run(["osascript", "-e", script], check=True, capture_output=True, text=True)


def export_libreoffice(pptx: Path, pdf: Path) -> None:
    soffice = shutil.which("soffice") or "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(pptx)],
                       check=True, capture_output=True, text=True, timeout=180)
        shutil.move(str(Path(tmp) / f"{pptx.stem}.pdf"), pdf)


def embedded_fonts(pdf: Path) -> set[str]:
    if not shutil.which("pdffonts"):
        return set()
    out = subprocess.run(["pdffonts", str(pdf)], capture_output=True, text=True).stdout.splitlines()[2:]
    return {line.split()[0].split("+")[-1] for line in out if line.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stems", nargs="*", help="figures to export (default: every deck in figures/editable)")
    parser.add_argument("--engine", choices=("powerpoint", "libreoffice"), default="powerpoint")
    args = parser.parse_args()

    decks = [EDITABLE / f"{s}.pptx" for s in args.stems] if args.stems else sorted(EDITABLE.glob("*.pptx"))
    missing = [d for d in decks if not d.exists()]
    if missing:
        print("missing deck(s): " + ", ".join(str(d.relative_to(PROJECT)) for d in missing), file=sys.stderr)
        return 1

    exporter = export_powerpoint if args.engine == "powerpoint" else export_libreoffice
    status = 0
    for deck in decks:
        pdf = FIGURES / f"{deck.stem}.pdf"
        exporter(deck.resolve(), pdf.resolve())
        if shutil.which("pdftoppm"):
            subprocess.run(["pdftoppm", "-r", "300", "-png", "-singlefile", str(pdf), str(FIGURES / deck.stem)], check=True)
        fonts = embedded_fonts(pdf)
        substituted = sorted(f for f in fonts if not f.startswith("Arial"))
        note = f"  fonts: {', '.join(sorted(fonts))}" if fonts else ""
        print(f"exported {pdf.relative_to(PROJECT)}{note}")
        if substituted:
            print(f"  warning: non-Arial fonts embedded: {', '.join(substituted)}", file=sys.stderr)
            status = status or 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
