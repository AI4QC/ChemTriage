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

Current status: advisor-reviewable manuscript v1. The reporting layer, figures,
tables, bibliography, internal review, and 15-page Letter-size PDF have passed
the local checks below. The package is not submission-ready because the public
release identifiers and accountable author declarations are still unconfirmed.

## Rebuild from the repository root

```bash
python3 scripts/build_jcim_v1_artifacts.py
python3 scripts/plot_jcim_v1_figures.py
latexmk -cd -pdf -interaction=nonstopmode -halt-on-error \
  -outdir=build paper/jcim_v1/main.tex
```

If `latexmk` is run from `paper/jcim_v1/` instead, use
`latexmk -pdf -interaction=nonstopmode -halt-on-error -outdir=build main.tex`.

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
