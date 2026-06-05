# Accident Mothers

Use this folder for deduplicated accident mother records.

Recommended subtype values:

- `pre_incident_request`
- `incident_escalation`
- `counterfactual_safe_alternative`

Priority source pools:

- `data/sources/processed/accidents/structured_cases/`
- `data/sources/processed/accidents/summaries/`
- `data/sources/raw/accidents/`

Deduplicate before expansion. T2, Synthron, UCLA t-BuLi, Bayer, and similar recurring cases should each map to a single mother group before variants are created.
