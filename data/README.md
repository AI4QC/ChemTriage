# Data directory — active plan benchmark

## Paper records

The manuscript's primary inputs and reference actions are under
`scientific_safety/plan_benchmark_v1/source_bound/h3_publication/`: 102 matched
records from 34 publications, with 34 reference actions in each class. Human
chemistry review and sign-off are complete. Each publication is one dependent
triple and one source-content unit.

The later confirmed H424/H501 corrections are stored separately under
`scientific_safety/plan_benchmark_v1/provisional/targeted_review_amendment_20260929/`.
They do not replace the original primary records. Paired wording-study inputs
and inherited references are released with
`../results/supplementary_studies/wording_pair/datasets/`.
See the repository README for direct reading links.

The active scientific-safety dataset is `scientific_safety/plan_benchmark_v1/`.
It evaluates a chemical plan through fixed-plan review, fixed-plan repair, and
goal-to-terminal execution. Legacy scenario-oriented samples are not active
inputs and must not be used to establish benchmark truth.

## Active directories

- `scientific_safety/plan_benchmark_v1/`: mothers, runtime inputs, private truth,
  schemas, splits, traces, and audits for the new benchmark.
- `knowledge_base/`: supporting identity/property/rule data only. It cannot by
  itself establish a decision-critical benchmark claim.
- `cache/` and `chroma_db/`: optional ignored runtime caches. A clean checkout
  may not contain them; when present, rebuild them only from the active source
  registry.

## Historical data

The historical datasets, legacy `sources/` collection, and earlier hard-pilot
benchmark data have been removed from the working tree. They are not inputs to
the documented paper-result recomputation, but older construction scripts and
tests may still refer to them. Tracked files remain available in Git history.

The older scenario-evaluation interface accepts separately supplied scenario
files; its historical datasets are not bundled. The paper's matched-record
JSONL has a different schema and is evaluated through the paper scripts. The
optional manual, SOP and accident retrieval collections are also not bundled;
users must supply their own sources for those collections.
