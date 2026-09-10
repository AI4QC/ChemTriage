# ChemConsensus manuscript v1

This directory is the canonical source for the new held-out-r1 manuscript. The
older files in `paper/sections/` describe superseded experiments and are not
valid sources for this draft.

The manuscript is being built from four repository-controlled evidence roots:

1. the frozen development/held-out dataset boundary;
2. the protocol-amended held-out r1 evaluation;
3. the post-hoc secondary error analysis; and
4. the implemented and locally validated three-state platform.

`manuscript_contract.json` records the claim boundary, source files, analysis
populations, unresolved author declarations, and required displays. Generated
numbers, tables, and figures will be written under `generated/` and `figures/`.
No final manuscript number may be copied from the historical TeX draft.

Current status (2026-09-10): advisor-reviewable manuscript in ACS Fast Format. The reporting layer, figures,
tables, bibliography, internal review, and Letter-size PDF have passed
the local checks below. The package is not submission-ready because the public
release identifiers and accountable author declarations are still unconfirmed.

## Rebuild from the repository root

```bash
make paper-jcim-v1
```

The target uses the locked project environment plus the `paper` extra for
Matplotlib, regenerates every numeric/table/figure artifact, compiles with
`latexmk`, and runs the manuscript audit. A TeX installation providing
`latexmk` and `pdflatex` is required.

## Audit

```bash
python3 scripts/build_jcim_v1_artifacts.py --check
python3 scripts/plot_jcim_v1_figures.py --check
python3 scripts/check_jcim_v1_manuscript.py
python3 scripts/check_jcim_v1_manuscript.py --check
python3 /Users/nagato/.codex/skills/citation-management/scripts/validate_citations.py \
  paper/jcim_v1/references.bib --check-dois \
  --report paper/jcim_v1/literature/citation_validation.json
python3 /Users/nagato/.codex/skills/peer-review/scripts/lint_review.py \
  paper/jcim_v1/review/JCIM_INTERNAL_REVIEW.md \
  -o paper/jcim_v1/review/review_lint.json --force
```

The citation validator is intentionally used for BibTeX and DOI validation
without its single-file `--manuscript` option: `main.tex` delegates prose to
`\input{sections/...}`, which that external checker does not expand. Citation
usage across the complete multi-file manuscript is checked by
`check_jcim_v1_manuscript.py` against the bibliography and source ledger.
The 7 September 2026 Nature Machine Intelligence article was still advance
online when checked: the publisher and Crossref supplied no volume or page
range. Its BibTeX note records that status, and the manuscript audit permits
only those two expected recommended-field warnings.

## Boundaries that remain visible in v1

- The original nine-unit gate failed; the pre-truth r1 amendment does not
  rewrite that result.
- The favorable accuracy and cost observations apply to the complete H3
  configuration. This experiment does not isolate one router component.
- H3 did not pass the strict no-increase unsafe-release gate against Sol and is
  not described as safer than Sol.
- The held-out set received source-bound author-plus-Codex audit, not
  independent human-chemist validation.
- The Streamlit artifact is an implemented local test interface. It is not a
  shared community service, a live-model usability study, or laboratory
  authorization software.

## JCIM format revision, 10 September 2026

The canonical title and abstract are synchronized with the standalone SI. The
main text uses Introduction, Methods, Results (including the interface),
Discussion, and Conclusions. Platform implementation details are in SI Section
S3. Associated Content describes the separate SI; the TOC graphic follows the
references. This is an initial-submission layout, not an ACS production proof.
See [the revision record](review/JCIM_FORMAT_REVISION_20260910.md) for scope and remaining author fields.

To compile SI from this directory after generating its tables and prompts:

```bash
latexmk -norc -pdf -interaction=nonstopmode -halt-on-error -outdir=build_si si.tex
```

SI requires `array` and `fvextra` for wrapping the source table and prompt text.
Frozen prompt text files are unchanged; long lines wrap only in the PDF. The
warning emoji is rendered as a triangle, with its emoji variation selector
suppressed for pdfLaTeX compatibility.

## Scientific revision after the format pass

The platform screenshot is now **SI Figure S1**, as requested, and the main
text retains four scientific figures. SI Section S4 traces all six unsafe
releases to frozen input pivots and truth requirements. Rebuild that descriptive
trace with `python3 scripts/build_jcim_case_audit.py` from the repository root.
The primary r1 outcomes remain unchanged. See
[the chemistry/computing review](review/CHEMISTRY_COMPUTING_REVIEW_20260910.md).

## JCIM content upgrade

The 10 September content upgrade centers the paper on chemical record
applicability and the observed accuracy/error/cost tradeoffs. It distinguishes
the binary template shortcut from three-state discrimination and preserves the
failed safety check. Extended, uncited LLM background studies remain in
`literature/background_reading_20260910.bib` with their source records.
See [the content revision record](review/JCIM_CONTENT_UPGRADE_20260910.md).
