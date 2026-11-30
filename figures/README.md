# ChemTriage figure sources

`manuscript/` contains the seven main and four supplementary figure PDFs used by
the current manuscript. The plotting and assembly package described below is an
earlier figure set; it does not regenerate the current seven-figure sequence.

The current supplementary files are numbered S1–S4 to match the manuscript
captions. In the manuscript source, S2–S4 use the files `figs3.pdf`, `figs4.pdf`
and `figs5.pdf`, respectively. The former supplementary component figure was
incorporated into main Figure 7.

## Install and build

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/build.py
```

Outputs are written to `build/`, including `figures.pdf` and 11 individual PDFs with captions. The build can be run from any working directory.

Arial is used automatically on macOS; DejaVu Sans is supported on Linux. On other systems, set `CHEMTRIAGE_FONT_REGULAR` and `CHEMTRIAGE_FONT_BOLD` to available TrueType font paths. A different font can change text wrapping.

To redraw statistical panels S2–S5 before assembly:

```sh
python scripts/build.py --redraw-supplements
```

## Earlier figure-assembly package

The default build assembles preserved main-panel PDFs and approved artwork, adds the case panels and captions, and uses preserved S2–S5 PDFs. It does **not** redraw all main panels from raw benchmark records. The optional statistical build redraws S2–S5 from the included summaries and reported aggregate counts; several diagnostic values are explicitly encoded in the plotting script. This is not a new statistical evaluation.

`reference/figures.pdf` is an earlier reference rendering; its correspondence to
the current manuscript figures is not certified by this package.

The default and optional redraw builds have not been fully validated in a clean environment.

## Layout

- `scripts/build.py`: command-line entry point.
- `scripts/assemble.py`: figure composition and captions.
- `scripts/approved_panels.py`: approved case-image placement and labels.
- `scripts/plot_supplements.py`: statistical plots S2–S5.
- `assets/`: retained vector panels, approved illustration and crop boundaries.
- `data/`: captions and statistical input summaries.
- `reference/`: retained reference PDF.

See `PROVENANCE.md` for source mapping and limitations. This directory is intended for inclusion in the ChemTriage repository; see its root LICENSE.
