# Figures

`manuscript/` holds the final figure PDFs; `scripts/` checks them against the
released results and can export them again.

| File | Figure |
|---|---|
| `manuscript/main/figure_1.pdf` – `figure_7.pdf` | Main Figures 1–7 |
| `manuscript/supplementary/figure_s1.pdf` – `figure_s4.pdf` | Supporting Information Figures S1–S4 |

The supplementary files are numbered to match the captions. In the manuscript
source, S2–S4 use the files `figs3.pdf`, `figs4.pdf` and `figs5.pdf`; the former
supplementary component figure was incorporated into main Figure 7.

## Check and export

From the repository root:

```bash
make figures
```

```bash
make figures FIG_OUT=/path/to/output
```

The first command only reads and checks: it confirms that each PDF is the pinned
manuscript version and that every plotted value matches the released results
(11 figures, 195 bindings). The second also writes the figures to `FIG_OUT`,
which must be outside `figures/` and `results/`. No model calls are made.

Figure 3 uses Liberation Sans. On Linux it is usually in
`/usr/share/fonts/truetype/liberation2`; elsewhere set `CHEMTRIAGE_FONT_DIR` to a
directory containing `LiberationSans-Regular.ttf` and `LiberationSans-Bold.ttf`.
The other statistical figures use the Arial font embedded in the PDFs.

## How the scripts stay consistent with the PDFs

- `scripts/results.py` reads `results/`; the numerical diagnostics call
  `scripts/analyze_numerical_diagnostics.py` at the repository root.
- `scripts/bindings.py` maps each result to the text, bars, dot arrays and
  intervals already placed in the PDFs, keeping figure numbers, axes, colours
  and panel structure.
- `scripts/pdf_layout.py` reuses the layout, fonts and illustration objects of
  the PDFs. **The PDFs are required layout inputs; this is not a drawing
  implementation independent of them.**
- `scripts/reference_files.py` pins the PDF versions. A changed PDF or a result
  value that does not match raises an error instead of producing a figure that
  disagrees with the paper.

## Scope per figure

| Figure | Treatment and sources |
|---|---|
| 1, 2, 4, 5 | Keeps the case and workflow schematics and illustrations; checks the terminal decisions, fallbacks and retries they show against `results/primary/runs.csv` and `results/corrected_inputs/committee_policy_replay.json`. The case chemistry and narrative follow the paper. |
| 3 | Recomputes, from `results/primary/runs.csv`, the set returned by all three workflows, the stratified action counts and the paired counts; keeps the case-illustration panel. |
| 6 | Reads paired performance, archived intervals and resource use from the primary runs and `results/primary/formal_evaluation/heldout_r1_amended_evaluation.json`. |
| 7 | Reads interface performance, cost and stage transitions from `results/supplementary_studies/prompt_matched/evaluation.json` and `results/router_stage_analysis/summary.json`. |
| S1 | Pairs `results/supplementary_studies/committee_pair/per_sample.csv` and recomputes both error types. |
| S2 | Reads BTA, text diagnostics and return rates from the wording-pair `summary.json` and `surface_diagnostics.json`. |
| S3, S4 | Recomputes counts, quantity-match rates and intervals from the two per-record CSV files in `results/numerical_diagnostics/`. |

The S3 intervals use the exact eight-source enumeration of the repository
analysis script and agree with the manuscript at the one decimal place it shows;
they are not a rerun of the original random bootstrap. The model rationales in S4
and the PXRD intervention narrative in Figure 4 come from the manuscript, because
the per-record decision tables do not contain the full rationale text.
