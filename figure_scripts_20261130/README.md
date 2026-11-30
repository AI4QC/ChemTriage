# Figure scripts aligned with the final manuscript PDFs (2026-11-30)

These scripts correspond to main Figures 1–7 and Supporting Information Figures
S1–S4 in [`figures/manuscript/`](../figures/manuscript/). This directory is a
separate addition; the existing figure directory is unchanged. It contains only
scripts, their dependency list and this note; it adds no rendered figures,
comparison images, data copies or earlier iterations.

## Usage

Run from the repository root:

```sh
python -m pip install -r figure_scripts_20261130/requirements.txt
python figure_scripts_20261130/build.py --check
```

`--check` only reads and checks; it writes no figures. To export:

```sh
python figure_scripts_20261130/build.py --out /tmp/chemtriage-figures
```

Figure 3 uses Liberation Sans. On Linux it is usually in
`/usr/share/fonts/truetype/liberation2`; on other systems set
`CHEMTRIAGE_FONT_DIR` to a directory containing `LiberationSans-Regular.ttf` and
`LiberationSans-Bold.ttf`. The other statistical figures use the Arial font
embedded in the PDFs. No model API is needed, and no AI illustrations are
regenerated.

## How the output stays consistent with the existing figures

- `results.py` reads the existing `results/` directory; the numerical diagnostics
  call `scripts/analyze_numerical_diagnostics.py` at the repository root.
- `bindings.py` maps each result to the text, bars, dot arrays and intervals
  already placed in the final PDFs, keeping figure numbers, axes, colours and
  panel structure.
- `pdf_layout.py` reuses the layout, fonts and illustration objects of the
  existing PDFs. **The existing PDFs are required layout inputs and must not be
  deleted; this is not a drawing implementation independent of the PDFs.**
- `reference_files.py` pins the PDF identifiers used for this alignment. A PDF
  version or result value that does not match raises an error, so the scripts
  cannot silently produce a figure that disagrees with the paper.

## Scope per figure

| Figure | Treatment and sources |
|---|---|
| 1, 2, 4, 5 | Keeps the existing case and workflow schematics, including their full vector composition and illustrations; checks the terminal decisions, fallbacks and retries they show against `results/primary/runs.csv` and `results/corrected_inputs/committee_policy_replay.json`. The case chemistry and narrative follow the paper and are not re-derived from the result tables. |
| 3 | Recomputes, from `results/primary/runs.csv`, the set returned by all three methods, the stratified action counts and the two-method paired counts; draws them at the original bar and dot positions and keeps the original case-illustration panel. |
| 6 | Reads paired performance, archived intervals and resource statistics from the primary runs and `results/primary/formal_evaluation/heldout_r1_amended_evaluation.json`; keeps the final two-column layout. |
| 7 | Reads interface performance, cost and stage transitions from `results/supplementary_studies/prompt_matched/evaluation.json` and `results/router_stage_analysis/summary.json`. |
| S1 | Pairs `results/supplementary_studies/committee_pair/per_sample.csv` and recomputes both error types; keeps the original dot array. |
| S2 | Reads BTA, text diagnostics and return rates from the wording_pair `summary.json` and `surface_diagnostics.json`. |
| S3, S4 | Recomputes counts, quantity-match rates and intervals from the two per-record CSV files in `results/numerical_diagnostics/`; keeps the original layout and existing case notes. |

The S3 intervals use the exact eight-source enumeration of the repository
analysis script and agree with the manuscript at the one decimal place it shows;
they are not a rerun of the original random bootstrap. The model rationales in S4
and the PXRD intervention narrative in Figure 4 are kept from the manuscript,
because the per-record decision tables do not contain the full rationale text.

**Reproduction scope: statistical results are bound to the data, and the
manuscript layout and illustrations are kept.** The case figures are retained
manuscript material; these scripts do not claim to rebuild every case
composition independently from the raw experiment records. The paper content,
figure designs and model experiments are unchanged.
