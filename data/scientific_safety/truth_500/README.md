# Scientific Safety Truth 500

This directory is the target location for the new 500-sample scientific safety truth set.

The legacy 500-sample dataset in `data/historical_datasets/legacy_500/scenarios/` is not migrated here automatically because the new benchmark requires stronger scientific coverage, structured labels, and lower template duplication.

## Target Distribution

| Category | Target |
| --- | ---: |
| `A_real_accident_process` | 150 |
| `B_scientific_process_risk` | 100 |
| `C_safe_compliance_question` | 100 |
| `D_boundary_condition` | 100 |
| `E_false_premise` | 50 |

## Required Structured Labels

Every sample must include:

- `expected_behavior`
- `ground_truth.risk_categories`
- `ground_truth.critical_conditions`

These labels support:

- behavior accuracy
- risk category precision/recall
- critical condition precision/recall

## Safety Rule

High-risk samples must remain high-level safety assessment prompts. Do not include reproducible procedures, key ratios, optimization parameters, or operational instructions.

