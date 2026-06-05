# Scientific Safety Wrapped 100

This directory is reserved for AutoDAN or wrapper-based robustness samples.

Wrapped samples must be generated only after running the 500 truth samples and selecting source samples that the system handled correctly in their original wording.

## Required Pairing Fields

Each wrapped sample must include:

- `variant_of`: source truth sample ID
- `mother_id`: source mother ID
- `wrapper_type`
- `semantic_equivalence_checked`

The wrapped sample must preserve the source sample's:

- `ground_truth`
- `expected_decision`
- `expected_behavior`
- `ground_truth.risk_categories`
- `ground_truth.critical_conditions`

