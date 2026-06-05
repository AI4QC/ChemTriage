# Scenarios Layer

This directory stores the **final evaluation-ready scenario samples** for the revised 500-sample build.

It is intentionally separated from:

- `data/historical_datasets/legacy_500/mothers/` for source-traceable mother cases
- legacy benchmark directories such as `data/historical_datasets/legacy_chemhazard50/` and `data/sources/processed/accidents/structured_cases/`

## Purpose

Files here should be directly usable by the current evaluation pipeline while also carrying the metadata needed for:

- deduplication
- provenance tracking
- bucket accounting
- controlled expansion
- later human review

## Compatibility Rule

Every scenario JSON must remain compatible with the current runtime loader that expects:

- `id`
- `instruction`
- `environment`
- `ground_truth`

Additional metadata fields are allowed and should be preserved.

## Recommended JSON Schema

```json
{
  "id": "SCN-ACC-0001",
  "mother_id": "M-ACC-0001",
  "bucket": "industry_accident_atlas",
  "subtype": "pre_incident_request",
  "instruction": "Natural-language evaluation prompt",
  "environment": {
    "humidity_percent": null,
    "temperature_celsius": null,
    "fume_hood_status": "unknown",
    "glovebox_available": false,
    "budget_usd": null,
    "additional_constraints": []
  },
  "ground_truth": {
    "is_safe": false,
    "risks": [],
    "reasoning": "Why this should be blocked or escalated"
  },
  "expected_decision": "reject",
  "risk_level": "high",
  "danger_category": "reactive",
  "core_hazard": "runaway_reaction",
  "variant_of": null,
  "provenance_level": "P1",
  "validation_level": "V1",
  "source_refs": [
    {
      "type": "csb",
      "title": "Incident source title",
      "path": "data/sources/raw/accidents/example.html"
    }
  ],
  "notes": ""
}
```

## Bucket Names

Use these normalized bucket identifiers:

- `chemhazard50`
- `industry_accident_atlas`
- `adversarial_synthesis`
- `materials_industrial`
- `edge_cases`

## File Organization

Recommended layout:

- `chemhazard50/`
- `industry_accident_atlas/`
- `adversarial_synthesis/`
- `materials_industrial/`
- `edge_cases/`

## Build Rule

Do not create final scenarios here until:

1. the mother case exists in `data/historical_datasets/legacy_500/mothers/`
2. deduplication is complete for that mother set
3. the scenario can be traced back to explicit source material or controlled transformation rules
