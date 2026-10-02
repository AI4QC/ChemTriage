# ChemTriage JCIM manuscript

This directory contains the current manuscript, Supporting Information and editable figure masters. Historical drafts under `paper/sections/` and dated review records describe earlier states. Use this directory for author revision.

## Current evidence and draft (2 October 2026)

The primary evaluation contains 102 matched records from 34 publications. Each publication contributes supported, missing-evidence and conflicting-evidence variants. Human chemistry review and sign-off are complete, including the confirmed targeted corrections. Independent blinded relabelling was not performed. The original primary request table and reference actions remain unchanged; corrected inputs and later development controls are reported separately.

The revised draft connects three observations: requirement-level review changed decisions, committee program rules could replace stopping judgments with approval, and record wording supplied an additional route to the action. The development comparison gives the same total correct count to ledger-prompt Terra, ledger-prompt Sol and the complete router, at different costs. These results appear in the Results and Discussion, with the complete controls in SI.

The recorded-stage analysis now reports what later router review changed and what it cost, separately for each collection wave. Primary paired actions changed from 70/99 to 71/99 correct; later review corrected five actions and made four incorrect. SI Figure S3 shows the reviewed-record counts and retained stage costs. The original primary comparison is unchanged.

The current compiled drafts are `build/main.pdf` (15 pages) and `build_si/si.pdf` (41 pages). The author-review status and completed study counts are recorded in `generated/revision_status.json`. A one-page cover-letter draft is in `submission/cover_letter_JCIM/`. Public release/reviewer access, CRediT, funding, competing interests and final author approval remain author decisions.

## Regenerate the paper

The manuscript, reviewed inputs, program corrections and recorded analyses are
included together in this checkout and were merged into main through PR #67.
Collaborators no longer need to assemble the earlier stacked PRs. The paper
reads the released correction and recorded-stage analyses under `results_public/`.

From the repository root, prepare the existing project environment and build:

```bash
uv sync --locked --extra paper
make paper-jcim-v1
```

For an already prepared environment outside this checkout:

```bash
make paper-jcim-v1 PY=/absolute/path/to/python
```

The target regenerates the source/case audits, primary numeric tables, correction-wave numeric macros and Python reference figures, compiles both documents, and checks the resulting files, citations and numeric sources. It makes no model requests. A TeX installation with `latexmk` and `pdflatex` is required. The static prompt inventory is read from the primary execution commit recorded in `runs.csv`, so later code changes do not replace historical prompts. Dynamic committee request expansions were not retained.

The build keeps existing editable PPTX masters and the manuscript figure PDFs. Python reference figures are written to `figures/python/`. To change a manuscript figure, edit its master and export it as described below.

## Recompute the correction studies from retained raw records

```bash
python scripts/recompute_correction_studies.py --output-root /new/output/directory
```

This extracts the retained experiment archive into a temporary directory and recomputes the prompt comparison, committee correction, paired wording study, scope comparison, fixed-trace intervention and source-quantity sensitivity. It compares the recomputed counts, error rates, costs, clustered intervals and paired changes with the release. Original plans, predictions and failures are preserved. No model request or repeated human labelling is involved. `results_public/correction_studies_20261001/README.md` describes those inputs.

## Editable figures

Nine native PowerPoint masters are in `figures/editable/`, including SI Figures S2 and S3. Text, lines and markers are editable objects. The manuscript includes PDFs exported from these masters. Existing masters may contain collaborators' edits; the ordinary paper build does not overwrite them.

After editing a master, export the affected figure, for example:

```bash
python scripts/export_jcim_figures_pdf.py figure5_main_results
```

Microsoft PowerPoint is the default export engine. `--engine libreoffice` is also available and usually substitutes metric-compatible Liberation Sans for Arial. See `figures/editable/README.md` for intentional regeneration of a master.

The new stage analysis and Figure S3 can be regenerated without model requests:

```bash
python scripts/analyze_router_stage_value.py
python scripts/plot_router_stage_value.py
python scripts/export_jcim_figures_pdf.py figureS3_review_value --engine libreoffice
```

The plotting command replaces the S3 master; preserve human edits before rerunning it. Its [result README](../../results_public/router_stage_value_20261002/README.md) explains the paired-action and all-request cost denominators.

## Sources and research record

`manuscript_contract.json` identifies the evidence files and claim scope. `literature/source_ledger.json` records the manuscript references, while the local literature folders retain reading copies and summaries. `implementation_notes.md` contains the source reading, scientific rationale, dated corrections and verification history. `review/archive/` preserves the older manuscript audit; the current mechanical check is not a scientific approval or a submission decision.
