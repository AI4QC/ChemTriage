# H3 candidate and protocol provenance

This directory contains historical construction records that are useful for
auditing how the final source-bound benchmark was assembled. They are not the
formal held-out dataset or the primary r1 result.

The formal data boundary is
`data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/dataset_lock.json`.
Only the 34 mothers listed there enter the held-out analysis. Files labelled
`provisional`, candidate-pool records, non-admitted mother drafts, and optional
human-review templates do not change membership, truth, or reported metrics.

`meor_h3_publication_data_boundary_20260830.json` records an earlier boundary
state. The dataset-lock-bound 2026-08-31 boundary and preregistration are the
current formal versions. `meor_h3_restart3_continuation_20260831.json` records
execution continuity after a provider interruption; it does not authorize a
retry of an already attempted provider failure.

These records contain no raw model response or provider error log. Their
presence supports process audit only and must not be cited as an independent
human-chemist validation or as additional held-out evidence.
