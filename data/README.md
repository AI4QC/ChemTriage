# Data directory — active plan benchmark

The active scientific-safety dataset is `scientific_safety/plan_benchmark_v1/`.
It evaluates a chemical plan through fixed-plan review, fixed-plan repair, and
goal-to-terminal execution. Legacy scenario-oriented samples are not active
inputs and must not be used to establish benchmark truth.

## Active directories

- `sources/`: newly downloaded sources and curated authoritative legacy files.
- `scientific_safety/plan_benchmark_v1/`: mothers, runtime inputs, private truth,
  schemas, splits, traces, and audits for the new benchmark.
- `knowledge_base/`: supporting identity/property/rule data only. It cannot by
  itself establish a decision-critical benchmark claim.
- `cache/` and `chroma_db/`: optional ignored runtime caches. A clean checkout
  may not contain them; when present, rebuild them only from the active source
  registry.

## Historical data

All pre-plan-benchmark samples, mothers, source indexes, sources, and retrieval
caches are preserved under
`historical_datasets/legacy_pre_plan_benchmark_20260719/`. They are excluded
from active dataset discovery.

