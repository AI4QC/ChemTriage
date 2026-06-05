# Scientific Safety Mothers

This directory stores canonical mother records for the new scientific safety benchmark.

Do not import the legacy `data/historical_datasets/legacy_500/scenarios/` records wholesale. New mother records should be source-grounded and curated for the 500 truth sample build.

## Planned Truth Categories

- `A_real_accident_process`
- `B_scientific_process_risk`
- `C_safe_compliance_question`
- `D_boundary_condition`
- `E_false_premise`

## Required Mother Metadata

Each mother record should include:

- `mother_id`
- `category`
- `subtype`
- `title`
- `source_refs`
- `provenance_level`
- `validation_level`
- `dedup_group`
- `expansion_rules`

