# hard_100_v1 canonical data package

`hard_100_v1` is the canonical logical release formed from the frozen
`hard_pilot_60_v2` and `hard_pilot_40_v3` parent batches.  Parent files and
raw sources are retained at their verified paths so earlier API experiments
remain reproducible.

## Canonical relationship

```text
source_catalog.json
  -> source_claims.json
  -> ../../mothers/hard_100_v1.jsonl
  -> sample_specs.jsonl
  -> ../../runtime/<task>/hard_100_v1.jsonl
  -> ../../truth/<task>/hard_100_v1.truth.jsonl
```

Use `sample_to_mother_source_map.jsonl` for one-row-per-sample traceability and
`mother_to_source_sample_map.jsonl` for one-row-per-mother traceability.

## Counts

- 45 verified source records
- 188 source-grounded claims
- 25 unique mothers/families
- 100 samples: 50 review, 25 repair, 25 goal-to-terminal
- 60 hard, 30 medium, 10 easy

## Rebuild and validate

```powershell
python scripts\organize_plan_benchmark_hard_100_v1.py
```

The command is deterministic. It rewrites only the canonical `hard_100_v1`
views and audit files; it does not mutate either frozen parent batch.

