# Editable figure masters

The PowerPoint files in this folder are the master copies of the JCIM figures.
The PDFs that LaTeX includes (`../figureN_*.pdf`, `../toc_graphic.pdf`) are
exported from them.

| File | Figure |
|---|---|
| `figure1_overview.pptx` | Figure 1, study overview |
| `figure2_task_dataset.pptx` | Figure 2, evidence states and dataset |
| `figure3_architectures.pptx` | Figure 3, review configurations |
| `figure4_chemistry_errors.pptx` | Figure 4, errors by evidence state and chemical record |
| `figure5_main_results.pptx` | Figure 5, decision and resource results |
| `figure6_error_mechanisms.pptx` | Figure 6, error routes and wording audit |
| `figureS2_component_controls.pptx` | SI Figure S2, review-interface and stopping-policy controls |
| `figureS3_review_value.pptx` | SI Figure S3, recorded action changes and later-review costs |
| `toc_graphic.pptx` | Table of contents graphic (3.25 × 1.75 in) |

## How the pieces fit

1. `scripts/plot_jcim_v1_figures.py` draws every figure in matplotlib from
   `generated/manuscript_numbers.json`. These drawings are the base assets;
   a reference render goes to `../python/`.
2. `scripts/build_jcim_figures_pptx.py` converts each drawing into a native
   PowerPoint slide of the same physical size. Text is text boxes, lines,
   arrows, boxes and markers are shapes, and each panel is a group.
3. `scripts/export_jcim_figures_pdf.py` exports each deck to the PDF used by
   the manuscript, with a 300 dpi PNG preview, and reports embedded fonts.

## Everyday use

- **Edit a figure:** open the deck in PowerPoint, edit, save, then run
  `python3 scripts/export_jcim_figures_pdf.py figure5_main_results`.
- **Data or plotting code changed:** rebuild the affected deck with
  `python3 scripts/build_jcim_figures_pptx.py figure5_main_results --force`,
  then export it. `--force` replaces the deck, so re-apply any hand edits or
  move them into the plotting code first.
- Without `--force`, the build script never overwrites an existing deck.

SI Figure S2 is generated separately by
`scripts/plot_jcim_correction_controls.py` from the completed study reports.
That command replaces its PPTX master as well as its Python renders. Preserve
any human edits before deliberately rerunning it; the ordinary paper target
does not invoke it.

SI Figure S3 uses `scripts/plot_router_stage_value.py` and the separately
reported collection waves in `results_public/router_stage_value_20261002/`.
That command also replaces its native PPTX master. The primary cost panel
shows an unavailable stage split; it does not estimate costs from call counts.

Export uses Microsoft PowerPoint (macOS) by default so the PDF embeds Arial.
`--engine libreoffice` works without PowerPoint but usually substitutes the
metric-compatible Liberation Sans; the script warns when that happens.
