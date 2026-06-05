# Scenario Mothers

This directory stores the **mother-layer cases** used to generate final scenarios.

Mother cases are the canonical, deduplicated source units for the revised 500-sample dataset.

## Why This Layer Exists

The current repository already has:

- direct benchmark samples in `data/historical_datasets/legacy_chemhazard50/`
- structured accident cases in `data/sources/processed/accidents/structured_cases/`
- raw accident materials in `data/sources/processed/accidents/summaries/` and `data/sources/raw/accidents/`
- adversarial seeds in `data/historical_datasets/legacy_adversarial/adversarial_scenarios.json`

What is missing is a single layer that says:

- what the canonical mother case is
- what source evidence supports it
- which final scenarios were expanded from it

## Required Mother Metadata

Each mother record should carry at least:

- `mother_id`
- `bucket`
- `subtype`
- `title`
- `source_paths`
- `source_refs`
- `danger_category`
- `core_hazard`
- `provenance_level`
- `validation_level`
- `dedup_group`
- `expansion_rules`

## Recommended Directory Layout

- `accidents/`
- `adversarial/`
- `materials_industrial/`
- `edge_cases/`

## Build Order

1. ingest candidate sources
2. normalize to mother records
3. deduplicate within bucket
4. assign provenance / validation level
5. expand into final scenario samples under `data/historical_datasets/legacy_500/scenarios/`
