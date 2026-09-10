# ChemConsensus manuscript v1

This directory is the canonical source for the new held-out-r1 manuscript. The
older files in `paper/sections/` describe superseded experiments and are not
valid sources for this draft.

The manuscript and Supporting Information are built from repository-controlled evidence including:

1. the frozen development/held-out dataset boundary;
2. the protocol-amended held-out r1 evaluation;
3. the post-hoc secondary error analysis; and
4. the implemented and locally validated three-state platform;
5. the post-hoc benchmark-construction and chemical-case audits; and
6. cached Europe PMC attribution metadata and a bounded static prompt-source inventory.

`manuscript_contract.json` records the claim boundary, source files, analysis
populations, unresolved author declarations, and required displays. Generated
numbers, tables, and figures will be written under `generated/` and `figures/`.
No final manuscript number may be copied from the historical TeX draft.

Current status (2026-09-10): advisor-reviewable manuscript in ACS Fast Format.
The package is not submission-ready. The released held-out packets contain
label-correlated writing patterns: a fixed phrase separates approve from
nonapprove, and a grouped surface-text baseline predicts 92 of 102 full
three-state labels from the changed pivot description alone. The current run
therefore records a configuration comparison but cannot confirm chemical
evidence adjudication. Public release identifiers and accountable author
declarations also remain unconfirmed.

## Rebuild from the repository root

```bash
make paper-jcim-v1
```

The target regenerates the chemical-case audit, static prompt-source inventory,
source bibliography, numeric tables, and figures; compiles both `main.tex` and
`si.tex`; and runs the manuscript audit. A TeX installation providing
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
- A fixed template rule separates approve from nonapprove on 99 of 102 held-out
  records. A leave-one-source-paper-mother-out pivot-description baseline also
  classifies 92 of 102 full three-state labels. The manuscript therefore does
  not attribute the measured differences to chemical evidence adjudication.
- The prompt release is a static source inventory from files matching the
  recorded execution commit. It is not a complete per-call transcript because
  dynamic committee prompts were not retained.
- The final held-out records and reference labels received human review and
  sign-off. The older postbuild audit file records an earlier review stage and
  does not describe the final status. Human sign-off does not imply laboratory
  authorization or make 102 matched variants independent chemical sources.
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

SI uses `array` and `listings` to wrap the source table and prompt text. Exact
Unicode is retained in the released text files; five display glyphs are
transliterated only in the PDF listings for portable pdfLaTeX compilation.

## Scientific revision after the format pass

The platform screenshot is now **SI Figure S1**, as requested, and the main
text retains four scientific figures. SI Section S4 traces all six unsafe
releases to frozen input pivots and truth requirements. Rebuild that descriptive
trace with `python3 scripts/build_jcim_case_audit.py` from the repository root.
The primary r1 outcomes remain unchanged. See
[the chemistry/computing review](review/CHEMISTRY_COMPUTING_REVIEW_20260910.md).

## JCIM content upgrade

The 10 September content upgrade centers the paper on chemical record
applicability and the observed accuracy/error/cost tradeoffs. The later
pivot-text audit shows that construction cues extend across full three-state
discrimination; the failed safety check remains visible. Extended, uncited LLM
background studies remain in
`literature/background_reading_20260910.bib` with their source records.
See [the content revision record](review/JCIM_CONTENT_UPGRADE_20260910.md).
