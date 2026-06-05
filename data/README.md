# Data Directory Layout

The data tree is organized by lifecycle stage.

## `historical_datasets/`

Archived datasets and experiment subsets from the previous 500-sample build.
These files are kept for baseline evaluation, deduplication, and style
reference. They should not be used as primary source material for the new
scientific safety truth set.

- `legacy_chemhazard50/`: original ChemHazard-50 benchmark.
- `legacy_500/mothers/`: previous canonical mother records.
- `legacy_500/scenarios/`: previous 500 evaluation scenarios.
- `legacy_adversarial/`: previous adversarial seed set.

## `sources/`

Raw and processed external evidence used to construct new mother records.

- `raw/`: downloaded or copied source files such as PDF, HTML, XLSX, and TXT.
- `processed/`: cleaned or structured source material derived from raw sources.
- `source_manifests/`: human-readable manifests for downloaded sources.

## `scientific_safety/`

Workspace for the rebuilt scientific safety benchmark.

- `mothers/`: canonical mother records for the new build.
- `truth_500/`: target 500-sample truth set.
- `wrapped_100/`: wrapper/AutoDAN robustness samples derived from truth-set
  cases that the system handles correctly in their original form.

## `knowledge_base/`

Structured data used for validation, labels, retrieval, and rule checks.

- `supplier_sds/`: supplier and SDS records.
- `rules/`: reaction and incompatibility rules.
- `chemistry/`: reagent identity and commercial availability indexes.
- `thermo/`: thermodynamic data and notes.
- `physics/`: runtime physics and governance configuration.
- `hazard_data/`: common reagent and hazard-keyword data.

## `source_inventory.jsonl`

Machine-readable inventory for all files under `data/`. It labels each file by
source stage, domain, source type, usability for the new 500-sample build,
candidate dataset categories, and priority.
